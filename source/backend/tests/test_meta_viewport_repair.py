from __future__ import annotations

import pytest
from types import SimpleNamespace
import asyncio
import json
import sqlite3
from fastapi.testclient import TestClient

from app.ai.base import RepairContext, RepairDraft, RepairNode, RepairRequest
from app.core.config import Settings
from app.db.init_db import init_db
from app.db.session import build_engine, build_session_factory
from app.ai.errors import AIUnavailableError
from app.ai.errors import AIInvalidOutputError
from app.ai.validators import validate_repair
from app.main import create_app
from app.models import Issue, IssueNode, Scan, ScanPage
from app.repair.context import build_enriched_context
from app.repair.deduplication import canonical_patch_signature, detect_conflicting_patches
from app.repair.strategy_engine import RepairStrategyEngine
from app.repair.verification_engine import verify_semantic_repair
from app.scanner.browser import BrowserManager
from app.scanner.sandbox import SandboxPatch, apply_patch_to_document, render_and_scan


def request(content: str | None, *, snippet_override: str | None = None, nodes=None):
    tag = snippet_override or ('<meta name="viewport" content="' + content + '">' if content is not None else '<meta name="viewport">')
    doc = '<!doctype html><html><head>' + tag + '<meta name="theme-color" content="#fff"></head><body><main>Keep this</main></body></html>'
    node_items = nodes if nodes is not None else (RepairNode(("meta[name=viewport]",), tag, "viewport restricted"),)
    ctx = RepairContext(build_enriched_context(doc, tag))
    req = RepairRequest("meta-viewport", "moderate", "adaptable", "Viewport zoom is restricted", "", "", ("wcag144",), len(node_items), tuple(node_items), "minimal")
    return req, ctx, doc


@pytest.mark.parametrize("content,removed", [
    ("width=device-width, user-scalable=no", "user-scalable=no"),
    ("width=device-width, maximum-scale=1", "maximum-scale=1"),
    ("width=device-width, maximum-scale=1.5", "maximum-scale=1.5"),
    ("width=device-width, user-scalable=no, maximum-scale=1", "user-scalable=no"),
    ("width=device-width, initial-scale=1, interactive-widget=resizes-content, maximum-scale=1", "maximum-scale=1"),
    (" WIDTH = device-width ; INITIAL-SCALE = 1 ; USER-SCALABLE = NO ", "USER-SCALABLE = NO"),
    ("width=device-width, maximum-scale=1, maximum-scale=1", "maximum-scale=1"),
])
def test_repairs_restrictions_and_preserves_other_directives(content, removed):
    req, ctx, _ = request(content)
    draft = RepairStrategyEngine().generate_repair(req, ctx)
    assert removed.casefold() not in draft.code_after.casefold()
    for directive in ("width=device-width", "initial-scale=1", "interactive-widget=resizes-content"):
        if directive in content.casefold():
            assert directive in draft.code_after.casefold()


@pytest.mark.parametrize("content", ["width=device-width, maximum-scale=large", "width=device-width, maximum-scale=0", "width=device-width, user-scalable=no, user-scalable=yes"])
def test_refuses_malformed_or_ambiguous_values(content):
    req, ctx, _ = request(content)
    with pytest.raises(AIUnavailableError) as error:
        RepairStrategyEngine().generate_repair(req, ctx)
    assert error.value.details["gemini_relevant"] is False
    assert error.value.details["refusal_category"] == "insufficient_evidence"


def test_missing_content_and_ambiguous_nodes_refuse():
    req, ctx, _ = request(None)
    with pytest.raises(AIUnavailableError) as missing_error:
        RepairStrategyEngine().generate_repair(req, ctx)
    assert missing_error.value.details["gemini_relevant"] is False
    assert missing_error.value.details["refusal_category"] == "insufficient_evidence"
    assert missing_error.value.details["missing_evidence"]
    assert missing_error.value.details["manual_review"]["affected_elements"]
    req, ctx, _ = request("user-scalable=no", nodes=(RepairNode(("meta[name=viewport]",), '<meta name="viewport" content="user-scalable=no">', ""), RepairNode(("meta[name=viewport]",), '<meta name="viewport" content="user-scalable=no">', "")))
    with pytest.raises(AIUnavailableError):
        RepairStrategyEngine().generate_repair(req, ctx)


def test_canonical_viewport_repairs_deduplicate_and_conflicts_are_reported():
    req, ctx, _ = request("width=device-width, user-scalable=no")
    draft = RepairStrategyEngine().generate_repair(req, ctx)
    repeated = RepairStrategyEngine().generate_repair(req, ctx)
    assert canonical_patch_signature(draft.patch_kind, draft.code_after) == canonical_patch_signature(repeated.patch_kind, repeated.code_after)
    existing = SimpleNamespace(id="repair-12345678", patch_kind="markup", code_before=draft.code_before, code_after=draft.code_after, status="suggested")
    assert detect_conflicting_patches([existing], repeated) == []
    conflicting = RepairDraft(code_before=draft.code_before, code_after=draft.code_before.replace("user-scalable=no", "maximum-scale=3"), language="html", patch_kind="markup", rationale="conflict", caveats=())
    conflicts = detect_conflicting_patches([existing], conflicting)
    assert conflicts and "content" in conflicts[0]


def test_duplicate_viewport_target_and_unrelated_content_change_fail_safely():
    snippet = '<meta name="viewport" content="width=device-width, user-scalable=no">'
    document = '<html><head>' + snippet + '<meta name="viewport" content="width=device-width"></head><body>Keep</body></html>'
    req = RepairRequest("meta-viewport", "moderate", "adaptable", "Viewport zoom is restricted", "", "", ("wcag144",), 1, (RepairNode(("meta[name=viewport]",), snippet, ""),), "minimal")
    ctx = RepairContext(build_enriched_context(document, snippet))
    with pytest.raises(AIUnavailableError) as error:
        RepairStrategyEngine().generate_repair(req, ctx)
    assert error.value.details["gemini_relevant"] is False

    broad_req, broad_ctx, _ = request("user-scalable=no", nodes=(RepairNode(("meta",), snippet, ""),))
    with pytest.raises(AIUnavailableError) as broad_error:
        RepairStrategyEngine().generate_repair(broad_req, broad_ctx)
    assert "selector" in str(broad_error.value.details["missing_evidence"])

    before = '<html><head><meta name="viewport" content="width=device-width, maximum-scale=1"></head><body><main>Keep</main></body></html>'
    after = before.replace(", maximum-scale=1", "").replace("Keep", "Removed")
    result = verify_semantic_repair(before_html=before, after_html=after, rule_id="meta-viewport", target_selector="meta[name=viewport]", patch_kind="markup", axe_before_nodes=1, axe_after_nodes=0, new_violations=0)
    assert result.outcome == "FAILED"
    assert result.checks["viewport_semantics_ok"] is False


def test_validator_allows_only_existing_viewport_meta_target():
    with pytest.raises(AIInvalidOutputError):
        validate_repair({"code_before": '<button id="x">Go</button>', "code_after": '<meta name="viewport" content="width=device-width">', "language": "html", "rationale": "change", "caveats": []}, mode="minimal", original_snippet='<button id="x">Go</button>', selectors=("#x",))


def test_repair_studio_api_generates_and_reuses_viewport_patch(tmp_path):
    settings = Settings(_env_file=None, env="test", database_url=f"sqlite+aiosqlite:///{(tmp_path / 'viewport.db').as_posix()}", evidence_dir=tmp_path / "evidence", frontend_dist=tmp_path / "dist", browser_enabled=True, log_level="WARNING")

    async def seed():
        engine = build_engine(settings.database_url)
        factory = build_session_factory(engine)
        await init_db(engine, factory)
        async with factory() as session:
            session.add(Scan(id="scan-vp", status="completed", stage="completed", target_type="demo", target_input="viewport", demo_slug="viewport", page_title="Viewport page", score=90))
            session.add(ScanPage(id="page-vp", scan_id="scan-vp", url="https://demo.invalid/viewport", title="Viewport page", document_path="document.html"))
            session.add(Issue(id="issue-vp", scan_id="scan-vp", page_id="page-vp", rule_id="meta-viewport", impact="moderate", principle="adaptable", title="Viewport zoom is restricted", description="Zoom is restricted", help_url="https://example.invalid/rule", wcag_tags=json.dumps(["wcag144"]), node_count=1, health_cost=2, fingerprint="viewport-fingerprint"))
            session.add(IssueNode(id="node-vp", issue_id="issue-vp", ordinal=1, target_selectors=json.dumps(["meta[name=viewport]"]), html_snippet='<meta name="viewport" content="width=device-width, user-scalable=no">', failure_summary="user-scalable=no"))
            session.add(ScanPage(id="page-vp-missing", scan_id="scan-vp", url="https://demo.invalid/viewport-missing", title="Viewport page", document_path="missing.html"))
            session.add(Issue(id="issue-vp-missing", scan_id="scan-vp", page_id="page-vp-missing", rule_id="meta-viewport", impact="moderate", principle="adaptable", title="Viewport evidence missing", description="The captured declaration is incomplete", help_url="https://example.invalid/rule", wcag_tags=json.dumps(["wcag144"]), node_count=1, health_cost=2, fingerprint="viewport-missing-fingerprint"))
            session.add(IssueNode(id="node-vp-missing", issue_id="issue-vp-missing", ordinal=1, target_selectors=json.dumps(["meta[name=viewport]"]), html_snippet='<meta name="viewport">', failure_summary="content missing"))
            await session.commit()
        await engine.dispose()

    asyncio.run(seed())
    evidence_dir = settings.evidence_dir / "scan-vp"
    evidence_dir.mkdir(parents=True)
    (evidence_dir / "document.html").write_text('<!doctype html><html lang="en"><head><title>Viewport page</title><meta name="viewport" content="width=device-width, user-scalable=no"></head><body><main>Keep this text</main></body></html>', encoding="utf-8")
    (evidence_dir / "missing.html").write_text('<!doctype html><html lang="en"><head><title>Viewport page</title><meta name="viewport"></head><body><main>Keep this text</main></body></html>', encoding="utf-8")
    with TestClient(create_app(settings)) as client:
        first = client.post("/api/v1/issues/issue-vp/repairs", json={})
        second = client.post("/api/v1/issues/issue-vp/repairs", json={})
        preview = client.post(f"/api/v1/repairs/{first.json()['id']}/sandbox-preview") if first.status_code == 201 else None
        verification = client.post(f"/api/v1/repairs/{first.json()['id']}/verify") if first.status_code == 201 else None
        refusal1 = client.post("/api/v1/issues/issue-vp-missing/repairs", json={})
        refusal2 = client.post("/api/v1/issues/issue-vp-missing/repairs", json={})
    assert first.status_code == 201, first.text
    assert first.json()["provider"] == "null"
    assert first.json()["code_after"] == '<meta name="viewport" content="width=device-width">'
    assert second.status_code == 200, second.text
    assert second.json()["id"] == first.json()["id"]
    assert preview is not None and preview.status_code == 200, preview.text if preview is not None else "No preview response"
    assert "user-scalable=no" in preview.json()["before_html"]
    assert "user-scalable=no" not in preview.json()["after_html"]
    assert verification is not None and verification.status_code == 201, verification.text if verification is not None else "No verification response"
    assert verification.json()["status"] == "pass"
    assert verification.json()["evidence"]["semantic_outcome"] == "VERIFIED"
    assert refusal1.status_code == refusal2.status_code == 503
    refusal_details = refusal1.json()["error"]["details"]
    assert refusal_details["gemini_relevant"] is False
    assert refusal_details["refusal_category"] == "insufficient_evidence"
    assert refusal_details["missing_evidence"]
    assert refusal_details["affected_elements"]
    assert refusal_details["recommended_action"]
    assert refusal_details["verification_requirements"]
    with sqlite3.connect(tmp_path / "viewport.db") as connection:
        unresolved = connection.execute("SELECT COUNT(*) FROM manual_reviews WHERE issue_id = ? AND status != 'closed'", ("issue-vp-missing",)).fetchone()[0]
    assert unresolved == 1


def test_semantic_verification_checks_restriction_and_unrelated_dom():
    before = '<html><head><meta name="viewport" content="width=device-width, maximum-scale=1"><meta name="theme-color" content="#fff"></head><body><main>Keep</main></body></html>'
    after = before.replace(", maximum-scale=1", "")
    result = verify_semantic_repair(before_html=before, after_html=after, rule_id="meta-viewport", target_selector="meta[name=viewport]", patch_kind="markup", axe_before_nodes=1, axe_after_nodes=0, new_violations=0)
    assert result.outcome == "VERIFIED", result.to_dict()
    assert result.checks["viewport_semantics_ok"] is True
    broken = after.replace("width=device-width", "user-scalable=no")
    failed = verify_semantic_repair(before_html=before, after_html=broken, rule_id="meta-viewport", target_selector="meta[name=viewport]", patch_kind="markup", axe_before_nodes=1, axe_after_nodes=0, new_violations=0)
    assert failed.outcome == "FAILED"
    assert failed.checks["viewport_semantics_ok"] is False


def test_installed_chrome_sandbox_removes_viewport_violation():
    import asyncio
    from pathlib import Path

    chrome = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    assert chrome.exists(), "Installed Google Chrome is required for this sandbox check."

    async def run():
        browser = BrowserManager(headless=True, engine="chromium", channel="chrome")
        assert await browser.start(), browser.last_error
        try:
            before_doc = '<!doctype html><html lang="en"><head><meta name="viewport" content="width=device-width, user-scalable=no"><title>Zoom test</title></head><body><main>Readable content</main></body></html>'
            after_doc = await apply_patch_to_document(browser, document=before_doc, patch=SandboxPatch(kind="markup", selector="meta[name=viewport]", code='<meta name="viewport" content="width=device-width">'))
            before = await render_and_scan(browser, document=before_doc, ruleset="wcag2a,wcag2aa,wcag21a,wcag21aa,wcag22aa", viewport={"width": 1280, "height": 800})
            after = await render_and_scan(browser, document=after_doc, ruleset="wcag2a,wcag2aa,wcag21a,wcag21aa,wcag22aa", viewport={"width": 1280, "height": 800})
            assert any(v.get("id") == "meta-viewport" for v in before.violations)
            assert not any(v.get("id") == "meta-viewport" for v in after.violations)
        finally:
            await browser.stop()

    asyncio.run(run())
