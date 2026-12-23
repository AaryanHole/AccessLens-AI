"""End-to-end scan with real Chromium against the bundled fixture.

This is the Phase 2 exit gate: a fixture is captured, axe 4.14.1 runs from the
local bundle, findings are persisted, and the API serves them back.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

EXPECTED_RULES = {"image-alt", "label", "link-name", "color-contrast", "html-has-lang"}


@pytest.fixture(scope="module")
def live_client(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    directory = tmp_path_factory.mktemp("live-scan")
    database = (directory / "live.db").as_posix()
    settings = Settings(
        _env_file=None,
        env="test",
        database_url=f"sqlite+aiosqlite:///{database}",
        evidence_dir=directory / "evidence",
        browser_enabled=True,
        allow_arbitrary_url_scans=True,
        scan_timeout_s=90,
        log_level="WARNING",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        health = client.get("/api/v1/health").json()
        if health["browser"]["status"] != "running":
            pytest.skip(f"Chromium unavailable: {health['browser']['error']}")
        yield client


def _run_demo_scan(client: TestClient, slug: str = "smoke") -> dict:
    accepted = client.post("/api/v1/scans", json={"demo_slug": slug})
    assert accepted.status_code == 202, accepted.text
    scan_id = accepted.json()["id"]

    deadline = time.monotonic() + 90
    payload: dict = {}
    while time.monotonic() < deadline:
        payload = client.get(f"/api/v1/scans/{scan_id}").json()
        if payload.get("status") in {"completed", "failed", "cancelled"}:
            break
        time.sleep(0.25)

    assert payload.get("status") == "completed", payload
    return payload


def test_demo_scan_completes_with_persisted_issues(live_client: TestClient) -> None:
    scan = _run_demo_scan(live_client)

    assert scan["axe_version"] == "4.14.1"
    assert scan["target_type"] == "demo"
    assert scan["final_url"].startswith("https://demo.accesslens.invalid/")
    assert scan["counts"]["total"] > 0
    assert scan["score"] is not None and scan["score"] < 100
    assert scan["page_title"]
    assert scan["duration_ms"] is not None
    assert scan["stage"] == "completed"

    issues_response = live_client.get(f"/api/v1/scans/{scan['id']}/issues")
    assert issues_response.status_code == 200
    issues = issues_response.json()

    assert issues["total"] == scan["counts"]["total"]
    assert len(issues["items"]) == issues["total"]

    rule_ids = {issue["rule_id"] for issue in issues["items"]}
    assert EXPECTED_RULES <= rule_ids, f"missing: {EXPECTED_RULES - rule_ids}"

    for issue in issues["items"]:
        assert issue["fingerprint"].startswith("sha1:")
        assert issue["node_count"] >= 1
        assert issue["nodes"], f"{issue['rule_id']} has no nodes"
        assert issue["nodes"][0]["target_selectors"]
        assert issue["health_cost"] > 0

    # Severity counts on the scan row agree with the issue rows.
    severities = [issue["impact"] for issue in issues["items"]]
    assert scan["counts"]["critical"] == severities.count("critical")
    assert scan["counts"]["serious"] == severities.count("serious")

    # Evidence is on disk and served by the API.
    page_shot = live_client.get(f"/api/v1/scans/{scan['id']}/evidence/page.png")
    assert page_shot.status_code == 200
    assert page_shot.headers["content-type"] == "image/png"
    assert len(page_shot.content) > 100

    document = live_client.get(f"/api/v1/scans/{scan['id']}/evidence/document.html")
    assert document.status_code == 200
    assert "AccessLens smoke fixture" in document.text

    node_shots = [
        node["screenshot_path"]
        for issue in issues["items"]
        for node in issue["nodes"]
        if node["screenshot_path"]
    ]
    assert node_shots, "expected at least one element screenshot"
    node_shot = live_client.get(f"/api/v1/scans/{scan['id']}/evidence/{node_shots[0]}")
    assert node_shot.status_code == 200

    events = live_client.get(f"/api/v1/scans/{scan['id']}/events").json()
    stages = {event["stage"] for event in events}
    assert {"resolving", "navigating", "injecting_axe", "running_axe", "scoring"} <= stages


def test_deterministic_findings_are_wired_into_live_scan(
    live_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.scanner.deterministic import Finding
    from app.scanner.deterministic_pipeline import DeterministicScanResult
    from app.services import scan_runner as runner_module

    confirmed = Finding(
        source="deterministic-dom",
        rule_id="focusable-inside-hidden",
        node_key="team",
        dom_evidence={
            "target": "input text=team",
            "target_id": "team",
            "selector": "#team",
            "hiding_ancestor": "div aria-hidden=true",
            "hiding_mechanism": "aria-hidden-true",
            "note": "The ancestor has aria-hidden=true.",
        },
        wcag_criterion="4.1.2 Name, Role, Value",
        supporting_observations=["Hidden mechanism: aria-hidden-true."],
        confidence="high",
        manual_review_required=False,
        severity_tier="serious",
        scored_rule_id="aria-hidden-focus",
    )
    manual = Finding(
        source="deterministic-dom",
        rule_id="aria-reference-target-exists",
        node_key="section-2",
        dom_evidence={
            "referencing_element": "section#section-2",
            "referencing_id": "section-2",
            "selector": "#section-2",
            "attribute": "aria-labelledby",
            "missing_target_id": "hidden-panel",
            "element_present_but_not_rendered": True,
            "note": "An element with id='hidden-panel' exists but is not rendered.",
        },
        wcag_criterion="4.1.2 Name, Role, Value",
        supporting_observations=["Attribute: aria-labelledby."],
        confidence="medium",
        uncertainty="Referenced element exists in the DOM but is not rendered.",
        manual_review_required=True,
        severity_tier="moderate",
    )

    async def fake_collect(page, document, axe_findings=None):  # type: ignore[no-untyped-def]
        return DeterministicScanResult(
            findings=[confirmed, manual],
            rendered_page_used=True,
        )

    monkeypatch.setattr(runner_module, "collect_deterministic_scan", fake_collect)

    scan = _run_demo_scan(live_client)
    issues = live_client.get(f"/api/v1/scans/{scan['id']}/issues").json()
    rule_ids = {issue["rule_id"] for issue in issues["items"]}
    assert "aria-hidden-focus" in rule_ids
    assert "aria-reference-target-exists" not in rule_ids

    deterministic_issue = next(
        issue for issue in issues["items"] if issue["rule_id"] == "aria-hidden-focus"
    )
    assert deterministic_issue["nodes"][0]["target_selectors"] == ["#team"]
    assert "deterministic-dom" in (deterministic_issue["description"] or "")
    assert "focusable-inside-hidden" in (deterministic_issue["description"] or "")
    assert issues["total"] == scan["counts"]["total"]

    events = live_client.get(f"/api/v1/scans/{scan['id']}/events").json()
    det_events = [event for event in events if event["stage"] == "running_deterministic"]
    assert det_events
    message = det_events[-1]["message"]
    assert "1 confirmed finding(s)" in message
    assert "1 manual-review item(s)" in message
    assert "not counted as confirmed failures" in message


def test_interaction_findings_are_wired_into_live_scan(
    live_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.scanner.interaction import make_interaction_finding
    from app.scanner.interaction_pipeline import InteractionScanResult
    from app.services import scan_runner as runner_module

    confirmed = make_interaction_finding(
        rule_id="interaction-keyboard-trap",
        selector="#trap",
        target_id="trap",
        dom_evidence={
            "selector": "#trap",
            "target_id": "trap",
            "cycle": ["#trap"],
            "unreachable_tabbables": ["#out"],
        },
        supporting_observations=["Focus cycled inside the trap."],
    )
    manual = make_interaction_finding(
        rule_id="interaction-escape-close",
        selector="#dialog",
        target_id="dialog",
        dom_evidence={
            "selector": "#dialog",
            "target_id": "dialog",
            "escape_closed_dialog": False,
        },
        supporting_observations=["Escape left the dialog open."],
        confidence="medium",
        uncertainty="Escape may not be the intended close method.",
        manual_review_required=True,
    )

    async def fake_collect(browser, document, *, viewport=None, axe_findings=None):  # type: ignore[no-untyped-def]
        return InteractionScanResult(findings=[confirmed, manual], page_used=True)

    monkeypatch.setattr(
        runner_module, "collect_interaction_scan_isolated", fake_collect
    )

    scan = _run_demo_scan(live_client)
    issues = live_client.get(f"/api/v1/scans/{scan['id']}/issues").json()
    rule_ids = {issue["rule_id"] for issue in issues["items"]}
    assert "interaction-keyboard-trap" in rule_ids
    assert "interaction-escape-close" not in rule_ids

    interaction_issue = next(
        issue
        for issue in issues["items"]
        if issue["rule_id"] == "interaction-keyboard-trap"
    )
    assert interaction_issue["nodes"][0]["target_selectors"] == ["#trap"]
    assert "playwright-interaction" in (interaction_issue["description"] or "")
    assert "interaction-keyboard-trap" in (interaction_issue["description"] or "")
    assert issues["total"] == scan["counts"]["total"]

    events = live_client.get(f"/api/v1/scans/{scan['id']}/events").json()
    interaction_events = [
        event for event in events if event["stage"] == "running_interactions"
    ]
    assert interaction_events
    message = interaction_events[-1]["message"]
    assert "1 confirmed finding(s)" in message
    assert "1 manual-review item(s)" in message
    assert "not counted as confirmed failures" in message


def test_keyboard_trap_demo_is_detected_by_live_interaction_check(
    live_client: TestClient,
) -> None:
    scan = _run_demo_scan(live_client, slug="03-keyboard-trap")
    issues = live_client.get(f"/api/v1/scans/{scan['id']}/issues").json()
    trap_issue = next(
        (
            issue
            for issue in issues["items"]
            if issue["rule_id"] == "interaction-keyboard-trap"
        ),
        None,
    )
    assert trap_issue is not None, issues["items"]
    description = trap_issue["description"] or ""
    assert "playwright-interaction" in description
    assert "2.1.2" in description
    events = live_client.get(f"/api/v1/scans/{scan['id']}/events").json()
    assert any(event["stage"] == "running_interactions" for event in events)


def test_scan_is_retrievable_from_the_list_and_deletable(live_client: TestClient) -> None:
    scan = _run_demo_scan(live_client)

    listing = live_client.get("/api/v1/scans", params={"limit": 10}).json()
    ids = {item["id"] for item in listing["items"]}
    assert scan["id"] in ids
    item = next(entry for entry in listing["items"] if entry["id"] == scan["id"])
    assert item["score"] == scan["score"]

    assert live_client.delete(f"/api/v1/scans/{scan['id']}").status_code == 204
    assert live_client.get(f"/api/v1/scans/{scan['id']}").status_code == 404
