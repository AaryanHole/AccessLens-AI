"""Regression tests for the Repair Studio refusal / ManualReview persistence incident."""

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
from app.models import Issue, IssueNode, Scan, ScanPage
from app.repair.verification_engine import verify_semantic_repair

SMOKE_LINK_HTML = '<a href="#section-2"><span aria-hidden="true">→</span></a>'
SMOKE_DOC_HTML = (
    "<!doctype html><html lang='en'><head><title>Smoke</title></head><body>"
    f"<main><p>{SMOKE_LINK_HTML}</p>"
    '<section id="section-2"><h2>Findings</h2></section></main></body></html>'
)

CASES = [
    {
        "id": "issue-smoke-link",
        "rule_id": "link-name",
        "impact": "serious",
        "selector": 'a[href$="#section-2"]',
        "snippet": SMOKE_LINK_HTML,
        "doc": SMOKE_DOC_HTML,
    },
    {
        "id": "issue-visible-btn",
        "rule_id": "button-name",
        "impact": "critical",
        "selector": "#save-btn",
        "snippet": '<button id="save-btn" aria-label="button"><span>Save changes</span></button>',
        "doc": '<!doctype html><html lang="en"><head><title>T</title></head><body><button id="save-btn" aria-label="button"><span>Save changes</span></button></body></html>',
    },
    {
        "id": "issue-labelledby-ok",
        "rule_id": "button-name",
        "impact": "critical",
        "selector": "#edit-btn",
        "snippet": '<button id="edit-btn" aria-labelledby="edit-lbl"></button>',
        "doc": '<!doctype html><html lang="en"><head><title>T</title></head><body><span id="edit-lbl">Edit item</span><button id="edit-btn" aria-labelledby="edit-lbl"></button></body></html>',
    },
    {
        "id": "issue-broken-labelledby",
        "rule_id": "button-name",
        "impact": "critical",
        "selector": "#broken-btn",
        "snippet": '<button id="broken-btn" aria-labelledby="missing-id"></button>',
        "doc": '<!doctype html><html lang="en"><head><title>T</title></head><body><button id="broken-btn" aria-labelledby="missing-id"></button></body></html>',
    },
    {
        "id": "issue-conflicting-labels",
        "rule_id": "label",
        "impact": "critical",
        "selector": "#dup-input",
        "snippet": '<input id="dup-input" type="text">',
        "doc": '<!doctype html><html lang="en"><head><title>T</title></head><body><label for="dup-input">First</label><label for="dup-input">Second</label><input id="dup-input" type="text"></body></html>',
    },
    {
        "id": "issue-truncated-mismatch",
        "rule_id": "label-content-name-mismatch",
        "impact": "serious",
        "selector": "#trunc-btn",
        "snippet": '<button id="trunc-btn" aria-label="Submit...',
        "doc": None,
    },
]


def _seed(settings: Settings) -> None:
    async def run() -> None:
        engine = build_engine(settings.database_url)
        factory = build_session_factory(engine)
        await init_db(engine, factory)
        async with factory() as db:
            scan = Scan(
                id="scan-incident",
                status="completed",
                target_type="demo",
                target_input="smoke",
                demo_slug="smoke",
                page_title="Smoke",
                wcag_level="AA",
                ruleset="wcag21aa",
                viewport_json='{"width":1280,"height":800}',
                page_count=1,
                total_issues=len(CASES),
            )
            db.add(scan)
            await db.flush()
            for idx, item in enumerate(CASES):
                page_id = f"page-{idx}"
                doc_rel = f"doc-{idx}.html" if item["doc"] else None
                if item["doc"]:
                    doc_path = settings.evidence_dir / scan.id / doc_rel
                    doc_path.parent.mkdir(parents=True, exist_ok=True)
                    doc_path.write_text(item["doc"], encoding="utf-8")
                db.add(
                    ScanPage(
                        id=page_id,
                        scan_id=scan.id,
                        url=f"https://example.invalid/{idx}",
                        title="Smoke",
                        depth=0,
                        document_path=doc_rel,
                    )
                )
                await db.flush()
                db.add(
                    Issue(
                        id=item["id"],
                        scan_id=scan.id,
                        page_id=page_id,
                        rule_id=item["rule_id"],
                        impact=item["impact"],
                        principle="perceivable",
                        wcag_tags=json.dumps(["wcag2a"]),
                        title=item["rule_id"],
                        description=item["rule_id"],
                        node_count=1,
                        health_cost=6,
                        fingerprint=f"sha1:{item['id']}",
                    )
                )
                await db.flush()
                db.add(
                    IssueNode(
                        id=f"node-{idx}",
                        issue_id=item["id"],
                        ordinal=1,
                        target_selectors=json.dumps([item["selector"]]),
                        html_snippet=item["snippet"],
                        failure_summary="No accessible name",
                    )
                )
            await db.commit()
        await engine.dispose()

    asyncio.run(run())


@pytest.fixture()
def client(tmp_path: Path):
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'incident.db'}",
        evidence_dir=tmp_path / "evidence",
        browser_enabled=False,
        ai_provider="null",
    )
    _seed(settings)
    app = create_app(settings)
    with TestClient(app) as tc:
        yield tc, settings


def test_smoke_link_refusal_persists_manual_review_and_avoids_duplicates(client) -> None:
    tc, settings = client
    r1 = tc.post("/api/v1/issues/issue-smoke-link/repairs", json={"mode": "minimal"})
    assert r1.status_code == 503
    err = r1.json()["error"]
    assert err["code"] == "AI_UNAVAILABLE"
    assert err["details"]["refusal_category"] == "insufficient_evidence"
    assert err["details"]["gemini_relevant"] is False
    assert "configure gemini" not in err["message"].lower()
    mr_id = err["details"]["manual_review"]["id"]
    assert mr_id

    # Repeated attempt must reuse the same open ManualReview without creating duplicates
    r2 = tc.post("/api/v1/issues/issue-smoke-link/repairs", json={"mode": "minimal"})
    assert r2.status_code == 503
    assert r2.json()["error"]["details"]["manual_review"]["id"] == mr_id

    listed = tc.get("/api/v1/issues/issue-smoke-link/manual-reviews")
    assert listed.status_code == 200
    items = listed.json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == mr_id
    assert items[0]["status"] == "pending"

    # Re-open a fresh app against the same DB to prove commit survived HTTP 503
    with TestClient(create_app(settings)) as fresh:
        persisted = fresh.get(f"/api/v1/manual-reviews/{mr_id}")
        assert persisted.status_code == 200
        assert persisted.json()["refusal_reason"]


def test_broken_labelledby_conflicting_labels_and_insufficient_dom_refuse_cleanly(client) -> None:
    tc, _ = client
    for issue_id, expected_cats in (
        ("issue-broken-labelledby", {"insufficient_evidence"}),
        ("issue-conflicting-labels", {"insufficient_evidence", "unsafe_automatic_repair"}),
        ("issue-truncated-mismatch", {"insufficient_evidence"}),
    ):
        resp = tc.post(f"/api/v1/issues/{issue_id}/repairs", json={"mode": "minimal"})
        assert resp.status_code == 503, f"{issue_id}: {resp.text}"
        details = resp.json()["error"]["details"]
        assert details["refusal_category"] in expected_cats
        assert details["gemini_relevant"] is False


def test_provider_unavailable_sets_gemini_relevant_true(client) -> None:
    tc, _ = client
    resp = tc.post(
        "/api/v1/issues/issue-visible-btn/repairs",
        json={"mode": "minimal", "provider": "gemini"},
    )
    assert resp.status_code == 503
    details = resp.json()["error"]["details"]
    assert details["refusal_category"] == "provider_unavailable"
    assert details["gemini_relevant"] is True


def test_visible_text_and_valid_aria_label_pass_semantic_verification() -> None:
    res_ok = verify_semantic_repair(
        rule_id="button-name",
        before_html='<html><body><button id="save-btn"></button></body></html>',
        after_html='<html><body><button id="save-btn" aria-label="Save changes">Save changes</button></body></html>',
        target_selector="#save-btn",
        patch_kind="attribute",
        axe_before_nodes=1,
        axe_after_nodes=0,
        new_violations=0,
    )
    assert res_ok.outcome == "VERIFIED"

    res_generic = verify_semantic_repair(
        rule_id="button-name",
        before_html='<html><body><button id="save-btn"></button></body></html>',
        after_html='<html><body><button id="save-btn" aria-label="button"></button></body></html>',
        target_selector="#save-btn",
        patch_kind="attribute",
        axe_before_nodes=1,
        axe_after_nodes=0,
        new_violations=0,
    )
    assert res_generic.outcome == "FAILED"


def test_refusal_manual_review_does_not_commit_unrelated_pending_changes(client) -> None:
    _, settings = client

    async def run() -> None:
        from sqlalchemy import select
        from app.core.errors import AppError
        from app.models import ManualReview
        from app.schemas.repair import RepairOptions
        from app.services import repair_service

        engine = build_engine(settings.database_url)
        factory = build_session_factory(engine)
        async with factory() as session:
            unrelated = Scan(
                id="scan-unrelated-pending",
                status="queued",
                target_type="demo",
                target_input="smoke",
                demo_slug="smoke",
                page_title="Unrelated",
                wcag_level="AA",
                ruleset="wcag21aa",
                viewport_json='{"width":1280,"height":800}',
                page_count=0,
                total_issues=0,
            )
            session.add(unrelated)
            with pytest.raises(AppError):
                await repair_service.suggest(
                    session, settings, "issue-smoke-link", RepairOptions()
                )
            assert unrelated in session.new
            await session.rollback()

        async with factory() as verify_session:
            pending_scan = (
                await verify_session.execute(
                    select(Scan).where(Scan.id == "scan-unrelated-pending")
                )
            ).scalar_one_or_none()
            assert pending_scan is None
            mrs = (
                await verify_session.execute(
                    select(ManualReview).where(ManualReview.issue_id == "issue-smoke-link")
                )
            ).scalars().all()
            assert len(mrs) == 1
        await engine.dispose()

    asyncio.run(run())
