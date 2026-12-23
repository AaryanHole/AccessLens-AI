"""Security response headers on API, docs and HTML-rendering routes."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_api_responses_carry_baseline_security_headers(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]


def test_error_responses_carry_baseline_security_headers(client: TestClient) -> None:
    response = client.get("/api/v1/scans/missing-scan")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "SCAN_NOT_FOUND"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["x-frame-options"] == "DENY"


def test_api_docs_stay_reachable_without_a_restrictive_resource_policy(
    client: TestClient,
) -> None:
    response = client.get("/docs")
    assert response.status_code == 200
    assert "swagger-ui" in response.text
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    csp = response.headers["content-security-policy"]
    assert csp == "frame-ancestors 'none'"
    assert "default-src" not in csp
    assert "script-src" not in csp

    openapi = client.get("/api/v1/openapi.json")
    assert openapi.status_code == 200
    assert openapi.headers["x-frame-options"] == "DENY"


def test_route_specific_csp_is_kept_and_extended_with_frame_ancestors(
    client: TestClient,
) -> None:
    response = client.get("/api/v1/demos/01-low-contrast/preview")
    assert response.status_code == 200
    csp = response.headers["content-security-policy"]
    assert "default-src 'none'" in csp
    assert "script-src 'unsafe-inline'" in csp
    assert csp.endswith("frame-ancestors 'none'")
    assert response.headers["x-content-type-options"] == "nosniff"
