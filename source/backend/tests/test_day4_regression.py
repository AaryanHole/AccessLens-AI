"""Day 4 regression tests: canonical deduplication, patch conflicts, analytics metrics, and pagination."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.ai.base import RepairDraft
from app.core.config import Settings
from app.db.init_db import init_db
from app.db.session import build_engine, build_session_factory
from app.main import create_app
from app.models import Issue, IssueNode, ManualReview, Repair, Scan, ScanPage, Verification
from app.repair.deduplication import canonical_patch_signature, detect_conflicting_patches
from app.repositories import analytics as analytics_repo


def test_canonical_patch_signature_deduplicates_attribute_order_and_whitespace() -> None:
    sig1 = canonical_patch_signature(
        "markup", '<button id="b1" aria-label="Save" type="button">  </button>'
    )
    sig2 = canonical_patch_signature(
        "markup", '<button type="button" aria-label="Save" id="b1"></button>'
    )
    sig3 = canonical_patch_signature(
        "markup", '<button id="b1" aria-label="Delete" type="button"></button>'
    )
    assert sig1 == sig2
    assert sig1 != sig3


def test_detect_conflicting_patches_flags_overlapping_attribute_value() -> None:
    existing = Repair(
        id="rep-12345678",
        issue_id="i1",
        provider="null",
        prompt_hash="h1",
        patch_kind="markup",
        language="html",
        code_before='<button id="b1" type="button"></button>',
        code_after='<button id="b1" type="button" aria-label="Save draft"></button>',
        status="suggested",
    )
    new_draft = RepairDraft(
        code_before='<button id="b1" type="button"></button>',
        code_after='<button id="b1" type="button" aria-label="Publish now"></button>',
        language="html",
        patch_kind="markup",
        rationale="Updated label",
        caveats=(),
    )
    conflicts = detect_conflicting_patches([existing], new_draft)
    assert len(conflicts) == 1
    assert "aria-label" in conflicts[0]


async def test_analytics_overview_day4_metrics_and_manual_review_pagination(tmp_path: Path) -> None:
    db_file = tmp_path / "d4.db"
    settings = Settings(
        _env_file=None,
        env="test",
        database_url=f"sqlite+aiosqlite:///{db_file}",
        evidence_dir=tmp_path / "ev",
        frontend_dist=tmp_path / "fd",
        browser_enabled=False,
        log_level="WARNING",
    )
    engine = build_engine(settings.database_url)
    factory = build_session_factory(engine)
    await init_db(engine, factory)

    try:
        async with factory() as session:
            session.add(
                Scan(
                    id="s1",
                    status="completed",
                    target_type="url",
                    target_input="https://example.com/",
                    wcag_level="AA",
                    ruleset="wcag2a,wcag2aa",
                    viewport_json='{"width":1280,"height":800}',
                    score=80,
                    total_issues=2,
                    count_critical=1,
                    count_serious=1,
                )
            )
            session.add(ScanPage(id="p1", scan_id="s1", url="https://example.com/"))
            await session.flush()
            session.add(
                Issue(
                    id="i1",
                    scan_id="s1",
                    page_id="p1",
                    rule_id="image-alt",
                    impact="critical",
                    principle="perceivable",
                    title="Images need alt",
                    wcag_tags='["wcag111"]',
                    node_count=1,
                    fingerprint="fp1",
                )
            )
            session.add(
                Issue(
                    id="i2",
                    scan_id="s1",
                    page_id="p1",
                    rule_id="button-name",
                    impact="serious",
                    principle="robust",
                    title="Button name",
                    wcag_tags='["wcag412"]',
                    node_count=1,
                    fingerprint="fp2",
                )
            )
            session.add(
                Repair(
                    id="r1",
                    issue_id="i1",
                    provider="null",
                    prompt_hash="ph1",
                    patch_kind="markup",
                    language="html",
                    code_before='<img id="im">',
                    code_after='<img id="im" alt="">',
                    status="verified",
                )
            )
            session.add(
                Verification(
                    id="v1",
                    repair_id="r1",
                    status="pass",
                    rule_id="image-alt",
                    violations_before=1,
                    violations_after=0,
                    new_violations=0,
                    nodes_total=1,
                    nodes_resolved=1,
                )
            )
            await session.flush()
            for idx in range(3):
                session.add(
                    ManualReview(
                        id=f"mr-{idx}",
                        issue_id="i2",
                        scan_id="s1",
                        repair_id=None,
                        rule_id="button-name",
                        status="pending" if idx < 2 else "closed",
                        category="refused",
                        refusal_reason="Missing evidence",
                        recommended_action="Add label",
                    )
                )
            await session.commit()

            overview = await analytics_repo.overview(session, 30)
            assert overview["resolved_issues"] == 1
            assert overview["pending_manual_reviews"] == 2
            assert overview["open_critical_serious"] == 2
            assert overview["verified_repair_rate"] == 50.0
    finally:
        await engine.dispose()

    with TestClient(create_app(settings)) as client:
        page1 = client.get("/api/v1/issues/i2/manual-reviews?page=1&page_size=2")
        assert page1.status_code == 200
        body1 = page1.json()
        assert body1["total"] == 3
        assert len(body1["items"]) == 2
        assert body1["has_more"] is True
