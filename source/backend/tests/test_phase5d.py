"""Phase 5D focused tests: dataset integrity, strategies, manual review E2E, and Chrome verification."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.ai.base import RepairContext, RepairNode, RepairRequest
from app.ai.errors import AIUnavailableError
from app.ai.providers.null_provider import NullProvider
from app.core.config import Settings
from app.db.init_db import init_db
from app.db.session import build_engine, build_session_factory
from app.main import create_app
from app.models import Issue, Repair, Scan, ScanPage
from app.repair.context import build_enriched_context
from app.repair.manual_review import guidance_from_request
from app.scanner.browser import BrowserManager
from app.scanner.node_context import document_root_tag
from app.scanner.sandbox import SandboxPatch, apply_patch_to_document, render_and_scan
from benchmark.phase5d_eval import validate_phase5d_dataset

ROOT = Path(__file__).resolve().parents[2]
FIXTURES_DIR = ROOT / "benchmark" / "phase5d_eval_fixtures"
DATASET_PATH = ROOT / "benchmark" / "phase5d_eval_dataset.json"


# ---------------------------------------------------------------------------
# 1. Dataset & Manifest Integrity
# ---------------------------------------------------------------------------


def test_phase5d_dataset_manifest_and_independence() -> None:
    dataset, manifest, problems = validate_phase5d_dataset()
    assert problems == [], f"Manifest validation problems: {problems}"
    assert manifest["fixture_count"] >= 30
    assert len(dataset["cases"]) == manifest["fixture_count"]
    categories = {c["category"] for c in dataset["cases"]}
    assert categories == {
        "complex-aria-widgets",
        "icon-only-controls",
        "multilingual",
        "forms-and-validation",
        "structural-accessibility",
    }


# ---------------------------------------------------------------------------
# 2. Category Strategy & Refusal Tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("fixture_file", "rule_id", "selector", "expected_substr"),
    [
        ("p5d_aria_dialog_with_heading.html", "aria-dialog-name", "#p5d-dialog-heading", "aria-labelledby"),
        ("p5d_icon_describedby.html", "button-name", "#p5d-icon-desc-btn", 'aria-labelledby="p5d-archive-tip"'),
        ("p5d_lang_invalid_root.html", "html-lang-valid", "html", "en-GB"),
        ("p5d_form_orphan_label.html", "label", "#p5d-email", "Account email"),
        ("p5d_struct_heading_skip.html", "heading-order", "#p5d-skipped-h4", "<h2"),
    ],
)
async def test_phase5d_positive_repairs_across_categories(
    fixture_file: str, rule_id: str, selector: str, expected_substr: str
) -> None:
    html = (FIXTURES_DIR / fixture_file).read_text(encoding="utf-8")
    snippet = (document_root_tag(html) or "<html>") if selector == "html" else _extract_snippet(html, selector)
    req = RepairRequest(
        rule_id=rule_id,
        impact="serious",
        principle="robust",
        title=rule_id,
        description=rule_id,
        help_url="",
        wcag_tags=("wcag2a",),
        node_count=1,
        nodes=(RepairNode(selectors=(selector,), html_snippet=snippet, failure_summary=rule_id),),
        mode="minimal",
        document_root_tag=document_root_tag(html),
    )
    ctx = RepairContext(enriched=build_enriched_context(html, snippet))
    draft = await NullProvider().suggest_repair_with_context(req, ctx)
    assert expected_substr in draft.code_after


@pytest.mark.parametrize(
    ("fixture_file", "rule_id", "selector"),
    [
        ("p5d_aria_dialog_no_heading.html", "aria-dialog-name", "#p5d-dialog-nohead"),
        ("p5d_icon_missing_evidence.html", "button-name", "#p5d-icon-empty"),
        ("p5d_icon_broken_labelledby.html", "button-name", "#p5d-icon-broken-ref"),
        ("p5d_lang_missing.html", "html-has-lang", "html"),
        ("p5d_lang_invalid_unrecoverable.html", "html-lang-valid", "html"),
        ("p5d_form_placeholder_only.html", "label", "#p5d-phone"),
        ("p5d_struct_nested_interactive.html", "nested-interactive", "#p5d-card-link"),
        ("p5d_struct_hidden_focus_and_tabindex.html", "aria-hidden-focus", "#p5d-hidden-btn"),
    ],
)
async def test_phase5d_refusals_emit_structured_manual_review_guidance(
    fixture_file: str, rule_id: str, selector: str
) -> None:
    html = (FIXTURES_DIR / fixture_file).read_text(encoding="utf-8")
    snippet = (document_root_tag(html) or "<html>") if selector == "html" else _extract_snippet(html, selector)
    req = RepairRequest(
        rule_id=rule_id,
        impact="serious",
        principle="robust",
        title=rule_id,
        description=rule_id,
        help_url="",
        wcag_tags=("wcag2a",),
        node_count=1,
        nodes=(RepairNode(selectors=(selector,), html_snippet=snippet, failure_summary=rule_id),),
        mode="minimal",
        document_root_tag=document_root_tag(html),
    )
    ctx = RepairContext(enriched=build_enriched_context(html, snippet))
    with pytest.raises(AIUnavailableError) as exc_info:
        await NullProvider().suggest_repair_with_context(req, ctx)
    guidance = exc_info.value.details.get("manual_review")
    assert isinstance(guidance, dict)
    assert guidance["refusal_reason"]
    assert guidance["recommended_action"]
    assert guidance["verification_steps"]


def _extract_snippet(html: str, selector: str) -> str:
    target_id = selector.lstrip("#")
    idx = html.find(f'id="{target_id}"')
    assert idx != -1, f"Selector {selector} not found"
    start = html.rfind("<", 0, idx)
    tag = html[start + 1 :].split()[0].rstrip(">")
    end_tag = f"</{tag}>"
    end = html.find(end_tag, idx)
    if end == -1:
        end = html.find(">", idx) + 1
    else:
        end += len(end_tag)
    return html[start:end]


# ---------------------------------------------------------------------------
# 3. End-to-End Manual Review Workflow Integration
# ---------------------------------------------------------------------------


def _build_settings(tmp_path: Path) -> Settings:
    db_file = tmp_path / "phase5d-mr.db"
    return Settings(
        _env_file=None,
        env="test",
        database_url=f"sqlite+aiosqlite:///{db_file}",
        evidence_dir=tmp_path / "evidence",
        frontend_dist=tmp_path / "frontend-dist",
        browser_enabled=False,
        log_level="WARNING",
    )


def _seed_scan_issue_repair(settings: Settings) -> None:
    async def _seed() -> None:
        engine = build_engine(settings.database_url)
        factory = build_session_factory(engine)
        await init_db(engine, factory)
        async with factory() as session:
            session.add(
                Scan(
                    id="p5d-scan-1",
                    status="completed",
                    target_type="url",
                    target_input="https://example.com/",
                    requested_url="https://example.com/",
                    page_title="Phase 5D",
                    wcag_level="AA",
                    ruleset="wcag2a,wcag2aa",
                    viewport_json='{"width":1280,"height":800}',
                    total_issues=1,
                    count_serious=1,
                )
            )
            session.add(ScanPage(id="p5d-page-1", scan_id="p5d-scan-1", url="https://example.com/", title="Phase 5D"))
            session.add(
                Issue(
                    id="p5d-issue-1",
                    scan_id="p5d-scan-1",
                    page_id="p5d-page-1",
                    rule_id="button-name",
                    impact="serious",
                    principle="robust",
                    title="Buttons must have discernible text",
                    description="Icon button has no accessible name.",
                    wcag_tags='["wcag2a"]',
                    node_count=1,
                    fingerprint="sha1:p5d-button-name|#p5d-icon-empty",
                )
            )
            session.add(
                Repair(
                    id="p5d-repair-1",
                    issue_id="p5d-issue-1",
                    provider="null",
                    prompt_hash="p5d-hash",
                    patch_kind="markup",
                    language="html",
                    code_before='<button id="p5d-icon-empty"></button>',
                    code_after='<button id="p5d-icon-empty"></button>',
                    diff="",
                    rationale="Refused for manual review.",
                    status="refused",
                    created_at="2026-12-18T00:00:00+00:00",
                )
            )
            await session.commit()
        await engine.dispose()

    asyncio.run(_seed())


def test_phase5d_end_to_end_refusal_to_manual_review_lifecycle(tmp_path: Path) -> None:
    """Scan -> Issue -> Repair refusal -> ManualReview -> Assignment -> Transitions -> Resolution -> Closure -> DB reopen."""
    html = (FIXTURES_DIR / "p5d_icon_missing_evidence.html").read_text(encoding="utf-8")
    snippet = _extract_snippet(html, "#p5d-icon-empty")
    req = RepairRequest(
        rule_id="button-name",
        impact="serious",
        principle="robust",
        title="Buttons must have discernible text",
        description="Icon-only button has no accessible name.",
        help_url="",
        wcag_tags=("wcag2a",),
        node_count=1,
        nodes=(RepairNode(selectors=("#p5d-icon-empty",), html_snippet=snippet, failure_summary="button-name"),),
        mode="minimal",
        document_root_tag=document_root_tag(html),
    )
    ctx = RepairContext(enriched=build_enriched_context(html, snippet))
    try:
        asyncio.run(NullProvider().suggest_repair_with_context(req, ctx))
        pytest.fail("Expected AIUnavailableError refusal")
    except AIUnavailableError as exc:
        guidance = exc.details["manual_review"]

    settings = _build_settings(tmp_path)
    _seed_scan_issue_repair(settings)

    with TestClient(create_app(settings)) as client:
        create_resp = client.post(
            "/api/v1/issues/p5d-issue-1/manual-reviews",
            json={
                "issue_id": "p5d-issue-1",
                "scan_id": "p5d-scan-1",
                "repair_id": "p5d-repair-1",
                "rule_id": "button-name",
                "category": "refused",
                "refusal_reason": guidance["refusal_reason"],
                "missing_evidence": guidance["missing_evidence"],
                "affected_elements": guidance["affected_elements"],
                "recommended_action": guidance["recommended_action"],
                "verification_requirements": guidance["verification_steps"],
            },
        )
        assert create_resp.status_code == 201, create_resp.text
        created = create_resp.json()
        review_id = created["id"]
        assert created["repair_id"] == "p5d-repair-1"
        assert created["issue_id"] == "p5d-issue-1"

        # Invalid transition rejected
        bad = client.post(f"/api/v1/manual-reviews/{review_id}/status", params={"new_status": "resolved"})
        assert bad.status_code == 400

        # Reviewer assignment & transitions: pending -> in_progress -> resolved -> closed
        patch_resp = client.patch(f"/api/v1/manual-reviews/{review_id}", json={"reviewer_id": "a11y-reviewer"})
        assert patch_resp.status_code == 200
        assert patch_resp.json()["reviewer_id"] == "a11y-reviewer"

        for st in ("in_progress", "resolved", "closed"):
            tr = client.post(
                f"/api/v1/manual-reviews/{review_id}/status",
                params={"new_status": st, "actor_id": "a11y-reviewer"},
            )
            assert tr.status_code == 200, tr.text

    # Reopen DB in a fresh app instance and verify persistence + history
    with TestClient(create_app(_build_settings(tmp_path))) as client2:
        fetched = client2.get(f"/api/v1/manual-reviews/{review_id}")
        assert fetched.status_code == 200
        data = fetched.json()
        assert data["status"] == "closed"
        assert data["refusal_reason"] == guidance["refusal_reason"]
        assert data["missing_evidence"] == guidance["missing_evidence"]
        assert data["affected_elements"] == guidance["affected_elements"]
        assert [h["to_status"] for h in data["history"]] == ["pending", "in_progress", "resolved", "closed"]


# ---------------------------------------------------------------------------
# 4. Browser-based Repair Verification (Google Chrome)
# ---------------------------------------------------------------------------


def test_phase5d_chrome_repair_verification_preserves_markup_and_resolves() -> None:
    html = (FIXTURES_DIR / "p5d_form_orphan_label.html").read_text(encoding="utf-8")

    async def _run() -> None:
        browser = BrowserManager(headless=True, engine="chromium", channel="chrome")
        assert await browser.start(), browser.last_error
        try:
            before = await render_and_scan(
                browser, document=html, ruleset="wcag2a,wcag2aa", viewport={"width": 1280, "height": 800}
            )
            assert any(v.get("id") == "label" for v in before.violations)

            snippet = _extract_snippet(html, "#p5d-email")
            req = RepairRequest(
                rule_id="label",
                impact="serious",
                principle="perceivable",
                title="Form elements must have labels",
                description="Input lacks label",
                help_url="",
                wcag_tags=("wcag2a",),
                node_count=1,
                nodes=(RepairNode(selectors=("#p5d-email",), html_snippet=snippet, failure_summary="label"),),
                mode="minimal",
                document_root_tag=document_root_tag(html),
            )
            ctx = RepairContext(enriched=build_enriched_context(html, snippet))
            draft = await NullProvider().suggest_repair_with_context(req, ctx)
            patched = await apply_patch_to_document(
                browser,
                document=html,
                patch=SandboxPatch(kind=draft.patch_kind, code=draft.code_after, selector="#p5d-email"),
            )
            after = await render_and_scan(
                browser, document=patched, ruleset="wcag2a,wcag2aa", viewport={"width": 1280, "height": 800}
            )
            assert after.violations == []
            assert "Account Recovery" in patched
            assert after.page_errors == ()
        finally:
            await browser.stop()

    asyncio.run(_run())
