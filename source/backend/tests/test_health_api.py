"""Contract tests for /api/v1/health and /api/v1/meta."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_health_reports_components(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()

    assert body["status"] == "ok"
    assert body["db"] == "ok"
    assert body["browser"]["status"] == "disabled"
    assert body["version"] == "0.1.0"
    assert body["axe_version"] == "4.14.1"
    assert body["axe_vendored"] is True
    assert body["arbitrary_url_scans"] is False  # ACCESSLENS_ENV=test
    assert response.headers["x-request-id"]


def test_request_id_is_echoed_when_valid(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"X-Request-ID": "trace-1234"})
    assert response.headers["x-request-id"] == "trace-1234"


def test_invalid_request_id_is_replaced(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"X-Request-ID": "bad id!"})
    assert response.headers["x-request-id"] != "bad id!"
    assert len(response.headers["x-request-id"]) == 32


def test_meta_describes_only_what_exists(client: TestClient) -> None:
    response = client.get("/api/v1/meta")
    assert response.status_code == 200
    body = response.json()

    assert body["api_base"] == "/api/v1"
    assert body["active_provider"] == "null"
    assert body["providers"] == ["null"]
    assert body["limits"]["max_pages"] == 3
    assert body["limits"]["viewport"] == {"width": 1280, "height": 800}
    # Honesty contract: only delivered features may report true.
    assert body["features"] == {
        "arbitrary_url_scans": False,
        "demo_scans": True,
        "explanations": True,
        "repairs": True,
        "verification": True,
    }
    assert "not an official WCAG compliance score" in body["disclaimer"]


def test_openapi_document_is_mounted_under_api_v1(client: TestClient) -> None:
    response = client.get("/api/v1/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "/api/v1/health" in paths
    assert "/api/v1/meta" in paths
    assert not any(path.startswith("/api/scans") for path in paths)
