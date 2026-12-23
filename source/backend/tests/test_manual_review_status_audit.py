"""Phase 6 Manual Review status, notes persistence, and close-transition audit tests."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.init_db import init_db
from app.db.session import build_engine, build_session_factory
from app.main import create_app
from app.models import Issue, Scan, ScanPage


def _seed(settings: Settings) -> None:
    async def run() -> None:
        engine = build_engine(settings.database_url)
        factory = build_session_factory(engine)
        await init_db(engine, factory)
        async with factory() as db:
            db.add(
                Scan(
                    id="scan-mr-audit",
                    status="completed",
                    target_type="demo",
                    target_input="smoke",
                    demo_slug="smoke",
                    page_title="Smoke",
                    wcag_level="AA",
                    ruleset="wcag21aa",
                    viewport_json='{"width":1280,"height":800}',
                    page_count=1,
                    total_issues=1,
                )
            )
            db.add(
                ScanPage(
                    id="page-mr-audit",
                    scan_id="scan-mr-audit",
                    url="https://example.invalid",
                    title="Smoke",
                    depth=0,
                )
            )
            db.add(
                Issue(
                    id="iss-mr-audit",
                    scan_id="scan-mr-audit",
                    page_id="page-mr-audit",
                    rule_id="label",
                    impact="critical",
                    principle="perceivable",
                    title="Form elements must have labels",
                    description="Ensure every form element has a label",
                    wcag_tags=json.dumps(["wcag2a"]),
                    node_count=1,
                    health_cost=10,
                    fingerprint="sha1:mr-audit",
                )
            )
            await db.commit()
        await engine.dispose()

    asyncio.run(run())


@pytest.fixture()
def api(tmp_path: Path):
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'mr_audit.db'}",
        evidence_dir=tmp_path / "evidence",
        browser_enabled=False,
    )
    _seed(settings)
    with TestClient(create_app(settings)) as client:
        yield client, settings


def test_save_notes_persists_without_duplicates_and_preserves_existing_notes(api) -> None:
    tc, settings = api
    created = tc.post(
        "/api/v1/issues/iss-mr-audit/manual-reviews",
        json={
            "issue_id": "iss-mr-audit",
            "scan_id": "scan-mr-audit",
            "rule_id": "label",
            "category": "refused",
            "refusal_reason": "No captured label evidence.",
            "missing_evidence": ["no captured label element"],
            "affected_elements": ['input[name="email"]'],
            "recommended_action": "Add an explicit label.",
            "verification_requirements": ["Re-scan page."],
        },
    )
    assert created.status_code == 201
    mr_id = created.json()["id"]

    # First save sets notes
    r1 = tc.patch(
        f"/api/v1/manual-reviews/{mr_id}",
        json={"review_notes": "Confirmed missing label in source.", "reviewer_id": "qa-1"},
    )
    assert r1.status_code == 200
    # Second save sets resolution only -> existing review_notes & reviewer_id stay intact
    r2 = tc.patch(
        f"/api/v1/manual-reviews/{mr_id}",
        json={"resolution": "Waiting for frontend PR to add visible Email label."},
    )
    assert r2.status_code == 200
    body = r2.json()
    assert body["review_notes"] == "Confirmed missing label in source."
    assert body["reviewer_id"] == "qa-1"
    assert body["resolution"] == "Waiting for frontend PR to add visible Email label."
    assert body["status"] == "pending"

    # Re-open app against same DB -> no duplicates, notes persisted
    with TestClient(create_app(settings)) as fresh:
        listed = fresh.get("/api/v1/issues/iss-mr-audit/manual-reviews").json()
        assert listed["total"] == 1
        fetched = fresh.get(f"/api/v1/manual-reviews/{mr_id}").json()
        assert fetched["review_notes"] == "Confirmed missing label in source."
        assert fetched["resolution"] == "Waiting for frontend PR to add visible Email label."


def test_move_to_closed_preserves_refusal_history_and_does_not_resolve_issue(api) -> None:
    tc, _ = api
    created = tc.post(
        "/api/v1/issues/iss-mr-audit/manual-reviews",
        json={
            "issue_id": "iss-mr-audit",
            "scan_id": "scan-mr-audit",
            "rule_id": "label",
            "category": "refused",
            "refusal_reason": "No captured label evidence.",
            "missing_evidence": ["no captured label element"],
            "affected_elements": ['input[name="email"]'],
            "recommended_action": "Add an explicit label.",
            "verification_requirements": ["Re-scan page."],
        },
    ).json()
    mr_id = created["id"]

    closed = tc.post(
        f"/api/v1/manual-reviews/{mr_id}/status",
        params={
            "new_status": "closed",
            "actor_id": "qa-1",
            "note": "Tracked externally in backlog.",
            "closed_reason": "Deferred to source HTML update.",
        },
    )
    assert closed.status_code == 200
    body = closed.json()
    assert body["status"] == "closed"
    assert body["category"] == "refused"
    assert body["refusal_reason"] == "No captured label evidence."
    assert body["closed_reason"] == "Deferred to source HTML update."
    assert len(body["history"]) == 2
    assert body["history"][-1]["to_status"] == "closed"

    # Terminal state blocks further transitions
    reopen = tc.post(
        f"/api/v1/manual-reviews/{mr_id}/status",
        params={"new_status": "in_progress"},
    )
    assert reopen.status_code == 400

    # Underlying issue remains open with zero verified repairs
    issue = tc.get("/api/v1/issues/iss-mr-audit").json()
    assert issue["repairs"] == []
