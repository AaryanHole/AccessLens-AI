"""Analytics overview: every number comes from stored rows, including verified fixes."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.init_db import init_db
from app.db.session import build_engine, build_session_factory
from app.main import create_app
from app.models import Issue, Repair, Scan, ScanPage, Verification

SCAN_ID = "scan-analytics"
FIXED_ISSUE = "issue-fixed"
OPEN_ISSUE = "issue-open"


def seed(settings: Settings) -> None:
    async def _run() -> None:
        engine = build_engine(settings.database_url)
        factory = build_session_factory(engine)
        await init_db(engine, factory)
        async with factory() as session:
            session.add(
                Scan(
                    id=SCAN_ID,
                    status="completed",
                    stage="completed",
                    target_type="demo",
                    target_input="analytics-fixture",
                    demo_slug="analytics-fixture",
                    page_title="Analytics fixture",
                    wcag_level="AA",
                    ruleset="wcag2a,wcag2aa,wcag21a,wcag21aa",
                    viewport_json='{"width":1280,"height":800}',
                    score=72,
                    total_issues=2,
                    count_critical=1,
                    count_serious=1,
                )
            )
            session.add(
                ScanPage(
                    id="page-analytics",
                    scan_id=SCAN_ID,
                    url="https://demo.accesslens.invalid/analytics",
                )
            )
            session.add(
                Issue(
                    id=FIXED_ISSUE,
                    scan_id=SCAN_ID,
                    page_id="page-analytics",
                    rule_id="image-alt",
                    impact="critical",
                    principle="perceivable",
                    title="Images must have alternative text",
                    node_count=1,
                    fingerprint="sha1:fixed",
                )
            )
            session.add(
                Issue(
                    id=OPEN_ISSUE,
                    scan_id=SCAN_ID,
                    page_id="page-analytics",
                    rule_id="color-contrast",
                    impact="serious",
                    principle="perceivable",
                    title="Elements must meet minimum color contrast ratio thresholds",
                    node_count=2,
                    fingerprint="sha1:open",
                )
            )
            session.add(
                Repair(
                    id="repair-fixed",
                    issue_id=FIXED_ISSUE,
                    provider="null",
                    prompt_hash="analytics-fixed",
                    patch_kind="attribute",
                    language="html",
                    code_after='<img src="chart.png" alt="Revenue by quarter">',
                )
            )
            session.add(
                Verification(
                    id="verification-fixed",
                    repair_id="repair-fixed",
                    status="pass",
                    rule_id="image-alt",
                    violations_before=1,
                    violations_after=0,
                    nodes_total=1,
                    nodes_resolved=1,
                )
            )
            await session.commit()
        await engine.dispose()

    asyncio.run(_run())


def test_overview_reports_measured_counts_and_verified_fixes(settings: Settings) -> None:
    seed(settings)
    app = create_app(settings)

    with TestClient(app) as client:
        response = client.get("/api/v1/analytics/overview?days=30")

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["scans"] == 1
    assert payload["completed"] == 1
    assert payload["failed"] == 0
    assert payload["resolved_issues"] == 1
    assert payload["issues_by_severity"] == {
        "critical": 1,
        "serious": 1,
        "moderate": 0,
        "minor": 0,
    }
    assert {rule["rule_id"] for rule in payload["top_rules"]} == {"image-alt", "color-contrast"}
