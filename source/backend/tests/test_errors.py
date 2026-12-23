"""Error envelope and authentication contract."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import build_settings


def test_unknown_route_returns_the_error_envelope(client: TestClient) -> None:
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "NOT_FOUND"
    assert error["request_id"]
    assert isinstance(error["details"], dict)


def test_token_protects_api_but_not_liveness(tmp_path) -> None:  # type: ignore[no-untyped-def]
    settings = build_settings(tmp_path, api_token="test-token")
    from app.main import create_app

    with TestClient(create_app(settings)) as client:
        assert client.get("/api/v1/health").status_code == 200

        unauthorized = client.get("/api/v1/meta")
        assert unauthorized.status_code == 401
        assert unauthorized.json()["error"]["code"] == "UNAUTHORIZED"
        assert unauthorized.headers["www-authenticate"].startswith("Bearer")

        authorized = client.get(
            "/api/v1/meta", headers={"Authorization": "Bearer test-token"}
        )
        assert authorized.status_code == 200

        wrong = client.get("/api/v1/meta", headers={"Authorization": "Bearer nope"})
        assert wrong.status_code == 401
