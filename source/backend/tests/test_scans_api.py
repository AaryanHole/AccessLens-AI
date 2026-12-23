"""Scan API behaviour that does not need Chromium."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def make_settings(tmp_path: Path, **overrides) -> Settings:
    database = (tmp_path / "api-test.db").as_posix()
    values: dict = {
        "_env_file": None,
        "env": "test",
        "database_url": f"sqlite+aiosqlite:///{database}",
        "evidence_dir": tmp_path / "evidence",
        "browser_enabled": False,
        "allow_arbitrary_url_scans": True,
        "log_level": "WARNING",
    }
    values.update(overrides)
    return Settings(**values)


@pytest.fixture
def api(tmp_path: Path):  # type: ignore[no-untyped-def]
    app = create_app(make_settings(tmp_path))
    with TestClient(app) as client:
        yield client


def wait_for_terminal(client: TestClient, scan_id: str, timeout_s: float = 20.0) -> dict:
    deadline = time.monotonic() + timeout_s
    payload: dict = {}
    while time.monotonic() < deadline:
        payload = client.get(f"/api/v1/scans/{scan_id}").json()
        if payload.get("status") in {"completed", "failed", "cancelled"}:
            return payload
        time.sleep(0.05)
    return payload


def test_loopback_target_is_rejected_and_creates_no_row(api: TestClient) -> None:
    response = api.post("/api/v1/scans", json={"url": "http://127.0.0.1:8000/api/v1/health"})
    assert response.status_code == 403
    error = response.json()["error"]
    assert error["code"] == "SSRF_BLOCKED"
    assert error["request_id"]

    listing = api.get("/api/v1/scans").json()
    assert listing["total"] == 0
    assert listing["items"] == []


def test_metadata_service_address_is_rejected(api: TestClient) -> None:
    response = api.post("/api/v1/scans", json={"url": "http://169.254.169.254/latest/meta-data/"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "SSRF_BLOCKED"


def test_ipv6_loopback_is_rejected(api: TestClient) -> None:
    response = api.post("/api/v1/scans", json={"url": "http://[::1]/"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "SSRF_BLOCKED"


def test_both_targets_are_a_validation_error(api: TestClient) -> None:
    response = api.post(
        "/api/v1/scans", json={"url": "https://example.com/", "demo_slug": "smoke"}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_unknown_demo_slug_is_404(api: TestClient) -> None:
    response = api.post("/api/v1/scans", json={"demo_slug": "does-not-exist"})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_unknown_scan_is_404(api: TestClient) -> None:
    response = api.get("/api/v1/scans/missing-scan")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "SCAN_NOT_FOUND"


def test_kill_switch_blocks_arbitrary_urls(tmp_path: Path) -> None:
    app = create_app(make_settings(tmp_path, allow_arbitrary_url_scans=False))
    with TestClient(app) as client:
        response = client.post("/api/v1/scans", json={"url": "https://example.com/"})
    assert response.status_code == 403
    assert "disabled" in response.json()["error"]["message"].lower()


def test_demo_scan_is_queued_then_fails_without_chromium(api: TestClient) -> None:
    accepted = api.post("/api/v1/scans", json={"demo_slug": "smoke"})
    assert accepted.status_code == 202
    payload = accepted.json()
    assert payload["status"] == "queued"
    assert payload["axe_version"] == "4.14.1"
    assert payload["counts"]["total"] == 0

    scan = wait_for_terminal(api, payload["id"])
    assert scan["status"] == "failed"
    assert scan["error"]["code"] == "INTERNAL"
    assert "Chromium" in scan["error"]["message"]

    events = api.get(f"/api/v1/scans/{payload['id']}/events").json()
    assert any(event["stage"] == "resolving" for event in events)


def test_delete_requires_a_terminal_scan_and_removes_it(api: TestClient) -> None:
    accepted = api.post("/api/v1/scans", json={"demo_slug": "smoke"}).json()
    wait_for_terminal(api, accepted["id"])

    deleted = api.delete(f"/api/v1/scans/{accepted['id']}")
    assert deleted.status_code == 204
    assert api.get(f"/api/v1/scans/{accepted['id']}").status_code == 404


def test_scan_list_paginates_real_database_rows(api: TestClient) -> None:
    created_ids: list[str] = []
    for _ in range(5):
        accepted = api.post("/api/v1/scans", json={"demo_slug": "smoke"}).json()
        wait_for_terminal(api, accepted["id"])
        created_ids.append(accepted["id"])

    pages = [
        api.get("/api/v1/scans", params={"limit": 2, "offset": offset}).json()
        for offset in (0, 2, 4)
    ]
    assert [page["total"] for page in pages] == [5, 5, 5]
    assert [len(page["items"]) for page in pages] == [2, 2, 1]
    assert [page["offset"] for page in pages] == [0, 2, 4]

    listed_ids = [item["id"] for page in pages for item in page["items"]]
    assert len(listed_ids) == 5
    assert len(set(listed_ids)) == 5
    assert set(listed_ids) == set(created_ids)

    # Pages follow newest-first ordering, with no row repeated across pages.
    created_times = [
        item["created_at"] for page in pages for item in page["items"]
    ]
    assert created_times == sorted(created_times, reverse=True)

    # An offset beyond the end returns no rows but keeps the real total.
    beyond = api.get("/api/v1/scans", params={"limit": 2, "offset": 10}).json()
    assert beyond["items"] == []
    assert beyond["total"] == 5

    # Filters combine with pagination and still count real rows.
    filtered = api.get(
        "/api/v1/scans", params={"status": "failed", "limit": 2, "offset": 0}
    ).json()
    assert filtered["total"] == 5
    assert len(filtered["items"]) == 2
    empty = api.get("/api/v1/scans", params={"q": "nothing-matches"}).json()
    assert empty["total"] == 0
    assert empty["items"] == []


def test_scan_list_filters_and_pagination_shape(api: TestClient) -> None:
    api.post("/api/v1/scans", json={"demo_slug": "smoke"})
    listing = api.get("/api/v1/scans", params={"limit": 5, "offset": 0}).json()
    assert set(listing) == {"items", "total", "limit", "offset"}
    assert listing["limit"] == 5
    assert listing["total"] == 1
    assert listing["items"][0]["target_type"] == "demo"

    filtered = api.get("/api/v1/scans", params={"q": "nothing-matches"}).json()
    assert filtered["total"] == 0


def test_evidence_file_must_exist(api: TestClient) -> None:
    accepted = api.post("/api/v1/scans", json={"demo_slug": "smoke"}).json()
    wait_for_terminal(api, accepted["id"])
    response = api.get(f"/api/v1/scans/{accepted['id']}/evidence/page.png")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
