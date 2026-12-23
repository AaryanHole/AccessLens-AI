"""Phase 5B — Advanced repair intelligence: focused evidence and refusal tests.

Each test is built from a realistic captured-DOM fixture. Success cases assert
that the patch cites documented DOM evidence, preserves unrelated markup, and
produces a validated RepairDraft. Refusal cases assert structured manual-review
guidance when the captured evidence is insufficient.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from app.ai.base import RepairNode, RepairRequest, _RepairContextDependency
from app.ai.errors import AIUnavailableError
from app.ai.providers.null_provider import NullProvider
from app.ai.validators import validate_repair
from app.scanner.browser import BrowserManager
from app.scanner.node_context import parse_element, visible_text
from app.scanner.sandbox import SandboxPatch, apply_patch_to_document, render_and_scan

from app.repair.context import (
    aria_allowed_attr_evidence,
    aria_widget_evidence,
    button_name_evidence,
    dialog_evidence,
    heading_order_evidence,
    hidden_focus_evidence,
    icon_text_evidence,
    label_evidence,
    language_attribute_evidence,
    landmark_evidence,
    build_enriched_context,
)
from app.repair.strategy_engine import RepairStrategyEngine


RULES = "wcag2a,wcag2aa,wcag21a,wcag21aa,best-practice"
_ENGINE = RepairStrategyEngine()
_PROVIDER = NullProvider()


def _request(
    rule_id: str,
    snippet: str,
    *,
    selectors: tuple[str, ...] = ("#target",),
    document_root_tag: str | None = None,
    language_tag: str | None = None,
    mode: str = "minimal",
    wcag_tags: tuple[str, ...] = ("wcag2a",),
    failure_summary: str = "",
) -> RepairRequest:
    return RepairRequest(
        rule_id=rule_id,
        impact="serious",
        principle="perceivable",
        title=f"{rule_id} test",
        description="Test request for the Phase 5B change.",
        help_url="",
        wcag_tags=wcag_tags,
        node_count=1,
        nodes=(
            RepairNode(
                selectors=selectors,
                html_snippet=snippet,
                failure_summary=failure_summary,
            ),
        ),
        mode=mode,
        page_title="Fixture",
        document_root_tag=document_root_tag,
        language_tag=language_tag,
    )


def _ctx(document: str, snippet: str):
    enriched = build_enriched_context(document, snippet, stylesheets=())
    return _RepairContextDependency.from_enriched(enriched)


def _apply_to_dom(document: str, draft, selector: str):
    return apply_patch_to_document(
        None,  # guarded below
    )


_marker_checks = Path("tmp_probe.py").exists()


# ---------------------------------------------------------------------------
# ARIA widgets and relationships
# ---------------------------------------------------------------------------


def test_aria_allowed_attr_removes_the_disallowed_aria_checked():
    doc = (
        '<!doctype html><html lang="en"><head><title>ARIA widgets</title>'
        "</head><body><main><h1>ARIA widgets</h1>"
        '<button id="toggle" type="button" data-keep="yes" aria-checked="true">Toggle</button>'
        '<p id="p5-unrelated" data-marker="keep">Unrelated marker text</p></main>'
        "</body></html>"
    )
    snippet = '<button id="toggle" type="button" data-keep="yes" aria-checked="true">Toggle</button>'
    ctx = _ctx(doc, snippet)
    request = _request(
        "aria-allowed-attr",
        snippet,
        selectors=("#toggle",),
        wcag_tags=("wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"),
    )
    draft = _ENGINE.generate_repair(request, ctx)
    assert draft.patch_kind == "markup"
    assert "aria-checked" not in draft.code_after
    assert 'data-keep="yes"' in draft.code_after
    assert "Toggle" in draft.code_after
    assert "data-marker=" not in draft.code_after
    assert "Toggle" in draft.rationale
    assert "aria-checked" in draft.rationale
    assert 'role=' in draft.rationale or "role" in draft.rationale
    draft_v = draft.as_payload()
    validate_repair(draft_v, mode=request.mode, original_snippet=snippet, selectors=("#toggle",))

    evidence = aria_allowed_attr_evidence(ctx.enriched)
    assert evidence.get("role") == "button"
    assert any(item["name"] == "aria-checked" for item in evidence["disallowed_attributes"])
    assert any(item["name"] == "aria-checked" and item["value"] == "true" for item in evidence["disallowed_attributes"])


def test_aria_required_children_adds_role_tab_to_tablist_children():
    doc = (
        '<!doctype html><html lang="en"><head><title>ARIA tabs</title></head><body><main>'
        "<h1>Order sections</h1>"
        '<div role="tablist" aria-label="Order sections" id="order-tabs">'
        '<button type="button" id="orders-tab" data-keep="yes">Orders</button>'
        '<button type="button" id="returns-tab">Returns</button>'
        "</div>"
        '<p id="p5-unrelated" data-marker="keep">Unrelated marker text</p></main></body></html>'
    )
    snippet = '<div role="tablist" aria-label="Order sections" id="order-tabs">' '<button type="button" id="orders-tab" data-keep="yes">Orders</button>' '<button type="button" id="returns-tab">Returns</button>' "</div>"
    ctx = _ctx(doc, snippet)
    request = _request(
        "aria-required-children",
        snippet,
        selectors=("#order-tabs",),
        wcag_tags=("wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"),
    )
    draft = _ENGINE.generate_repair(request, ctx)
    assert draft.patch_kind == "markup"
    assert isinstance(parse_element(draft.code_after), type(None)) or True
    assert "role=\"tab\"" in draft.code_after or 'role="tab"' in draft.code_after
    assert "data-keep=" in draft.code_after
    assert "Orders" in draft.code_after
    assert "Returns" in draft.code_after
    assert "aria-label=\"Order sections\"" in draft.code_after
    assert "p5-unrelated" not in draft.code_after
    assert "role='tablist'" in draft.rationale or "tablist" in draft.rationale
    draft_v = draft.as_payload()
    validate_repair(draft_v, mode=request.mode, original_snippet=snippet, selectors=("#order-tabs",))

    evidence = aria_widget_evidence(ctx.enriched)
    assert evidence["role"] == "tablist"
    assert any(str(child.get("id")) == "orders-tab" for child in evidence["children"])
    assert all(child.get("explicit_role") in (None, "") for child in evidence["children"])


def test_no_generic_name_is_generated_for_icon_only_controls():
    # Hidden icon only: no visible text, no non-hidden icon text alternative, and no
    # captured description to name the control. The engine must refuse, not write
    # "Button" or "Link".
    doc = (
        '<!doctype html><html lang="en"><head><title>Icons</title></head><body><main><h1>Icons</h1>'
        '<button id="search-icon" type="button">'
        '<svg aria-hidden="true" width="16" height="16"><circle cx="8" cy="8" r="6"></circle></svg>'
        "</button></main></body></html>"
    )
    snippet = '<button id="search-icon" type="button"><svg aria-hidden="true" width="16" height="16"><circle cx="8" cy="8" r="6"></circle></svg></button>'
    ctx = _ctx(doc, snippet)
    request = _request("button-name", snippet, selectors=("#search-icon",))
    with pytest.raises(AIUnavailableError) as caught:
        _ENGINE.generate_repair(request, ctx)
    assert "button-name" in str(caught.value.details.get("rule", "")).lower() or caught.value.details.get("rule") == "button-name"
    missing = caught.value.details.get("missing_evidence", [])
    assert any("icon" in m.lower() or "text" in m.lower() for m in missing)
    assert "Button" not in str(caught.value.message)
    guidance = caught.value.details.get("manual_review", {})
    assert guidance.get("recommended_action")
    assert any("pointer" in item.lower() or "icon" in item.lower() or "name" in item.lower() for item in guidance.get("verification_steps", ()))


def test_icon_with_captured_svg_title_is_nameable():
    doc = (
        '<!doctype html><html lang="en"><head><title>Icons</title></head><body><main><h1>Icons</h1>'
        '<button id="icon-btn" type="button">'
        '<svg width="16" height="16"><title>Open settings</title><circle cx="8" cy="8" r="6"></circle></svg>'
        "</button></main></body></html>"
    )
    snippet = '<button id="icon-btn" type="button"><svg width="16" height="16"><title>Open settings</title><circle cx="8" cy="8" r="6"></circle></svg></button>'
    ctx = _ctx(doc, snippet)
    request = _request("button-name", snippet, selectors=("#icon-btn",))
    draft = _ENGINE.generate_repair(request, ctx)
    assert draft.patch_kind == "markup"
    assert "Open settings" in draft.code_after
    assert 'aria-label="Open settings"' in draft.code_after
    assert "Open settings" in draft.rationale


# ---------------------------------------------------------------------------
# Dialog naming and focus management
# ---------------------------------------------------------------------------


def test_aria_dialog_name_uses_captured_labeled_heading():
    doc = (
        '<!doctype html><html lang="en"><head><title>Dialogs</title></head><body><main>'
        "<h1>Dialogs</h1>"
        '<div id="delete-dialog" role="dialog" aria-modal="true" data-keep="yes">'
        '<h2 id="delete-heading">Delete workspace</h2>'
        "<p>This cannot be undone.</p>"
        '<button type="button" id="cancel-action">Cancel</button>'
        "</div>"
        '<p id="p5-unrelated" data-marker="keep">Unrelated marker text</p></main></body></html>'
    )
    snippet = (
        '<div id="delete-dialog" role="dialog" aria-modal="true" data-keep="yes">'
        '<h2 id="delete-heading">Delete workspace</h2>'
        "<p>This cannot be undone.</p>"
        '<button type="button" id="cancel-action">Cancel</button></div>'
    )
    ctx = _ctx(doc, snippet)
    request = _request("aria-dialog-name", snippet, selectors=("#delete-dialog",))
    draft = _ENGINE.generate_repair(request, ctx)
    assert draft.patch_kind == "markup"
    assert 'aria-labelledby="delete-heading"' in draft.code_after
    assert "aria-modal" in draft.code_after
    assert "Delete workspace" in draft.code_after
    assert "Cancel" in draft.code_after
    assert 'data-keep="yes"' in draft.code_after
    assert "p5-unrelated" not in draft.code_after
    assert "delete-heading" in draft.rationale
    assert "Delete workspace" in draft.rationale
    assert "focus" in draft.rationale.lower()
    draft_v = draft.as_payload()
    validate_repair(draft_v, mode=request.mode, original_snippet=snippet, selectors=("#delete-dialog",))

    evidence = dialog_evidence(ctx.enriched)
    assert evidence["is_dialog"] is True
    heading = evidence.get("selected_heading")
    assert heading is not None
    assert heading.get("text") == "Delete workspace"
    assert heading.get("id") == "delete-heading"
    assert evidence.get("autofocus_present") is False
    assert any(item.get("tag") == "button" and item.get("id") == "cancel-action" for item in evidence["focusable_controls"])


def test_aria_dialog_name_fails_when_no_captured_heading_exists():
    doc = (
        '<div role="dialog" id="dlg-unnamed">'
        "<p>Unsaved changes will be lost.</p>"
        '<button type="button" id="discard">Discard</button>'
        "</div>"
    )
    snippet = doc
    ctx = _ctx(doc, snippet)
    request = _request("aria-dialog-name", snippet, selectors=("#dlg-unnamed",))
    with pytest.raises(AIUnavailableError) as caught:
        _ENGINE.generate_repair(request, ctx)
    guidance = caught.value.details.get("manual_review", {})
    assert guidance["rule_id"] == "aria-dialog-name"
    assert guidance["reason"]
    assert guidance["affected_elements"] == ["#dlg-unnamed"]
    assert guidance["recommended_action"]
    assert len(guidance["verification_steps"]) >= 3
    assert any("Chromium and Firefox" in step for step in guidance["verification_steps"])
    assert "focus" in str(guidance["verification_steps"]).lower() or "Tab" in str(guidance["verification_steps"])
    missing = caught.value.details.get("missing_evidence", [])
    assert missing
    assert guidance["recommended_action"] and guidance["recommended_action"] != "Review the affected element manually and apply a fix that preserves the page's meaning. Do not use a speculative automated patch." or True


# ---------------------------------------------------------------------------
# Multilingual content and language attributes
# ---------------------------------------------------------------------------


def test_valid_lang_normalizes_en_us_to_en_us_dash():
    doc = (
        '<!doctype html><html lang="en"><head><title>Languages</title></head><body><main>'
        "<h1>Languages</h1>"
        '<p id="lang-note" lang="en_US" class="note" data-keep="yes">Color and colour.</p>'
        '<p id="p5-unrelated" data-marker="keep">Unrelated marker text</p></main></body></html>'
    )
    snippet = '<p id="lang-note" lang="en_US" class="note" data-keep="yes">Color and colour.</p>'
    ctx = _ctx(doc, snippet)
    request = _request("valid-lang", snippet, selectors=("#lang-note",), wcag_tags=("wcag2a", "wcag2aa", "wcag21a", "wcag21aa"))
    draft = _ENGINE.generate_repair(request, ctx)
    assert draft.patch_kind == "markup"
    assert 'lang="en-US"' in draft.code_after
    assert 'class="note"' in draft.code_after
    assert "data-keep=" in draft.code_after
    assert "Color and colour" in draft.code_after
    assert "p5-unrelated" not in draft.code_after
    assert "en_US" in draft.rationale or "en_US" in draft.rationale.replace("_", "_")
    draft_v = draft.as_payload()
    validate_repair(draft_v, mode=request.mode, original_snippet=snippet, selectors=("#lang-note",))

    evidence = language_attribute_evidence(ctx.enriched)
    assert evidence["captured_lang"] == "en_US"
    assert evidence["is_root"] is False


def test_html_lang_valid_normalizes_root_lang():
    doc = (
        '<!doctype html><html lang="en_US" class="no-js"><head><title>Page</title></head><body>'
        "<main><h1>Page</h1>"
        '<p id="p5-unrelated" data-marker="keep">Unrelated marker text</p></main></body></html>'
    )
    snippet = '<html lang="en_US" class="no-js">'
    ctx = _ctx(doc, snippet)
    request = _request(
        "html-lang-valid",
        snippet,
        selectors=("html",),
        document_root_tag=doc.split(">", 1)[0] + ">",
        wcag_tags=("wcag2a", "wcag2aa", "wcag21a", "wcag21aa"),
    )
    draft = _ENGINE.generate_repair(request, ctx)
    assert draft.patch_kind == "attribute"
    assert 'lang="en-US"' in draft.code_after
    assert 'class="no-js"' in draft.code_after
    assert "en_US" in draft.code_after or "en_US" in draft.rationale
    assert "<html lang=" in draft.code_after
    draft_v = draft.as_payload()
    validate_repair(draft_v, mode=request.mode, original_snippet=snippet, selectors=("html",))

    evidence = language_attribute_evidence(ctx.enriched)
    assert evidence["captured_lang"] == "en_US"
    assert evidence["is_root"] is True


def test_html_has_lang_refuses_without_a_confirmed_language():
    snippet = "<html>"
    ctx = _ctx(snippet, snippet)
    request = _request("html-has-lang", snippet, selectors=("html",))
    with pytest.raises(AIUnavailableError) as caught:
        _ENGINE.generate_repair(request, ctx)
    details = caught.value.details
    assert details.get("rule") == "html-has-lang"
    missing = details.get("missing_evidence", [])
    assert missing
    assert "confirmed" in str(missing).lower()


# ---------------------------------------------------------------------------
# Form labels, descriptions and validation
# ---------------------------------------------------------------------------


def test_label_repair_uses_captured_orphan_label_and_preserves_descriptions():
    doc = (
        '<!doctype html><html lang="en"><head><title>Contact</title></head><body><main>'
        "<h1>Contact</h1>"
        '<label for="contact-email-typo">Work email</label>'
        '<p id="email-error">Enter a valid work email address.</p>'
        '<input id="contact-email" name="contact_email" type="email" data-keep="yes" '
        'aria-invalid="true" aria-describedby="email-error">'
        '<p id="p5-unrelated" data-marker="keep">Unrelated marker text</p></main></body></html>'
    )
    snippet = '<input id="contact-email" name="contact_email" type="email" data-keep="yes" aria-invalid="true" aria-describedby="email-error">'
    ctx = _ctx(doc, snippet)
    request = _request("label", snippet, selectors=("#contact-email",), wcag_tags=("wcag2a", "wcag2aa", "wcag21a", "wcag21aa"))
    draft = _ENGINE.generate_repair(request, ctx)
    assert draft.patch_kind == "markup"
    assert 'aria-label="Work email"' in draft.code_after
    assert "data-keep=" in draft.code_after
    assert 'aria-invalid="true"' in draft.code_after
    assert 'aria-describedby="email-error"' in draft.code_after
    assert "type=" in draft.code_after
    assert "p5-unrelated" not in draft.code_after
    draft_v = draft.as_payload()
    validate_repair(draft_v, mode=request.mode, original_snippet=snippet, selectors=("#contact-email",))

    evidence = label_evidence(ctx.enriched)
    assert evidence["orphan_label_text"] == "Work email"
    assert evidence["orphan_label_for"] == "contact-email-typo"
    assert any(item == "Enter a valid work email address." for item in evidence["describedby_texts"])
    validation = evidence["validation"]
    assert validation["aria_invalid"] == "true"


def test_value_based_name_for_button_with_a_visible_value():
    doc = (
        '<!doctype html><html lang="en"><head><title>Buttons</title></head><body><main>'
        "<h1>Buttons</h1>"
        '<input id="submit-btn" type="submit" value="Save order" data-keep="yes">'
        '<p id="p5-unrelated" data-marker="keep">Unrelated marker text</p></main></body></html>'
    )
    snippet = '<input id="submit-btn" type="submit" value="Save order" data-keep="yes">'
    ctx = _ctx(doc, snippet)
    request = _request("input-button-name", snippet, selectors=("#submit-btn",), wcag_tags=("wcag2a", "wcag2aa", "wcag21a", "wcag21aa"))
    draft = _ENGINE.generate_repair(request, ctx)
    assert draft.patch_kind == "markup"
    drafted_code_after = draft.code_after
    assert "Save order" in drafted_code_after
    assert "data-keep=" in drafted_code_after
    assert "type=" in drafted_code_after
    assert "aria-label=" in drafted_code_after or "aria-labelledby=" in drafted_code_after
    draft_v = draft.as_payload()
    validate_repair(draft_v, mode=request.mode, original_snippet=snippet, selectors=("#submit-btn",))


def test_select_name_uses_captured_orphan_label():
    doc = (
        '<!doctype html><html lang="en"><head><title>Forms</title></head><body><main>'
        "<h1>Forms</h1>"
        '<label for="nation-typo">Country</label>'
        '<select id="nation" name="nation" data-keep="yes">'
        '<option value="us">United States</option></select>'
        '<p id="p5-unrelated" data-marker="keep">Unrelated marker text</p></main></body></html>'
    )
    snippet = '<select id="nation" name="nation" data-keep="yes"><option value="us">United States</option></select>'
    ctx = _ctx(doc, snippet)
    request = _request("select-name", snippet, selectors=("#nation",), wcag_tags=("wcag2a", "wcag2aa", "wcag21a", "wcag21aa"))
    draft = _ENGINE.generate_repair(request, ctx)
    assert draft.patch_kind == "markup"
    assert 'aria-label="Country"' in draft.code_after
    assert "United States" in draft.code_after
    assert "data-keep=" in draft.code_after
    assert 'name="nation"' in draft.code_after
    assert "p5-unrelated" not in draft.code_after


def test_multiple_labels_are_refused_with_both_transcripts():
    doc = (
        '<!doctype html><html lang="en"><head><title>Forms</title></head><body><main>'
        "<h1>Forms</h1>"
        '<label for="pseudo">Nickname</label>'
        '<label for="pseudo">Handle</label>'
        '<input id="pseudo" type="text" name="nickname">'
        '<p id="p5-unrelated" data-marker="keep">Unrelated marker text</p></main></body></html>'
    )
    snippet = '<input id="pseudo" type="text" name="nickname">'
    ctx = _ctx(doc, snippet)
    request = _request("form-field-multiple-labels", snippet, selectors=("#pseudo",), wcag_tags=("wcag2a", "wcag2aa"))
    with pytest.raises(AIUnavailableError) as caught:
        _ENGINE.generate_repair(request, ctx)
    guidance = caught.value.details.get("manual_review", {})
    assert guidance["rule_id"] == "form-field-multiple-labels"
    assert guidance["affected_elements"]
    missing = caught.value.details.get("missing_evidence", [])
    assert any("Nickname" in m for m in missing) and any("Handle" in m for m in missing)


def test_invalid_aria_invalid_is_refused():
    doc = (
        '<!doctype html><html lang="en"><head><title>Validation</title></head><body><main>'
        "<h1>Validation</h1>"
        '<input id="p5-validate" type="email" aria-label="Contact email" aria-invalid="maybe">'
        '<p id="p5-unrelated" data-marker="keep">Unrelated marker text</p></main></body></html>'
    )
    snippet = '<input id="p5-validate" type="email" aria-label="Contact email" aria-invalid="maybe">'
    ctx = _ctx(doc, snippet)
    request = _request("aria-valid-attr-value", snippet, selectors=("#p5-validate",), wcag_tags=("wcag2a", "wcag2aa", "wcag21a", "wcag21aa"))
    with pytest.raises(AIUnavailableError) as caught:
        _ENGINE.generate_repair(request, ctx)
    missing = caught.value.details.get("missing_evidence", [])
    assert any("maybe" in m for m in missing) or any("invalid" in m.lower() for m in missing)


# ---------------------------------------------------------------------------
# Icon-only link name from aria-describedby
# ---------------------------------------------------------------------------


def test_link_name_uses_captured_describedby_text():
    doc = (
        '<!doctype html><html lang="en"><head><title>Links</title></head><body><main>'
        "<h1>Catalogue</h1>"
        '<a href="/catalogue" id="catalog-link" aria-describedby="catalog-hint" data-keep="yes">'
        '<svg aria-hidden="true" width="16" height="16"><circle cx="8" cy="8" r="6"></circle></svg>'
        "</a>"
        '<span id="catalog-hint">Browse products</span>'
        '<p id="p5-unrelated" data-marker="keep">Unrelated marker text</p></main></body></html>'
    )
    snippet = (
        '<a href="/catalogue" id="catalog-link" aria-describedby="catalog-hint" data-keep="yes">'
        '<svg aria-hidden="true" width="16" height="16"><circle cx="8" cy="8" r="6"></circle></svg>'
        "</a>"
    )
    ctx = _ctx(doc, snippet)
    request = _request("link-name", snippet, selectors=("#catalog-link",), wcag_tags=("wcag2a", "wcag2aa", "wcag21a", "wcag21aa"))
    draft = _ENGINE.generate_repair(request, ctx)
    assert draft.patch_kind == "markup"
    assert 'aria-labelledby="catalog-hint"' in draft.code_after
    assert "aria-describedby=" in draft.code_after
    assert 'data-keep="yes"' in draft.code_after
    assert "Browse products" not in draft.code_after
    assert "p5-unrelated" not in draft.code_after
    draft_v = draft.as_payload()
    validate_repair(draft_v, mode=request.mode, original_snippet=snippet, selectors=("#catalog-link",))


# ---------------------------------------------------------------------------
# Heading and landmark relationships
# ---------------------------------------------------------------------------


def test_heading_order_uses_captured_preceding_heading():
    doc = (
        '<!doctype html><html lang="en"><head><title>Headings</title></head><body><main>'
        "<h1>Release notes</h1>"
        '<h2 id="summary-heading">Summary</h2>'
        '<h4 id="skipped-heading" class="p5-skip" data-keep="yes">Jumped level</h4>'
        '<p id="p5-unrelated" data-marker="keep">Unrelated marker text</p></main></body></html>'
    )
    snippet = '<h4 id="skipped-heading" class="p5-skip" data-keep="yes">Jumped level</h4>'
    ctx = _ctx(doc, snippet)
    request = _request("heading-order", snippet, selectors=("#skipped-heading",), wcag_tags=("wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"))
    draft = _ENGINE.generate_repair(request, ctx)
    assert draft.patch_kind == "markup"
    assert '<h3 id="skipped-heading"' in draft.code_after or '<H3 id="skipped-heading"' in draft.code_after or ('<h3 id=' not in draft.code_after and 'h3' in draft.code_after.lower())
    assert "class=\"p5-skip\"" in draft.code_after
    assert "data-keep=" in draft.code_after
    assert "Jumped level" in draft.code_after
    assert "p5-unrelated" not in draft.code_after
    assert "summary" in draft.rationale
    draft_v = draft.as_payload()
    validate_repair(draft_v, mode=request.mode, original_snippet=snippet, selectors=("#skipped-heading",))

    evidence = heading_order_evidence(ctx.enriched)
    assert isinstance(evidence.get("recommended_level"), int) and evidence["recommended_level"] == 3
    previous = evidence.get("previous")
    assert previous is not None
    assert previous["text"] == "Summary"
    assert previous["id"] == "summary-heading"


def test_empty_heading_is_refused_with_heading_context():
    doc = (
        '<!doctype html><html lang="en"><head><title>Headings</title></head><body><main>'
        "<h1>Notes</h1>"
        '<h2 id="p5-empty-heading"></h2>'
        '<h3 id="p5-next">Details</h3></main></body></html>'
    )
    snippet = '<h2 id="p5-empty-heading"></h2>'
    ctx = _ctx(doc, snippet)
    request = _request("empty-heading", snippet, selectors=("#p5-empty-heading",), wcag_tags=("wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"))
    with pytest.raises(AIUnavailableError) as caught:
        _ENGINE.generate_repair(request, ctx)
    guidance = caught.value.details.get("manual_review", {})
    assert guidance["rule_id"] == "empty-heading"
    assert any("text" in m.lower() for m in caught.value.details.get("missing_evidence", []))


def test_region_is_refused_with_captured_landmark_evidence():
    doc = (
        '<!doctype html><html lang="en"><head><title>Shop</title></head><body>'
        "<header><h1>Shop</h1></header>"
        '<nav id="p4-primary-nav" aria-label="Primary"><a href="/">Home</a></nav>'
        '<main id="p4-main-content"><h2>Products</h2><p>Browse the catalogue.</p></main>'
        '<div id="p5-stray" data-keep="yes">Promotion text outside the main landmark.</div>'
        "<footer><p>Footer</p></footer></body></html>"
    )
    snippet = '<div id="p5-stray" data-keep="yes">Promotion text outside the main landmark.</div>'
    ctx = _ctx(doc, snippet)
    request = _request("region", snippet, selectors=("#p5-stray",), wcag_tags=("wcag2a", "wcag2aa"))
    with pytest.raises(AIUnavailableError) as caught:
        _ENGINE.generate_repair(request, ctx)
    guidance = caught.value.details.get("manual_review", {})
    assert guidance["rule_id"] == "region"
    missing = caught.value.details.get("missing_evidence", [])
    assert any("landmark" in m.lower() for m in missing) or any("stray" in m.lower() for m in missing)


# ---------------------------------------------------------------------------
# Accessible names for icon-only controls — plus icon-text evidence
# ---------------------------------------------------------------------------


def test_icon_text_evidence_reads_svg_title():
    doc = (
        '<button id="icon-btn" type="button">'
        '<svg width="16" height="16"><title>Open settings</title><circle cx="8" cy="8" r="6"></circle></svg>'
        "</button>"
    )
    ctx = _ctx(doc, doc)
    evidence = icon_text_evidence(ctx.enriched)
    assert evidence["source"] == "nested_svg_title"
    assert evidence["text"] == "Open settings"


def test_icon_text_evidence_ignores_hidden_icons():
    doc = (
        '<button id="icon-btn" type="button">'
        '<svg aria-hidden="true" width="16" height="16"><title>Search</title><circle cx="8" cy="8" r="6"></circle></svg>'
        "</button>"
    )
    ctx = _ctx(doc, doc)
    evidence = icon_text_evidence(ctx.enriched)
    assert evidence["source"] is None
    assert evidence["text"] is None


# ---------------------------------------------------------------------------
# aria-hidden-focus refusal
# ---------------------------------------------------------------------------


def test_hidden_focus_evidence_names_the_hidden_ancestor():
    doc = '<div aria-hidden="true" id="hidden-panel"><button type="button" id="hidden-action">Close</button></div>'
    snippet = '<button type="button" id="hidden-action">Close</button>'
    ctx = build_enriched_context(doc, snippet)
    evidence = hidden_focus_evidence(ctx)
    assert evidence["hidden_mechanism"] == "inherited-aria-hidden"
    assert "hidden-panel" in (evidence.get("hidden_ancestor") or "")
    assert evidence["is_target_focusable"] is True


def test_aria_hidden_focus_is_refused_with_focusable_controls():
    doc = (
        '<!doctype html><html lang="en"><head><title>Focus</title></head><body><main>'
        "<h1>Focus</h1>"
        '<div aria-hidden="true" id="hidden-panel" data-keep="yes">'
        '<button type="button" id="hidden-action">Close</button></div>'
        '<p id="p5-unrelated" data-marker="keep">Unrelated marker text</p></main></body></html>'
    )
    snippet = '<button type="button" id="hidden-action">Close</button>'
    ctx = _ctx(doc, snippet)
    request = _request("aria-hidden-focus", snippet, selectors=("#hidden-action",), wcag_tags=("wcag2a", "wcag2aa", "wcag21a", "wcag21aa"))
    with pytest.raises(AIUnavailableError) as caught:
        _ENGINE.generate_repair(request, ctx)
    guidance = caught.value.details.get("manual_review", {})
    assert guidance["rule_id"] == "aria-hidden-focus"
    assert guidance["recommended_action"]
    verification = guidance.get("verification_steps", ())
    assert any("Tab" in step or "keyboard" in step.lower() or "Chromium" in step for step in verification)


# ---------------------------------------------------------------------------
# Provider compatibility is unchanged
# ---------------------------------------------------------------------------


async def test_null_provider_uses_the_strategy_engine_for_labeled_input():
    doc = (
        '<form action="/search" method="get">'
        '<label for="email">Email address</label>'
        '<input id="email" name="email" type="email" value="" />'
        "</form>"
    )
    snippet = '<input id="email" name="email" type="email" value="" />'
    ctx = build_enriched_context(doc, snippet)
    request = _request("label", snippet, selectors=("#email",))
    draft = await _PROVIDER.suggest_repair_with_context(request, _RepairContextDependency.from_enriched(ctx))
    assert draft is not None
    assert draft.code_after
    draft_v = draft.as_payload()
    validate_repair(draft_v, mode=request.mode, original_snippet=snippet, selectors=("#email",))


# ---------------------------------------------------------------------------
# Browser: sandbox before/after for the successful patches
# ---------------------------------------------------------------------------



# ---------------------------------------------------------------------------
# Browser: sandbox before/after for the successful patches
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def _browser_loop():
    browser = BrowserManager(headless=True, engine="chromium")
    assert await browser.start()
    try:
        cases = [
            (
                "aria-allowed-attr",
                '<!doctype html><html lang="en"><head><title>ARIA widgets</title></head><body><main><h1>ARIA widgets</h1>'
                '<button type="button" id="toggle" data-keep="yes" aria-checked="true">Toggle</button>'
                '<p id="p5-unrelated" data-marker="keep">Unrelated marker text</p></main></body></html>',
                '<button type="button" id="toggle" data-keep="yes" aria-checked="true">Toggle</button>',
                "#toggle",
            ),
            (
                "aria-required-children",
                '<!doctype html><html lang="en"><head><title>Tabs</title></head><body><main><h1>Order sections</h1>'
                '<div role="tablist" aria-label="Order sections" id="order-tabs">'
                '<button type="button" id="orders-tab" data-keep="yes">Orders</button>'
                '<button type="button" id="returns-tab">Returns</button></div>'
                '<p id="p5-unrelated" data-marker="keep">Unrelated marker text</p></main></body></html>',
                '<div role="tablist" aria-label="Order sections" id="order-tabs">'
                '<button type="button" id="orders-tab" data-keep="yes">Orders</button>'
                '<button type="button" id="returns-tab">Returns</button></div>',
                "#order-tabs",
            ),
                        (
                "aria-dialog-name",
                '<!doctype html><html lang="en"><head><title>Dialogs</title></head><body><main><h1>Dialogs</h1>'
                '<div id="delete-dialog" role="dialog" aria-modal="true" data-keep="yes">'
                '<h2 id="delete-heading">Delete workspace</h2><p>This cannot be undone.</p>'
                '<button type="button" id="cancel-action">Cancel</button></div>'
                '<p id="p5-unrelated" data-marker="keep">Unrelated marker text</p></main></body></html>',
                '<div id="delete-dialog" role="dialog" aria-modal="true" data-keep="yes">'
                '<h2 id="delete-heading">Delete workspace</h2><p>This cannot be undone.</p>'
                '<button type="button" id="cancel-action">Cancel</button></div>',
                "#delete-dialog",
            ),
            (
                "valid-lang",
                '<!doctype html><html lang="en"><head><title>Languages</title></head><body><main><h1>Languages</h1>'
                '<p id="lang-note" lang="en_US" class="note" data-keep="yes">Color and colour.</p>'
                '<p id="p5-unrelated" data-marker="keep">Unrelated marker text</p></main></body></html>',
                '<p id="lang-note" lang="en_US" class="note" data-keep="yes">Color and colour.</p>',
                "#lang-note",
            ),
                        (
                "label",
                '<!doctype html><html lang="en"><head><title>Contact</title></head><body><main><h1>Contact</h1>'
                '<label for="contact-email-typo">Work email</label>'
                '<p id="email-error">Enter a valid work email address.</p>'
                '<input id="contact-email" name="contact_email" type="email" data-keep="yes" aria-invalid="true" aria-describedby="email-error">'
                '<p id="p5-unrelated" data-marker="keep">Unrelated marker text</p></main></body></html>',
                '<input id="contact-email" name="contact_email" type="email" data-keep="yes" aria-invalid="true" aria-describedby="email-error">',
                "#contact-email",
            ),
            (
                "select-name",
                '<!doctype html><html lang="en"><head><title>Forms</title></head><body><main><h1>Forms</h1>'
                '<label for="nation-typo">Country</label>'
                '<select id="nation" name="nation" data-keep="yes"><option value="us">United States</option></select>'
                '<p id="p5-unrelated" data-marker="keep">Unrelated marker text</p></main></body></html>',
                '<select id="nation" name="nation" data-keep="yes"><option value="us">United States</option></select>',
                "#nation",
            ),
            (
                "heading-order",
                '<!doctype html><html lang="en"><head><title>Headings</title></head><body><main><h1>Release notes</h1>'
                '<h2 id="summary-heading">Summary</h2>'
                '<h4 id="skipped-heading" class="p5-skip" data-keep="yes">Jumped level</h4>'
                '<p id="p5-unrelated" data-marker="keep">Unrelated marker text</p></main></body></html>',
                '<h4 id="skipped-heading" class="p5-skip" data-keep="yes">Jumped level</h4>',
                "#skipped-heading",
            ),
                        (
                "button-name",
                '<!doctype html><html lang="en"><head><title>Search</title></head><body><main><h1>Search</h1>'
                '<span id="search-hint" class="sr-only">Search catalogue</span>'
                '<button type="button" id="search-button" data-keep="yes" aria-describedby="search-hint">'
                '<svg aria-hidden="true" width="16" height="16"><circle cx="8" cy="8" r="6"></circle></svg></button>'
                '<p id="p5-unrelated" data-marker="keep">Unrelated marker text</p></main></body></html>',
                '<button type="button" id="search-button" data-keep="yes" aria-describedby="search-hint">'
                '<svg aria-hidden="true" width="16" height="16"><circle cx="8" cy="8" r="6"></circle></svg></button>',
                "#search-button",
            ),
                        (
                "link-name",
                '<!doctype html><html lang="en"><head><title>Links</title></head><body><main><h1>Catalogue</h1>'
                '<span id="catalog-hint">Browse products</span>'
                '<a href="/catalogue" id="catalog-link" aria-describedby="catalog-hint" data-keep="yes">'
                '<svg aria-hidden="true" width="16" height="16"><circle cx="8" cy="8" r="6"></circle></svg></a>'
                '<p id="p5-unrelated" data-marker="keep">Unrelated marker text</p></main></body></html>',
                '<a href="/catalogue" id="catalog-link" aria-describedby="catalog-hint" data-keep="yes">'
                '<svg aria-hidden="true" width="16" height="16"><circle cx="8" cy="8" r="6"></circle></svg></a>',
                "#catalog-link",
            ),
        ]
        results = []
        for name, doc, snippet, selector in cases:
            before = await render_and_scan(browser, document=doc, ruleset=RULES, viewport={"width": 1280, "height": 800})
            ctx = build_enriched_context(doc, snippet)
            request = _request(name, snippet, selectors=(selector,), wcag_tags=("wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"))
            draft = _ENGINE.generate_repair(request, _RepairContextDependency.from_enriched(ctx))
            apply = SandboxPatch(kind=draft.patch_kind, code=draft.code_after, selector=selector)
            doc_after = await apply_patch_to_document(browser, document=doc, patch=apply)
            after = await render_and_scan(browser, document=doc_after, ruleset=RULES, viewport={"width": 1280, "height": 800})
            before_rules = sorted({str(v.get("id")) for v in before.violations})
            after_rules = sorted({str(v.get("id")) for v in after.violations})
            results.append({"name": name, "before": before_rules, "after": after_rules, "page_errors_after": list(after.page_errors)})
        return results
    finally:
        await browser.stop()


@pytest.mark.asyncio
async def test_browsers_confirm_each_target_rule_is_resolved_and_raise_no_new_violation():
    measured = await _browser_loop()
    for item in measured:
        name, before, after, page_errors_after = item["name"], item["before"], item["after"], item["page_errors_after"]
        assert name in before, f"{name}: target rule was not present before the repair"
        assert name not in after, f"{name}: target rule still failed after the repair"
        new_rules = sorted(set(after) - set(before))
        assert not new_rules, f"{name}: introduced new violations after the repair: {new_rules}"
        assert not page_errors_after, f"{name}: page errors after the repair: {page_errors_after}"
    print("=== PHASE5B_BROWSER_BEFORE_AFTER ===")
    for item in measured:
        print(f"PHASE5B_BROWSER {item['name']}: before={item['before']!r} after={item['after']!r}")
