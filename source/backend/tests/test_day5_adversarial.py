"""Day 5 adversarial quality tests: repair intelligence, semantic verification, deduplication, and Manual Review E2E."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.ai.base import RepairContext, RepairDraft, RepairNode, RepairRequest
from app.ai.errors import AIUnavailableError
from app.ai.providers.null_provider import NullProvider
from app.core.config import Settings
from app.db.init_db import init_db
from app.db.session import build_engine, build_session_factory
from app.main import create_app
from app.models import Issue, IssueNode, Repair, Scan, ScanPage
from app.repair.context import build_enriched_context, build_multi_node_context
from app.repair.deduplication import canonical_patch_signature, detect_conflicting_patches
from app.repair.verification_engine import verify_semantic_repair
from app.schemas.repair import RepairOptions
from app.services import repair_service


# ---------------------------------------------------------------------------
# 1. Adversarial Repair Cases
# ---------------------------------------------------------------------------


def test_adversarial_similar_but_different_elements_never_merge_evidence() -> None:
    doc = (
        '<!doctype html><html lang="en"><body>'
        '<button id="btn-save" type="button" aria-describedby="tip-save"><svg aria-hidden="true"></svg></button>'
        '<span id="tip-save">Save changes</span>'
        '<button id="btn-other" type="button"><svg aria-hidden="true"></svg></button>'
        "</body></html>"
    )
    # First node has no evidence, second node has aria-describedby: evidence must NOT leak from btn-save to btn-other
    ctx_other = build_multi_node_context(
        doc,
        [RepairNode(selectors=("#btn-other",), html_snippet='<button id="btn-other" type="button"><svg aria-hidden="true"></svg></button>', failure_summary="button-name")],
    )
    assert ctx_other is not None
    assert ctx_other.target.attribute("id") == "btn-other"
    assert ctx_other.target.aria.aria_describedby is None


def test_adversarial_duplicate_findings_different_selectors_detected() -> None:
    doc = '<!doctype html><html lang="en"><body><button id="b1" class="primary"><svg aria-hidden="true"></svg></button></body></html>'
    nodes = [
        RepairNode(selectors=("#b1",), html_snippet='<button id="b1" class="primary"><svg aria-hidden="true"></svg></button>', failure_summary="x"),
        RepairNode(selectors=("button.primary",), html_snippet='<button id="b1" class="primary"><svg aria-hidden="true"></svg></button>', failure_summary="x"),
    ]
    ctx = build_multi_node_context(doc, nodes)
    assert ctx is not None
    assert len(ctx.node_summaries) == 2
    assert ctx.target.attribute("id") == "b1"


@pytest.mark.parametrize(
    ("rule_id", "selector", "html"),
    [
        ("button-name", "#empty-btn", '<!doctype html><html lang="en"><body><button id="empty-btn"><svg aria-hidden="true"></svg></button></body></html>'),
        ("button-name", "#broken-ref", '<!doctype html><html lang="en"><body><button id="broken-ref" aria-labelledby="does-not-exist"><svg aria-hidden="true"></svg></button></body></html>'),
        ("aria-hidden-focus", "#hid-btn", '<!doctype html><html lang="en"><body><div aria-hidden="true"><button id="hid-btn">Hidden</button></div></body></html>'),
        ("aria-roles", "#bad-role", '<!doctype html><html lang="en"><body><div id="bad-role" role="superwidget">Widget</div></body></html>'),
        ("html-has-lang", "html", '<!doctype html><html id="root"><body><p>Bonjour / Hello</p></body></html>'),
    ],
)
async def test_adversarial_insufficient_or_unsafe_cases_are_refused(
    rule_id: str, selector: str, html: str
) -> None:
    snippet = '<html id="root">' if selector == "html" else html.split("<body>")[1].split("</body>")[0]
    if "<div aria-hidden=" in snippet:
        snippet = '<button id="hid-btn">Hidden</button>'
    req = RepairRequest(
        rule_id=rule_id,
        impact="serious",
        principle="robust",
        title=rule_id,
        description=rule_id,
        help_url="",
        wcag_tags=("wcag412",),
        node_count=1,
        nodes=(RepairNode(selectors=(selector,), html_snippet=snippet, failure_summary=rule_id),),
        mode="minimal",
        document_root_tag='<html id="root">' if selector == "html" else None,
    )
    ctx = RepairContext(enriched=build_enriched_context(html, snippet))
    with pytest.raises(AIUnavailableError) as exc:
        await NullProvider().suggest_repair_with_context(req, ctx)
    assert isinstance(exc.value.details.get("manual_review"), dict)


async def test_adversarial_multilingual_and_misleading_visible_text() -> None:
    # Multilingual valid normalization: es_MX -> es-MX
    html_es = '<!doctype html><html id="root-es" lang="es_MX"><body><button id="b-es">Guardar</button></body></html>'
    req_es = RepairRequest(
        rule_id="html-lang-valid",
        impact="serious",
        principle="understandable",
        title="html-lang-valid",
        description="Invalid underscore lang",
        help_url="",
        wcag_tags=("wcag311",),
        node_count=1,
        nodes=(RepairNode(selectors=("html",), html_snippet='<html id="root-es" lang="es_MX">', failure_summary="es_MX"),),
        mode="minimal",
        document_root_tag='<html id="root-es" lang="es_MX">',
    )
    ctx_es = RepairContext(enriched=build_enriched_context(html_es, '<html id="root-es" lang="es_MX">'))
    draft_es = await NullProvider().suggest_repair_with_context(req_es, ctx_es)
    assert "es-MX" in draft_es.code_after


# ---------------------------------------------------------------------------
# 2. Adversarial Semantic Verification Challenges
# ---------------------------------------------------------------------------


def test_verification_engine_adversarial_challenges() -> None:
    base = '<!doctype html><html lang="en"><body><main><button id="b1">Submit</button><p id="sib">Keep</p></main></body></html>'

    # 1. axe passes but accessible name is generic ("action") -> FAILED
    r1 = verify_semantic_repair(
        before_html='<!doctype html><html lang="en"><body><main><button id="b1"><svg aria-hidden="true"></svg></button></main></body></html>',
        after_html='<!doctype html><html lang="en"><body><main><button id="b1" aria-label="action"><svg aria-hidden="true"></svg></button></main></body></html>',
        rule_id="button-name",
        target_selector="#b1",
        patch_kind="markup",
        axe_before_nodes=1,
        axe_after_nodes=0,
        new_violations=0,
    )
    assert r1.outcome == "FAILED"

    # 2. Resolves target but introduces new violation -> FAILED
    r2 = verify_semantic_repair(
        before_html=base,
        after_html=base.replace('id="b1"', 'id="b1" aria-label="Submit"'),
        rule_id="button-name",
        target_selector="#b1",
        patch_kind="markup",
        axe_before_nodes=1,
        axe_after_nodes=0,
        new_violations=1,
    )
    assert r2.outcome == "FAILED"

    # 3. Target repaired but sibling markup changed -> FAILED
    r3 = verify_semantic_repair(
        before_html=base,
        after_html=base.replace('id="b1"', 'id="b1" aria-label="Submit"').replace("Keep", "Altered"),
        rule_id="button-name",
        target_selector="#b1",
        patch_kind="markup",
        axe_before_nodes=1,
        axe_after_nodes=0,
        new_violations=0,
    )
    assert r3.outcome == "FAILED"
    assert r3.preservation_ok is False

    # 4. aria-labelledby points to an empty element -> FAILED
    r4 = verify_semantic_repair(
        before_html='<!doctype html><html lang="en"><body><main><span id="empty-lbl"></span><button id="b1"></button></main></body></html>',
        after_html='<!doctype html><html lang="en"><body><main><span id="empty-lbl"></span><button id="b1" aria-labelledby="empty-lbl"></button></main></body></html>',
        rule_id="button-name",
        target_selector="#b1",
        patch_kind="markup",
        axe_before_nodes=1,
        axe_after_nodes=0,
        new_violations=0,
    )
    assert r4.outcome == "FAILED"

    # 5. Dialog receives a name but lacks focusable control -> MANUAL_REVIEW
    r5 = verify_semantic_repair(
        before_html='<!doctype html><html lang="en"><body><main><div id="dlg" role="dialog"><h2 id="h">Info</h2></div></main></body></html>',
        after_html='<!doctype html><html lang="en"><body><main><div id="dlg" role="dialog" aria-labelledby="h"><h2 id="h">Info</h2></div></main></body></html>',
        rule_id="aria-dialog-name",
        target_selector="#dlg",
        patch_kind="markup",
        axe_before_nodes=1,
        axe_after_nodes=0,
        new_violations=0,
    )
    assert r5.outcome == "MANUAL_REVIEW"

    # 6. Partial node resolution -> PARTIALLY_VERIFIED
    r6 = verify_semantic_repair(
        before_html=base.replace("Submit", "Save invoice"),
        after_html=base.replace("Submit", "Save invoice").replace('id="b1"', 'id="b1" aria-label="Save invoice"'),
        rule_id="button-name",
        target_selector="#b1",
        patch_kind="markup",
        axe_before_nodes=2,
        axe_after_nodes=1,
        new_violations=0,
    )
    assert r6.outcome == "PARTIALLY_VERIFIED"


# ---------------------------------------------------------------------------
# 3. Deduplication Reliability
# ---------------------------------------------------------------------------


def test_deduplication_distinguishes_targets_and_semantic_differences() -> None:
    s_b1 = canonical_patch_signature("markup", '<button id="b1" aria-label="Save"></button>')
    s_b2 = canonical_patch_signature("markup", '<button id="b2" aria-label="Save"></button>')
    s_b1_reordered = canonical_patch_signature("markup", '<button aria-label="Save" id="b1"></button>')
    assert s_b1 == s_b1_reordered
    assert s_b1 != s_b2  # Different targets never merge

    existing = Repair(
        id="r-exist-1",
        issue_id="i1",
        provider="null",
        prompt_hash="h1",
        patch_kind="markup",
        language="html",
        code_before='<button id="b1"></button>',
        code_after='<button id="b1" aria-label="Archive"></button>',
        status="verified",
    )
    conflict = RepairDraft(
        code_before='<button id="b1"></button>',
        code_after='<button id="b1" aria-label="Delete"></button>',
        language="html",
        patch_kind="markup",
        rationale="r",
        caveats=(),
    )
    assert len(detect_conflicting_patches([existing], conflict)) == 1


# ---------------------------------------------------------------------------
# 4. Complete Manual Review E2E Workflow + DB Restart
# ---------------------------------------------------------------------------


async def test_manual_review_full_lifecycle_and_db_restart(tmp_path: Path) -> None:
    db_file = tmp_path / "d5_mr.db"
    ev_dir = tmp_path / "ev"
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
                    id="s-d5",
                    status="completed",
                    target_type="url",
                    target_input="https://example.com/",
                    wcag_level="AA",
                    ruleset="wcag2a,wcag2aa",
                    viewport_json='{"width":1280,"height":800}',
                    total_issues=1,
                )
            )
            await session.flush()
            session.add(ScanPage(id="p-d5", scan_id="s-d5", url="https://example.com/"))
            await session.flush()
            session.add(
                Issue(
                    id="i-d5",
                    scan_id="s-d5",
                    page_id="p-d5",
                    rule_id="button-name",
                    impact="serious",
                    principle="robust",
                    title="Button name",
                    wcag_tags='["wcag412"]',
                    node_count=1,
                    fingerprint="fp-d5",
                )
            )
            await session.flush()
            session.add(
                IssueNode(
                    id="n-d5",
                    issue_id="i-d5",
                    ordinal=0,
                    target_selectors='["#icon-d5"]',
                    html_snippet='<button id="icon-d5"><svg aria-hidden="true"></svg></button>',
                    failure_summary="No name",
                )
            )
            await session.commit()

            with pytest.raises(Exception) as exc1:
                await repair_service.suggest(session, settings, "i-d5", RepairOptions(provider="null", mode="minimal"))
            mr_id = exc1.value.details["manual_review"]["id"]

            # Repeated refusal does not duplicate
            with pytest.raises(Exception) as exc2:
                await repair_service.suggest(session, settings, "i-d5", RepairOptions(provider="null", mode="minimal"))
            assert exc2.value.details["manual_review"]["id"] == mr_id
    finally:
        await engine.dispose()

    # HTTP lifecycle: assignment -> awaiting_evidence -> in_progress -> resolved -> closed + invalid transition rejected
    with TestClient(create_app(settings)) as client:
        assert client.post(f"/api/v1/manual-reviews/{mr_id}/status", params={"new_status": "resolved"}).status_code == 400
        assert client.patch(f"/api/v1/manual-reviews/{mr_id}", json={"reviewer_id": "qa-lead", "review_notes": "Checking icon"}).status_code == 200
        for st in ("in_progress", "awaiting_evidence", "in_progress", "resolved", "closed"):
            resp = client.post(f"/api/v1/manual-reviews/{mr_id}/status", params={"new_status": st, "actor_id": "qa-lead"})
            assert resp.status_code == 200

    # Reopen DB and verify full history persisted
    with TestClient(create_app(settings)) as client2:
        final = client2.get(f"/api/v1/manual-reviews/{mr_id}")
        assert final.status_code == 200
        data = final.json()
        assert data["status"] == "closed"
        assert data["reviewer_id"] == "qa-lead"
        assert data["review_notes"] == "Checking icon"
        assert [h["to_status"] for h in data["history"]] == [
            "pending",
            "in_progress",
            "awaiting_evidence",
            "in_progress",
            "resolved",
            "closed",
        ]
