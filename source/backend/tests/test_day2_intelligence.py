"""Day 2 tests: multi-node evidence, context-aware explanations, aria-allowed-attr, analytics, and refusal->ManualReview."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.ai.base import ExplainRequest, RepairContext, RepairNode, RepairRequest
from app.ai.errors import AIUnavailableError
from app.ai.providers.null_provider import NullProvider
from app.core.config import Settings
from app.core.errors import AppError
from app.db.init_db import init_db
from app.db.session import build_engine, build_session_factory
from app.main import create_app
from app.models import Issue, IssueNode, Repair, Scan, ScanPage, Verification
from app.repair.context import aria_allowed_attr_evidence, build_enriched_context, build_multi_node_context
from app.repositories import analytics as analytics_repo
from app.repositories import manual_review as manual_review_repo
from app.schemas.repair import RepairOptions
from app.services import repair_service


# ---------------------------------------------------------------------------
# Priority 1: Multi-node evidence handling
# ---------------------------------------------------------------------------


def test_multi_node_single_node_and_missing_evidence() -> None:
    doc = '<!doctype html><html lang="en"><body><button id="b1">Save</button></body></html>'
    ctx = build_multi_node_context(
        doc,
        [RepairNode(selectors=("#b1",), html_snippet='<button id="b1">Save</button>', failure_summary="btn")],
    )
    assert ctx is not None
    assert ctx.target.tag == "button"
    assert len(ctx.node_summaries) == 1
    assert ctx.multi_node_conflicts == ()

    assert build_multi_node_context(doc, []) is None
    assert (
        build_multi_node_context(
            doc, [RepairNode(selectors=("",), html_snippet="not-html", failure_summary="x")]
        )
        is None
    )


def test_multi_node_isolates_evidence_and_detects_conflicts_and_duplicates() -> None:
    doc = (
        '<!doctype html><html lang="en"><body>'
        '<button id="b1" aria-describedby="d1"><svg aria-hidden="true"></svg></button>'
        '<span id="d1">Archive item</span>'
        '<a id="a1" href="/home">Home</a>'
        "</body></html>"
    )
    nodes = [
        RepairNode(
            selectors=("#b1",),
            html_snippet='<button id="b1" aria-describedby="d1"><svg aria-hidden="true"></svg></button>',
            failure_summary="button-name",
        ),
        RepairNode(
            selectors=("#b1",),
            html_snippet='<button id="b1" aria-describedby="d1"><svg aria-hidden="true"></svg></button>',
            failure_summary="duplicate",
        ),
        RepairNode(
            selectors=("#a1",),
            html_snippet='<a id="a1" href="/home">Home</a>',
            failure_summary="conflicting tag",
        ),
    ]
    ctx = build_multi_node_context(doc, nodes)
    assert ctx is not None
    assert ctx.target.attribute("id") == "b1"
    assert len(ctx.node_summaries) == 3
    assert any(c.startswith("duplicate_selector:#b1") for c in ctx.multi_node_conflicts)
    assert any(c.startswith("conflicting_tags:") for c in ctx.multi_node_conflicts)
    # Node 2's visible text ("Home") must NOT leak into primary target (b1)
    assert ctx.target.name_inputs.visible_text == ""


def test_multi_node_shifts_primary_target_when_first_node_unparseable() -> None:
    doc = '<!doctype html><html lang="en"><body><label>Email</label><input id="e1" type="email"></body></html>'
    nodes = [
        RepairNode(selectors=("invalid>>>",), html_snippet="bad-snippet", failure_summary="x"),
        RepairNode(selectors=("#e1",), html_snippet='<input id="e1" type="email">', failure_summary="label"),
    ]
    ctx = build_multi_node_context(doc, nodes)
    assert ctx is not None
    assert ctx.target.attribute("id") == "e1"
    assert "partial_node_markup_missing" in ctx.multi_node_conflicts
    assert "primary_target_shifted_to_node:1" in ctx.multi_node_conflicts


# ---------------------------------------------------------------------------
# Priority 2: Context-aware explanations
# ---------------------------------------------------------------------------


async def test_null_provider_explanations_reflect_captured_evidence() -> None:
    provider = NullProvider()
    req_btn = ExplainRequest(
        rule_id="button-name",
        impact="serious",
        principle="robust",
        title="Buttons must have discernible text",
        description="Ensures a button has discernible text.",
        help_url="",
        wcag_tags=("wcag412",),
        node_count=1,
        selectors=("#save-icon",),
        html_snippet='<button id="save-icon" type="button" aria-describedby="save-tip"></button>',
        failure_summary="Element does not have inner text that is visible to screen readers",
        page_title="Billing Settings",
    )
    req_other = ExplainRequest(
        rule_id="button-name",
        impact="critical",
        principle="robust",
        title="Buttons must have discernible text",
        description="Ensures a button has discernible text.",
        help_url="",
        wcag_tags=("wcag412",),
        node_count=3,
        selectors=("#delete-btn",),
        html_snippet='<button id="delete-btn" type="submit"></button>',
        failure_summary="Element has no accessible name",
        page_title="Admin Users",
    )
    exp1 = await provider.explain(req_btn)
    exp2 = await provider.explain(req_other)

    assert "#save-icon" in exp1.summary
    assert "button element" in exp1.what_happens
    assert "aria-describedby='save-tip'" in exp1.what_happens
    assert "Billing Settings" in exp1.what_happens
    assert "Missing or uncertain:" in exp1.what_happens
    assert "#save-icon" in exp1.manual_test

    assert "#delete-btn" in exp2.summary
    assert "3 elements match this rule" in exp2.what_happens
    assert exp1.summary != exp2.summary
    assert exp1.what_happens != exp2.what_happens


# ---------------------------------------------------------------------------
# Priority 3: Safe aria-allowed-attr repair
# ---------------------------------------------------------------------------


async def test_aria_allowed_attr_region_repair_and_ambiguous_refusal() -> None:
    # Positive: non-interactive landmark role="region" with valid aria-label and stray aria-checked
    html_ok = (
        '<!doctype html><html lang="en"><body>'
        '<div id="r1" role="region" aria-label="Filter panel" aria-checked="true"><p>Items</p></div>'
        "</body></html>"
    )
    snippet_ok = '<div id="r1" role="region" aria-label="Filter panel" aria-checked="true"><p>Items</p></div>'
    req_ok = RepairRequest(
        rule_id="aria-allowed-attr",
        impact="serious",
        principle="robust",
        title="ARIA attributes must be allowed for an element's role",
        description="aria-checked is not allowed on role=region",
        help_url="",
        wcag_tags=("wcag412",),
        node_count=1,
        nodes=(RepairNode(selectors=("#r1",), html_snippet=snippet_ok, failure_summary="aria-checked"),),
        mode="minimal",
    )
    ctx_ok = RepairContext(enriched=build_enriched_context(html_ok, snippet_ok))
    ev_ok = aria_allowed_attr_evidence(ctx_ok.enriched)
    assert ev_ok["supported_role"] is True
    assert ev_ok["ambiguous_semantics"] is False

    draft = await NullProvider().suggest_repair_with_context(req_ok, ctx_ok)
    assert 'role="region"' in draft.code_after
    assert 'aria-label="Filter panel"' in draft.code_after
    assert "aria-checked" not in draft.code_after

    # Negative: valid region has no disallowed attributes
    html_clean = '<div id="r2" role="region" aria-label="Filter panel"><p>Items</p></div>'
    ev_clean = aria_allowed_attr_evidence(build_enriched_context(html_clean, html_clean))
    assert ev_clean["disallowed_attributes"] == []

    # Refusal: focusable landmark (tabindex="0") with widget state aria-checked="true" is ambiguous
    html_ambig = '<div id="r3" role="region" tabindex="0" aria-checked="true"><p>Toggle?</p></div>'
    req_ambig = RepairRequest(
        rule_id="aria-allowed-attr",
        impact="serious",
        principle="robust",
        title="aria-allowed-attr",
        description="aria-checked not allowed",
        help_url="",
        wcag_tags=("wcag412",),
        node_count=1,
        nodes=(RepairNode(selectors=("#r3",), html_snippet=html_ambig, failure_summary="aria-checked"),),
        mode="minimal",
    )
    ctx_ambig = RepairContext(enriched=build_enriched_context(html_ambig, html_ambig))
    assert aria_allowed_attr_evidence(ctx_ambig.enriched)["ambiguous_semantics"] is True
    with pytest.raises(AIUnavailableError):
        await NullProvider().suggest_repair_with_context(req_ambig, ctx_ambig)


# ---------------------------------------------------------------------------
# Priority 4: Verification analytics correctness
# ---------------------------------------------------------------------------


async def test_analytics_resolved_issues_counts_only_latest_passing_verification(tmp_path: Path) -> None:
    db_file = tmp_path / "analytics.db"
    engine = build_engine(f"sqlite+aiosqlite:///{db_file}")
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
                    total_issues=4,
                )
            )
            session.add(ScanPage(id="p1", scan_id="s1", url="https://example.com/"))

            for idx in range(1, 5):
                session.add(
                    Issue(
                        id=f"i{idx}",
                        scan_id="s1",
                        page_id="p1",
                        rule_id="button-name",
                        impact="serious",
                        principle="robust",
                        title="Button name",
                        wcag_tags='["wcag412"]',
                        node_count=1,
                        fingerprint=f"fp-{idx}",
                    )
                )
                session.add(
                    Repair(
                        id=f"r{idx}",
                        issue_id=f"i{idx}",
                        provider="null",
                        prompt_hash=f"ph-{idx}",
                        patch_kind="markup",
                        language="html",
                        code_before="<button></button>",
                        code_after='<button aria-label="Go"></button>',
                        status="verified" if idx == 1 else "failed",
                    )
                )

            # i1: two passing verifications -> should count as 1 (not 2)
            session.add(
                Verification(
                    id="v1a",
                    repair_id="r1",
                    status="pass",
                    rule_id="button-name",
                    violations_before=1,
                    violations_after=0,
                    new_violations=0,
                    nodes_total=1,
                    nodes_resolved=1,
                    created_at="2026-12-18T01:00:00Z",
                )
            )
            session.add(
                Verification(
                    id="v1b",
                    repair_id="r1",
                    status="pass",
                    rule_id="button-name",
                    violations_before=1,
                    violations_after=0,
                    new_violations=0,
                    nodes_total=1,
                    nodes_resolved=1,
                    created_at="2026-12-18T02:00:00Z",
                )
            )
            # i2: partial verification (nodes_resolved > 0, new_violations > 0) -> must NOT count
            session.add(
                Verification(
                    id="v2",
                    repair_id="r2",
                    status="partial",
                    rule_id="button-name",
                    violations_before=2,
                    violations_after=1,
                    new_violations=1,
                    nodes_total=2,
                    nodes_resolved=1,
                    created_at="2026-12-18T01:00:00Z",
                )
            )
            # i3: failed verification -> must NOT count
            session.add(
                Verification(
                    id="v3",
                    repair_id="r3",
                    status="fail",
                    rule_id="button-name",
                    violations_before=1,
                    violations_after=1,
                    new_violations=0,
                    nodes_total=1,
                    nodes_resolved=0,
                    created_at="2026-12-18T01:00:00Z",
                )
            )
            # i4: older pass superseded by newer fail -> must NOT count
            session.add(
                Verification(
                    id="v4a",
                    repair_id="r4",
                    status="pass",
                    rule_id="button-name",
                    violations_before=1,
                    violations_after=0,
                    new_violations=0,
                    nodes_total=1,
                    nodes_resolved=1,
                    created_at="2026-12-18T01:00:00Z",
                )
            )
            session.add(
                Verification(
                    id="v4b",
                    repair_id="r4",
                    status="fail",
                    rule_id="button-name",
                    violations_before=1,
                    violations_after=1,
                    new_violations=0,
                    nodes_total=1,
                    nodes_resolved=0,
                    created_at="2026-12-18T03:00:00Z",
                )
            )
            await session.commit()

            overview = await analytics_repo.overview(session, 30)
            assert overview["resolved_issues"] == 1
    finally:
        await engine.dispose()


# ---------------------------------------------------------------------------
# Priority 5: Refusal creates persistent deduplicated ManualReview record
# ---------------------------------------------------------------------------


async def test_repair_refusal_creates_deduplicated_manual_review_record(tmp_path: Path) -> None:
    db_file = tmp_path / "mr_refusal.db"
    ev_dir = tmp_path / "evidence"
    ev_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        _env_file=None,
        env="test",
        database_url=f"sqlite+aiosqlite:///{db_file}",
        evidence_dir=ev_dir,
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
                    id="scan-mr",
                    status="completed",
                    target_type="url",
                    target_input="https://example.com/",
                    wcag_level="AA",
                    ruleset="wcag2a,wcag2aa",
                    viewport_json='{"width":1280,"height":800}',
                    total_issues=1,
                )
            )
            session.add(ScanPage(id="page-mr", scan_id="scan-mr", url="https://example.com/"))
            session.add(
                Issue(
                    id="issue-mr",
                    scan_id="scan-mr",
                    page_id="page-mr",
                    rule_id="button-name",
                    impact="serious",
                    principle="robust",
                    title="Buttons must have discernible text",
                    wcag_tags='["wcag412"]',
                    node_count=1,
                    fingerprint="fp-mr",
                )
            )
            session.add(
                IssueNode(
                    id="node-mr",
                    issue_id="issue-mr",
                    ordinal=0,
                    target_selectors='["#icon-only"]',
                    html_snippet='<button id="icon-only"><svg aria-hidden="true"></svg></button>',
                    failure_summary="Element has no accessible name",
                )
            )
            await session.commit()

            # First refusal creates 1 ManualReview record
            with pytest.raises(AppError) as exc1:
                await repair_service.suggest(session, settings, "issue-mr", RepairOptions(provider="null", mode="minimal"))
            assert exc1.value.status_code == 503
            mr_id_1 = exc1.value.details["manual_review"]["id"]
            assert mr_id_1

            # Second refusal reuses the same open ManualReview record (no duplicate)
            with pytest.raises(AppError) as exc2:
                await repair_service.suggest(session, settings, "issue-mr", RepairOptions(provider="null", mode="minimal"))
            assert exc2.value.details["manual_review"]["id"] == mr_id_1

            records, total = await manual_review_repo.get_for_issue(session, "issue-mr")
            assert total == 1
            assert records[0].id == mr_id_1
            assert records[0].status == "pending"
    finally:
        await engine.dispose()
