"""Phase 5 exit gate, part 1: the four demos scan and match their manifest.

The catalogue and preview tests need no browser. The scan test runs real Chromium
and the vendored axe-core bundle, then compares the persisted rule ids with the
manifest's ``expected_rules`` and the accessible variant's
``accessible_expected_rules``. Nothing is hard-coded to a pass.
"""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.scanner.demo_registry import list_demos

TEACHING_SLUGS = {
    "01-low-contrast",
    "02-unlabeled-form",
    "03-keyboard-trap",
    "04-heading-structure",
}


@pytest.fixture(scope="module")
def live_client(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    directory = tmp_path_factory.mktemp("phase5-demos")
    settings = Settings(
        _env_file=None,
        env="test",
        database_url=f"sqlite+aiosqlite:///{(directory / 'demos.db').as_posix()}",
        evidence_dir=directory / "evidence",
        browser_enabled=True,
        # Demos must work with arbitrary URL scanning switched off.
        allow_arbitrary_url_scans=False,
        scan_timeout_s=90,
        log_level="WARNING",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        health = client.get("/api/v1/health").json()
        if health["browser"]["status"] != "running":
            pytest.skip(f"Chromium unavailable: {health['browser']['error']}")
        yield client


def _run_demo(client: TestClient, slug: str, variant: str) -> dict:
    accepted = client.post(f"/api/v1/demos/{slug}/scan", json={"variant": variant})
    assert accepted.status_code == 202, accepted.text
    scan_id = accepted.json()["id"]

    deadline = time.monotonic() + 120
    payload: dict = {}
    while time.monotonic() < deadline:
        payload = client.get(f"/api/v1/scans/{scan_id}").json()
        if payload.get("status") in {"completed", "failed", "cancelled"}:
            break
        time.sleep(0.25)

    assert payload.get("status") == "completed", payload
    return payload


def _rules(client: TestClient, scan_id: str) -> set[str]:
    issues = client.get(f"/api/v1/scans/{scan_id}/issues").json()
    return {issue["rule_id"] for issue in issues["items"]}


def test_catalogue_lists_four_teaching_demos(client: TestClient) -> None:
    response = client.get("/api/v1/demos")
    assert response.status_code == 200
    payload = response.json()

    assert payload["total"] == 4
    assert payload["axe_version"] == "4.14.1"
    assert payload["note"]

    slugs = {item["slug"] for item in payload["items"]}
    assert slugs == TEACHING_SLUGS

    for item in payload["items"]:
        assert item["title"]
        assert item["summary"]
        assert item["lesson"]
        assert item["difficulty"]
        assert item["accessible_slug"] == f"{item['slug']}-accessible"
        assert isinstance(item["expected_rules"], list)
        assert item["scan_options"]["include_best_practices"] in {True, False}

    keyboard_demo = next(item for item in payload["items"] if item["slug"] == "03-keyboard-trap")
    assert keyboard_demo["manual_only"] is True
    assert keyboard_demo["expected_rules"] == []
    assert keyboard_demo["keyboard"]["expects_trap"] is True


def test_preview_serves_the_document_with_the_strict_csp(client: TestClient) -> None:
    broken = client.get("/api/v1/demos/01-low-contrast/preview")
    assert broken.status_code == 200
    assert broken.headers["content-type"].startswith("text/html")
    csp = broken.headers["content-security-policy"]
    assert "default-src 'none'" in csp
    assert "style-src 'unsafe-inline'" in csp
    assert "script-src 'unsafe-inline'" in csp
    assert "release notes" in broken.text.lower()

    accessible = client.get("/api/v1/demos/01-low-contrast-accessible/preview")
    assert accessible.status_code == 200
    assert accessible.text != broken.text
    assert "#595959" in accessible.text

    assert client.get("/api/v1/demos/not-a-demo/preview").status_code == 404


def test_unknown_demo_scan_is_rejected(client: TestClient) -> None:
    response = client.post("/api/v1/demos/not-a-demo/scan")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_accessible_slug_cannot_be_scanned_as_broken(client: TestClient) -> None:
    response = client.post(
        "/api/v1/demos/01-low-contrast-accessible/scan", json={"variant": "broken"}
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize("slug", sorted(TEACHING_SLUGS))
def test_demo_matches_manifest_and_variant_drops_to_residual(
    live_client: TestClient, slug: str
) -> None:
    manifest = next(item for item in list_demos() if item["slug"] == slug)

    broken_scan = _run_demo(live_client, slug, "broken")
    assert broken_scan["target_type"] == "demo"
    assert broken_scan["demo_slug"] == slug
    assert broken_scan["axe_version"] == "4.14.1"
    assert broken_scan["score"] is not None
    assert broken_scan["counts"]["total"] == len(_rules(live_client, broken_scan["id"]))
    expected_broken = set(manifest["expected_rules"])
    if (manifest.get("keyboard") or {}).get("expects_trap"):
        expected_broken.add("interaction-keyboard-trap")
    assert _rules(live_client, broken_scan["id"]) == expected_broken, (
        slug,
        _rules(live_client, broken_scan["id"]),
    )

    accessible_scan = _run_demo(live_client, slug, "accessible")
    assert accessible_scan["demo_slug"] == f"{slug}-accessible"
    assert accessible_scan["counts"]["total"] == len(
        _rules(live_client, accessible_scan["id"])
    )
    assert _rules(live_client, accessible_scan["id"]) == set(
        manifest["accessible_expected_rules"]
    ), (slug, _rules(live_client, accessible_scan["id"]))

    if manifest["accessible_expected_rules"] == []:
        assert accessible_scan["score"] == 100, accessible_scan
        assert accessible_scan["counts"]["total"] == 0
