"""Regression tests for email input accessible-name repair and refusal classification."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from playwright.async_api import async_playwright

from app.ai.base import RepairNode, RepairRequest
from app.ai.errors import AIUnavailableError
from app.repair.context import build_multi_node_context
from app.repair.strategy_engine import RepairContext, RepairStrategyEngine
from app.repair.verification_engine import verify_semantic_repair
from app.scanner.axe_runner import AXE_BUNDLE
from app.scanner.sandbox import SandboxPatch, apply_patch_to_document, render_and_scan
from app.scanner.browser import BrowserManager


def _req(rule_id: str, selector: str, snippet: str, mode: str = "recommended") -> RepairRequest:
    return RepairRequest(
        rule_id=rule_id,
        impact="critical",
        principle="perceivable",
        title="Form elements must have labels",
        description="Ensure every form element has a label",
        help_url="https://dequeuniversity.com/rules/axe/4.14/label",
        wcag_tags=("wcag2a", "wcag412"),
        node_count=1,
        nodes=(
            RepairNode(
                selectors=(selector,),
                html_snippet=snippet,
                failure_summary="Element does not have a label",
            ),
        ),
        mode=mode,  # type: ignore[arg-type]
        page_title="Test Form",
    )


def _run_engine(doc: str, selector: str, snippet: str, *, rule_id: str = "label", mode: str = "recommended"):
    req = _req(rule_id, selector, snippet, mode=mode)
    enriched = build_multi_node_context(doc, req.nodes, stylesheets=())
    assert enriched is not None
    engine = RepairStrategyEngine()
    return engine.generate_repair(req, RepairContext(enriched=enriched))


def test_smoke_email_input_refuses_with_insufficient_evidence() -> None:
    doc = (
        '<!doctype html><html lang="en"><head><title>Smoke</title></head><body>'
        '<form action="#" method="get">'
        '<p><label for="team">Team</label><input id="team" name="team" type="text"></p>'
        '<p><input name="email" type="email"></p>'
        "</form></body></html>"
    )
    with pytest.raises(AIUnavailableError) as exc_info:
        _run_engine(doc, 'input[name="email"]', '<input name="email" type="email">')
    err = exc_info.value
    assert err.details["refusal_category"] == "insufficient_evidence"
    assert err.details["gemini_relevant"] is False
    assert err.details["evidence_summary"]["existing_associated_labels"] == []
    assert err.details["evidence_summary"]["document_complete"] is True
    assert "configure gemini" not in err.message.lower()


def test_existing_associated_visible_email_label_generates_repair() -> None:
    doc = (
        '<!doctype html><html lang="en"><head><title>Form</title></head><body>'
        '<form><label for="work-email">Work email</label>'
        '<input id="work-email" name="email" type="email"></form></body></html>'
    )
    draft = _run_engine(doc, "#work-email", '<input id="work-email" name="email" type="email">')
    assert "Work email" in draft.code_after


def test_unassociated_unambiguous_email_label_generates_repair() -> None:
    doc = (
        '<!doctype html><html lang="en"><head><title>Form</title></head><body>'
        '<form><p><label>Email address</label><input name="email" type="email"></p></form>'
        "</body></html>"
    )
    draft = _run_engine(doc, 'input[name="email"]', '<input name="email" type="email">')
    assert "Email address" in draft.code_after


def test_placeholder_only_email_input_refuses_cleanly() -> None:
    doc = (
        '<!doctype html><html lang="en"><head><title>Form</title></head><body>'
        '<form><input name="email" type="email" placeholder="you@example.com"></form>'
        "</body></html>"
    )
    with pytest.raises(AIUnavailableError) as exc_info:
        _run_engine(
            doc,
            'input[name="email"]',
            '<input name="email" type="email" placeholder="you@example.com">',
        )
    assert exc_info.value.details["refusal_category"] == "insufficient_evidence"
    assert exc_info.value.details["evidence_summary"]["placeholder"] == "you@example.com"
    assert any("placeholder" in m.lower() for m in exc_info.value.details["missing_evidence"])


def test_invalid_aria_labelledby_refuses_as_broken_association() -> None:
    doc = (
        '<!doctype html><html lang="en"><head><title>Form</title></head><body>'
        '<form><input name="email" type="email" aria-labelledby="missing-email-lbl"></form>'
        "</body></html>"
    )
    with pytest.raises(AIUnavailableError) as exc_info:
        _run_engine(
            doc,
            'input[name="email"]',
            '<input name="email" type="email" aria-labelledby="missing-email-lbl">',
        )
    assert exc_info.value.details["refusal_category"] == "broken_label_association"
    assert exc_info.value.details["gemini_relevant"] is False


def test_conflicting_labels_refuse_as_ambiguous_label() -> None:
    doc = (
        '<!doctype html><html lang="en"><head><title>Form</title></head><body>'
        '<form><label for="email">Work email</label>'
        '<label for="email">Personal email</label>'
        '<input id="email" name="email" type="email"></form></body></html>'
    )
    with pytest.raises(AIUnavailableError) as exc_info:
        _run_engine(doc, "#email", '<input id="email" name="email" type="email">')
    assert exc_info.value.details["refusal_category"] in {"ambiguous_label", "insufficient_evidence"}
    assert exc_info.value.details["gemini_relevant"] is False


def test_duplicate_ids_block_unsafe_label_association() -> None:
    doc = (
        '<!doctype html><html lang="en"><head><title>Form</title></head><body>'
        '<form><label for="dup">Primary</label>'
        '<input id="dup" name="first" type="text">'
        '<input id="dup" name="email" type="email"></form></body></html>'
    )
    with pytest.raises(AIUnavailableError) as exc_info:
        _run_engine(doc, 'input[name="email"]', '<input id="dup" name="email" type="email">')
    assert exc_info.value.details["gemini_relevant"] is False


def test_multiple_unlabelled_email_inputs_refuse_without_mixing_evidence() -> None:
    doc = (
        '<!doctype html><html lang="en"><head><title>Form</title></head><body>'
        '<form><input name="email" type="email"><input name="email_confirm" type="email"></form>'
        "</body></html>"
    )
    with pytest.raises(AIUnavailableError) as exc_info:
        _run_engine(doc, 'input[name="email"]', '<input name="email" type="email">')
    assert exc_info.value.details["refusal_category"] == "insufficient_evidence"


def test_missing_captured_document_reports_incomplete_capture() -> None:
    with pytest.raises(AIUnavailableError) as exc_info:
        _run_engine("", 'input[name="email"]', '<input name="email" type="email">')
    assert exc_info.value.details["refusal_category"] in {
        "incomplete_dom_capture",
        "insufficient_evidence",
    }
    assert exc_info.value.details["evidence_summary"]["document_complete"] is False


def test_real_chromium_sandbox_verifies_unassociated_email_label_repair() -> None:
    doc = (
        '<!doctype html><html lang="en"><head><title>Email Form</title></head><body>'
        '<main><form><p><label>Email address</label>'
        '<input name="email" type="email"></p></form></main></body></html>'
    )
    draft = _run_engine(doc, 'input[name="email"]', '<input name="email" type="email">')

    async def run() -> None:
        browser = BrowserManager(headless=True)
        assert await browser.start()
        try:
            before = await render_and_scan(
                browser,
                document=doc,
                ruleset="wcag2a,wcag2aa,wcag21a,wcag21aa",
                viewport={"width": 1280, "height": 800},
            )
            after_doc = await apply_patch_to_document(
                browser,
                document=doc,
                patch=SandboxPatch(
                    kind=draft.patch_kind,
                    code=draft.code_after,
                    selector='input[name="email"]',
                ),
            )
            after = await render_and_scan(
                browser,
                document=after_doc,
                ruleset="wcag2a,wcag2aa,wcag21a,wcag21aa",
                viewport={"width": 1280, "height": 800},
            )
        finally:
            await browser.stop()

        before_label = [v for v in before.violations if v.get("id") == "label"]
        after_label = [v for v in after.violations if v.get("id") == "label"]
        assert len(before_label) == 1
        assert len(after_label) == 0

        sem = verify_semantic_repair(
            before_html=doc,
            after_html=after_doc,
            rule_id="label",
            target_selector='input[name="email"]',
            patch_kind=draft.patch_kind,
            axe_before_nodes=1,
            axe_after_nodes=0,
            new_violations=0,
        )
        assert sem.outcome == "VERIFIED"

    asyncio.run(run())
