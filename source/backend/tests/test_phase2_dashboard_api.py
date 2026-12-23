"""Phase 2 Dashboard & Navigation read-only API consistency tests."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.init_db import init_db
from app.db.session import build_engine, build_session_factory
from app.main import create_app
from app.models import Issue, ManualReview, Repair, Scan, ScanPage, Verification


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _seed(settings: Settings) -> None:
    async def run() -> None:
        engine = build_engine(settings.database_url)
        factory = build_session_factory(engine)
        await init_db(engine, factory)
        now = _now()
        async with factory() as db:
            db.add(
                Scan(
                    id="scan-p2",
                    status="completed",
                    target_type="demo",
                    target_input="smoke",
                    demo_slug="smoke",
                    page_title="Smoke",
                    wcag_level="AA",
                    ruleset="wcag21aa",
                    viewport_json='{"width":1280,"height":800}',
                    score=62,
                    page_count=1,
                    total_issues=3,
                    count_critical=1,
                    count_serious=2,
                    created_at=now,
                )
            )
            db.add(
                ScanPage(
                    id="page-p2",
                    scan_id="scan-p2",
                    url="https://example.invalid",
                    title="Smoke",
                    depth=0,
                )
            )
            db.add_all(
                [
                    Issue(
                        id="iss-pass",
                        scan_id="scan-p2",
                        page_id="page-p2",
                        rule_id="color-contrast",
                        impact="serious",
                        principle="perceivable",
                        title="Contrast",
                        description="Low contrast",
                        wcag_tags=json.dumps(["wcag2aa"]),
                        node_count=1,
                        health_cost=6,
                        fingerprint="sha1:p2-pass",
                        created_at=now,
                    ),
                    Issue(
                        id="iss-partial",
                        scan_id="scan-p2",
                        page_id="page-p2",
                        rule_id="link-name",
                        impact="serious",
                        principle="operable",
                        title="Link name",
                        description="Empty link",
                        wcag_tags=json.dumps(["wcag2a"]),
                        node_count=1,
                        health_cost=6,
                        fingerprint="sha1:p2-partial",
                        created_at=now,
                    ),
                    Issue(
                        id="iss-open-crit",
                        scan_id="scan-p2",
                        page_id="page-p2",
                        rule_id="image-alt",
                        impact="critical",
                        principle="perceivable",
                        title="Image alt",
                        description="Missing alt",
                        wcag_tags=json.dumps(["wcag2a"]),
                        node_count=1,
                        health_cost=10,
                        fingerprint="sha1:p2-crit",
                        created_at=now,
                    ),
                ]
            )
            await db.flush()
            db.add_all(
                [
                    Repair(
                        id="rep-pass",
                        issue_id="iss-pass",
                        provider="null",
                        model="rulebook",
                        prompt_hash="h1",
                        patch_kind="css",
                        code_before="",
                        code_after=".muted { color: #000; }",
                        language="css",
                        status="verified",
                        created_at=now,
                    ),
                    Repair(
                        id="rep-partial",
                        issue_id="iss-partial",
                        provider="null",
                        model="rulebook",
                        prompt_hash="h2",
                        patch_kind="markup",
                        code_before="<a></a>",
                        code_after="<a aria-label='x'></a>",
                        language="html",
                        status="verified",
                        created_at=now,
                    ),
                    Repair(
                        id="rep-unverified",
                        issue_id="iss-open-crit",
                        provider="null",
                        model="rulebook",
                        prompt_hash="h3",
                        patch_kind="markup",
                        code_before="<img>",
                        code_after='<img alt="">',
                        language="html",
                        status="suggested",
                        created_at=now,
                    ),
                ]
            )
            await db.flush()
            db.add_all(
                [
                    Verification(
                        id="ver-pass",
                        repair_id="rep-pass",
                        status="pass",
                        rule_id="color-contrast",
                        violations_before=1,
                        violations_after=0,
                        new_violations=0,
                        nodes_total=1,
                        nodes_resolved=1,
                        duration_ms=100,
                        created_at=now,
                    ),
                    Verification(
                        id="ver-partial",
                        repair_id="rep-partial",
                        status="partial",
                        rule_id="link-name",
                        violations_before=1,
                        violations_after=0,
                        new_violations=1,
                        nodes_total=1,
                        nodes_resolved=1,
                        duration_ms=100,
                        created_at=now,
                    ),
                    ManualReview(
                        id="mr-open",
                        issue_id="iss-partial",
                        scan_id="scan-p2",
                        repair_id=None,
                        rule_id="link-name",
                        status="pending",
                        category="refused",
                        refusal_reason="No evidence-backed accessible name.",
                        missing_evidence_json="[]",
                        affected_elements_json="[]",
                        recommended_action="Add text",
                        verification_requirements_json="[]",
                        created_at=now,
                        updated_at=now,
                    ),
                ]
            )
            await db.commit()
        await engine.dispose()

    asyncio.run(run())


@pytest.fixture()
def api(tmp_path: Path):
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'p2.db'}",
        evidence_dir=tmp_path / "evidence",
        browser_enabled=False,
    )
    _seed(settings)
    with TestClient(create_app(settings)) as client:
        yield client


def test_overview_passes_through_all_metrics_and_excludes_partial(api: TestClient) -> None:
    ov = api.get("/api/v1/analytics/overview?days=30").json()
    assert ov["scans"] == 1
    assert ov["resolved_issues"] == 1  # only ver-pass, NOT ver-partial
    assert ov["pending_manual_reviews"] == 1
    assert ov["open_critical_serious"] == 3
    assert ov["verified_repair_rate"] == 33.3


def test_action_center_matches_database_truth(api: TestClient) -> None:
    ac = api.get("/api/v1/analytics/action-center").json()
    assert ac["pending_manual_reviews_count"] == 1
    assert ac["open_manual_reviews_count"] == 1
    assert ac["failed_verifications_count"] == 1
    assert ac["unverified_repairs_count"] == 1
    assert ac["critical_issues_count"] == 2  # iss-partial and iss-open-crit
    assert ac["pending_manual_reviews"][0]["id"] == "mr-open"
    assert ac["failed_verifications"][0]["status"] == "partial"
    assert ac["unverified_repairs"][0]["id"] == "rep-unverified"


def test_cross_scan_issues_and_manual_reviews_and_scan_filters(api: TestClient) -> None:
    issues = api.get("/api/v1/issues?impact=critical").json()
    assert issues["total"] == 1
    assert issues["items"][0]["id"] == "iss-open-crit"
    assert issues["items"][0]["repair_count"] == 1

    mrs = api.get("/api/v1/manual-reviews?status=open").json()
    assert mrs["total"] == 1
    assert mrs["items"][0]["id"] == "mr-open"

    scans = api.get("/api/v1/scans?days=30&impact=critical&limit=6").json()
    assert scans["total"] == 1
    assert scans["items"][0]["id"] == "scan-p2"

    scans_empty = api.get("/api/v1/scans?days=30&impact=minor&limit=6").json()
    assert scans_empty["total"] == 0
