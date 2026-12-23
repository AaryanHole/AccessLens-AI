"""Single-process production hosting: FastAPI serves the built SPA with headers."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import build_settings


def make_dist(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(
        '<!doctype html><html lang="en"><head><title>AccessLens AI</title>'
        '<script type="module" src="/assets/index-abc.js"></script></head>'
        '<body><div id="root"></div></body></html>',
        encoding="utf-8",
    )
    (dist / "assets" / "index-abc.js").write_text("console.log('ok');", encoding="utf-8")
    (dist / "assets" / "index-abc.css").write_text("body{}", encoding="utf-8")
    return dist


def test_spa_is_served_with_security_headers_and_revalidation(tmp_path: Path) -> None:
    dist = make_dist(tmp_path)
    app = create_app(build_settings(tmp_path, frontend_dist=dist, env="production"))
    with TestClient(app) as client:
        root = client.get("/")
        assert root.status_code == 200
        assert root.headers["content-type"].startswith("text/html")
        assert root.headers["cache-control"] == "no-cache"
        assert "index-abc.js" in root.text
        assert root.headers["x-content-type-options"] == "nosniff"
        assert root.headers["referrer-policy"] == "no-referrer"
        assert root.headers["x-frame-options"] == "DENY"
        csp = root.headers["content-security-policy"]
        assert csp == "frame-ancestors 'none'"
        # No resource directives: the page hosts srcdoc sandbox iframes whose
        # inline demo scripts and styles would otherwise inherit a stricter CSP.
        assert "default-src" not in csp
        assert "script-src" not in csp
        assert "frame-src" not in csp

        # Client-side routes fall back to the same shell.
        for route in ("/scans", "/reports?page=2&status=completed", "/repair?scanId=x"):
            response = client.get(route)
            assert response.status_code == 200
            assert "index-abc.js" in response.text
            assert response.headers["x-frame-options"] == "DENY"
            assert response.headers["x-content-type-options"] == "nosniff"

        # Hashed assets get explicit media types and immutable caching.
        script = client.get("/assets/index-abc.js")
        assert script.status_code == 200
        assert script.headers["content-type"].startswith("text/javascript")
        assert "immutable" in script.headers["cache-control"]
        assert script.headers["x-content-type-options"] == "nosniff"

        style = client.get("/assets/index-abc.css")
        assert style.status_code == 200
        assert style.headers["content-type"].startswith("text/css")
        assert style.headers["x-frame-options"] == "DENY"


def test_api_docs_and_openapi_keep_precedence_over_the_spa(tmp_path: Path) -> None:
    dist = make_dist(tmp_path)
    app = create_app(build_settings(tmp_path, frontend_dist=dist))
    with TestClient(app) as client:
        health = client.get("/api/v1/health")
        assert health.status_code == 200
        assert health.headers["content-type"].startswith("application/json")

        missing = client.get("/api/v1/does-not-exist")
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "NOT_FOUND"
        assert "index-abc.js" not in missing.text

        docs = client.get("/docs")
        assert docs.status_code == 200
        assert "swagger-ui" in docs.text
        assert docs.headers["content-security-policy"] == "frame-ancestors 'none'"

        openapi = client.get("/api/v1/openapi.json")
        assert openapi.status_code == 200
        assert "/api/v1/health" in openapi.json()["paths"]


def test_missing_assets_and_traversal_are_not_rewritten_to_the_spa(tmp_path: Path) -> None:
    dist = make_dist(tmp_path)
    (tmp_path / "secret.txt").write_text("do not serve", encoding="utf-8")
    app = create_app(build_settings(tmp_path, frontend_dist=dist))
    with TestClient(app) as client:
        for url in ("/assets/missing.js", "/secret.txt", "/%2e%2e/secret.txt"):
            response = client.get(url)
            assert response.status_code == 404
            assert "do not serve" not in response.text
            assert "index-abc.js" not in response.text


def test_api_only_when_the_build_is_missing(tmp_path: Path) -> None:
    app = create_app(build_settings(tmp_path, frontend_dist=tmp_path / "missing"))
    with TestClient(app) as client:
        assert client.get("/").status_code == 404
        assert client.get("/api/v1/health").status_code == 200
        assert client.get("/docs").status_code == 200
