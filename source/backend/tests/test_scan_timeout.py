"""Timeout behaviour: the scan fails with TIMEOUT and keeps what it captured.

Architecture §5.1: the whole job sits in ``asyncio.wait_for(SCAN_TIMEOUT_S)``; on
timeout the scan is marked ``failed/TIMEOUT`` but whatever was persisted before the
cut is kept. These tests use the real smoke fixture and a stalled stage to spend
the budget on demand.
"""

from __future__ import annotations

import asyncio
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import Settings
from app.db.init_db import init_db
from app.db.session import build_engine, build_session_factory
from app.main import create_app
from app.models import Issue, IssueNode, Scan, ScanPage
from app.repositories import scans as repo
from app.scanner.normalizer import IssueDraft, NodeDraft

TIMEOUT_S = 8
EXPECTED_RULES = {"image-alt", "label", "link-name", "color-contrast", "html-has-lang"}


@pytest.fixture(scope="module")
def timeout_client(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    directory = tmp_path_factory.mktemp("timeout-scan")
    settings = Settings(
        _env_file=None,
        env="test",
        database_url=f"sqlite+aiosqlite:///{(directory / 'timeout.db').as_posix()}",
        evidence_dir=directory / "evidence",
        browser_enabled=True,
        allow_arbitrary_url_scans=True,
        scan_timeout_s=TIMEOUT_S,
        log_level="WARNING",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        health = client.get("/api/v1/health").json()
        if health["browser"]["status"] != "running":
            pytest.skip(f"Chromium unavailable: {health['browser']['error']}")
        yield client


def _wait_terminal(client: TestClient, scan_id: str, timeout: float = 60) -> dict:
    deadline = time.monotonic() + timeout
    payload: dict = {}
    while time.monotonic() < deadline:
        payload = client.get(f"/api/v1/scans/{scan_id}").json()
        if payload.get("status") in {"completed", "failed", "cancelled"}:
            return payload
        time.sleep(0.25)
    raise AssertionError(f"scan {scan_id} never finished: {payload}")


def _start_scan(client: TestClient) -> str:
    accepted = client.post("/api/v1/scans", json={"demo_slug": "smoke"})
    assert accepted.status_code == 202, accepted.text
    return accepted.json()["id"]


def test_timeout_keeps_partial_results_and_evidence(
    timeout_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import scan_runner as runner_module

    real_capture = runner_module.capture_node_evidence

    async def capture_then_stall(page, root, scan_id, drafts):  # type: ignore[no-untyped-def]
        # Everything up to and including the element screenshots completes; only
        # then does the scan run out of budget.
        await real_capture(page, root, scan_id, drafts)
        await asyncio.sleep(TIMEOUT_S * 6)

    monkeypatch.setattr(runner_module, "capture_node_evidence", capture_then_stall)

    scan_id = _start_scan(timeout_client)
    scan = _wait_terminal(timeout_client, scan_id)

    assert scan["status"] == "failed", scan
    assert scan["error"]["code"] == "TIMEOUT"
    assert scan["stage"] == "timeout"
    assert scan["score"] is None, "a partial issue set must not produce a Health Score"
    assert scan["counts"]["total"] == 5
    assert scan["counts"]["critical"] == 2
    assert scan["counts"]["serious"] == 3
    assert scan["finished_at"] is not None
    assert scan["duration_ms"] >= (TIMEOUT_S - 2) * 1000

    issues = timeout_client.get(f"/api/v1/scans/{scan_id}/issues").json()
    assert issues["total"] == scan["counts"]["total"]
    rule_ids = [issue["rule_id"] for issue in issues["items"]]
    assert len(rule_ids) == len(set(rule_ids)), "the timeout must not duplicate issues"
    assert EXPECTED_RULES <= set(rule_ids)

    # The page screenshot and the element screenshots taken before the cut survive.
    page_shot = timeout_client.get(f"/api/v1/scans/{scan_id}/evidence/page.png")
    assert page_shot.status_code == 200
    assert page_shot.headers["content-type"] == "image/png"

    node_shots = [
        node["screenshot_path"]
        for issue in issues["items"]
        for node in issue["nodes"]
        if node["screenshot_path"]
    ]
    assert node_shots, "element screenshots captured before the timeout should be kept"
    node_shot = timeout_client.get(f"/api/v1/scans/{scan_id}/evidence/{node_shots[0]}")
    assert node_shot.status_code == 200

    events = timeout_client.get(f"/api/v1/scans/{scan_id}/events").json()
    assert any(
        event["stage"] == "timeout" and "Partial results" in event["message"]
        for event in events
    )

    # Reading again and re-recording must not add rows.
    again = timeout_client.get(f"/api/v1/scans/{scan_id}/issues").json()
    assert again["total"] == issues["total"]
    assert len(again["items"]) == len(issues["items"])


def test_timeout_before_findings_records_no_results(
    timeout_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import scan_runner as runner_module

    async def stalled_axe(page, ruleset):  # type: ignore[no-untyped-def]
        await asyncio.sleep(TIMEOUT_S * 6)

    monkeypatch.setattr(runner_module, "run_axe", stalled_axe)

    scan_id = _start_scan(timeout_client)
    scan = _wait_terminal(timeout_client, scan_id)

    assert scan["status"] == "failed", scan
    assert scan["error"]["code"] == "TIMEOUT"
    assert scan["score"] is None
    assert scan["counts"]["total"] == 0

    issues = timeout_client.get(f"/api/v1/scans/{scan_id}/issues").json()
    assert issues["total"] == 0

    events = timeout_client.get(f"/api/v1/scans/{scan_id}/events").json()
    assert any(
        event["stage"] == "timeout" and "nothing to keep" in event["message"]
        for event in events
    )


def _draft(rule_id: str, selector: str) -> IssueDraft:
    return IssueDraft(
        rule_id=rule_id,
        impact="serious",
        principle="perceivable",
        title=f"{rule_id} title",
        description="",
        help_url="",
        wcag_tags=["wcag2aa"],
        fingerprint=f"sha1:{rule_id}|{selector}",
        nodes=[
            NodeDraft(target=[selector], html_snippet="<p>x</p>", failure_summary="fails")
        ],
    )


async def test_findings_write_is_idempotent_and_timeout_is_atomic(
    settings: Settings,
) -> None:
    engine = build_engine(settings.database_url)
    factory = build_session_factory(engine)
    await init_db(engine, factory)

    drafts = [_draft("color-contrast", "#a"), _draft("label", "#b")]
    page = repo.PageData(url="https://demo.accesslens.invalid/smoke", title="fixture")

    async with factory() as session:
        scan = Scan(
            id="scan-partial",
            status="running",
            target_type="demo",
            target_input="smoke",
            demo_slug="smoke",
        )
        session.add(scan)
        await session.commit()

        await repo.save_findings(
            session, scan, page=page, drafts=drafts, axe_version="4.14.1"
        )
        page.screenshot_path = "page.png"
        await repo.save_findings(
            session, scan, page=page, drafts=drafts, axe_version="4.14.1"
        )

        pages = await session.scalar(select(func.count()).select_from(ScanPage))
        issues = await session.scalar(select(func.count()).select_from(Issue))
        nodes = await session.scalar(select(func.count()).select_from(IssueNode))
        assert (pages, issues, nodes) == (1, 2, 2)

        await repo.record_timeout(
            session,
            scan,
            page=page,
            drafts=drafts,
            axe_version="4.14.1",
            error_code="TIMEOUT",
            error_message="stopped",
            event_message="stopped",
            finished_at="2026-12-07T00:00:00Z",
            duration_ms=5000,
        )
        # A second recording (e.g. a retried handler) must stay idempotent.
        await repo.record_timeout(
            session,
            scan,
            page=page,
            drafts=drafts,
            axe_version="4.14.1",
            error_code="TIMEOUT",
            error_message="stopped",
            event_message="stopped",
            finished_at="2026-12-07T00:00:00Z",
            duration_ms=5000,
        )

        pages = await session.scalar(select(func.count()).select_from(ScanPage))
        issues = await session.scalar(select(func.count()).select_from(Issue))
        nodes = await session.scalar(select(func.count()).select_from(IssueNode))
        assert (pages, issues, nodes) == (1, 2, 2)

        refreshed = await session.get(Scan, "scan-partial")
        assert refreshed is not None
        assert refreshed.status == "failed"
        assert refreshed.error_code == "TIMEOUT"
        assert refreshed.score is None
        assert refreshed.total_issues == 2
        assert refreshed.count_serious == 2
        assert refreshed.finished_at == "2026-12-07T00:00:00Z"

    await engine.dispose()
