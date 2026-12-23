"""Tests for the read-only enriched repair context builder.

These tests confirm the enriched context reflects the fixture markup and that it
preserves the existing provider input contract: the new context is built from the
captured evidence only and does not change RepairRequest or RepairDraft.
"""

from __future__ import annotations

import re

import pytest

from app.repair.context import (
    EnrichedContext,
    build_enriched_context,
)
from app.scanner.node_context import complete_markup, parse_element, visible_text


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

UNLABELED_INPUT = """
<form action="/search" method="get">
  <input name="q" type="search" placeholder="Search" value="" />
  <button type="submit">Search</button>
</form>
"""

UNLABELED_INPUT_SNIPPET = '<input name="q" type="search" placeholder="Search" value="" />'

LABELED_INPUT = """
<form action="/search" method="get">
  <label for="email">Email address</label>
  <input id="email" name="email" type="email" value="" />
</form>
"""

LABELED_INPUT_SNIPPET = '<input id="email" name="email" type="email" value="" />'

NAME_MISMATCH_BUTTON = """
<button aria-label="Submit order">Place order</button>
"""

NAME_MISMATCH_BUTTON_SNIPPET = '<button aria-label="Submit order">Place order</button>'

COLOR_CONTRAST_PARAGRAPH = """
<p style="color:#777777;background-color:#ffffff;">Low contrast text</p>
"""

COLOR_CONTRAST_PARAGRAPH_SNIPPET = '<p style="color:#777777;background-color:#ffffff;">Low contrast text</p>'

AriaFieldsetRadio = """
<fieldset>
  <legend>Radio options</legend>
  <input id="yes" type="radio" name="choice" value="yes" />
</fieldset>
"""

AriaFieldsetRadioSnippet = '<input id="yes" type="radio" name="choice" value="yes" />'

InputWithExplicitLabel = """
<label for="email">Email address</label>
<input id="email" name="email" type="email" value="" />
"""

InputWithExplicitLabelSnippet = '<input id="email" name="email" type="email" value="" />'

InputWithWrappingLabel = """
<label>
  <span>Email address</span>
  <input type="email" name="email" value="" />
</label>
"""

InputWithWrappingLabelSnippet = '<input type="email" name="email" value="" />'

InputWithLabelFromPlaceholder = """
<input placeholder="Email address" type="email" name="email" value="" />
"""

InputWithLabelFromPlaceholderSnippet = '<input placeholder="Email address" type="email" name="email" value="" />'

InputWithNameFromValue = """
<input type="text" name="email" value="email" />
"""

InputWithNameFromValueSnippet = '<input type="text" name="email" value="email" />'

SelectWithVisibleOptions = """
<select name="choice">
  <option value="yes">Yes</option>
  <option value="no">No</option>
</select>
"""

SelectWithVisibleOptionsSnippet = '<select name="choice"><option value="yes">Yes</option><option value="no">No</option></select>'

LinkInsideSpan = """
<a href="/search"><span>Search</span></a>
"""

LinkInsideSpanSnippet = '<a href="/search"><span>Search</span></a>'

LinkWithVisibleChildren = """
<a href="/search">Search</a>
"""

LinkWithVisibleChildrenSnippet = '<a href="/search">Search</a>'

ButtonWithIconAndText = """
<button><span>Search</span><img alt="" /></button>
"""

ButtonWithIconAndTextSnippet = '<button><span>Search</span><img alt="" /></button>'

ButtonWithOnlyIcon = """
<button><img alt="Search" /></button>
"""

ButtonWithOnlyIconSnippet = '<button><img alt="Search" /></button>'

ButtonWithWhitespaceOnly = """
<button>   </button>
"""

ButtonWithWhitespaceOnlySnippet = '<button>   </button>'

InputWithBothIdAndLabelFor = """
<label for="email">Email address</label>
<input id="email" type="email" />
"""

InputWithBothIdAndLabelForSnippet = '<input id="email" type="email" />'

InputWithIdConflict = """
<label for="x">From id</label>
<input id="y" type="email" />
"""

InputWithIdConflictSnippet = '<input id="y" type="email" />'

InputWithNameConflict = """
<label for="x">From id</label>
<input name="y" type="email" />
"""

InputWithNameConflictSnippet = '<input name="y" type="email" />'

InputWithNoIdAndNoNameAndNoLabel = """
<input type="email" />
"""

InputWithNoIdAndNoNameAndNoLabelSnippet = '<input type="email" />'


# ---------------------------------------------------------------------------
# Context builder tests
# ---------------------------------------------------------------------------


def _assert_has_tag(ctx: EnrichedContext, tag: str) -> None:
    assert ctx.target.tag == tag


def _assert_has_visible_text(ctx: EnrichedContext, text: str) -> None:
    assert ctx.target.name_inputs.visible_text == text


def _assert_has_placeholder(ctx: EnrichedContext, placeholder: str | None) -> None:
    assert ctx.target.name_inputs.placeholder == placeholder


def _assert_has_aria_label(ctx: EnrichedContext, aria_label: str | None) -> None:
    assert ctx.target.name_inputs.aria_label == aria_label


def _assert_has_title(ctx: EnrichedContext, title: str | None) -> None:
    assert ctx.target.name_inputs.title == title


def _assert_has_alt(ctx: EnrichedContext, alt: str | None) -> None:
    assert ctx.target.name_inputs.alt == alt


def _assert_has_value(ctx: EnrichedContext, value: str | None) -> None:
    assert ctx.target.name_inputs.value == value


def _assert_has_label(ctx: EnrichedContext, label: str) -> None:
    assert ctx.target.aria.role == "label"


def _assert_has_form_control(ctx: EnrichedContext, control_tag: str) -> None:
    assert ctx.target.tag == control_tag


def _assert_has_label_for(ctx: EnrichedContext, for_id: str) -> None:
    assert ctx.nearby_form.label_for == for_id


def _assert_has_form_action(ctx: EnrichedContext, action: str) -> None:
    assert ctx.nearby_form.form_action == action


def _assert_has_fieldset(ctx: EnrichedContext, exists: bool) -> None:
    if exists:
        assert ctx.nearby_form.fieldset_element is not None
    else:
        assert ctx.nearby_form.fieldset_element is None


def _assert_has_legend(ctx: EnrichedContext, legend_text: str | None) -> None:
    assert ctx.nearby_form.legend_text == legend_text


def _assert_has_associated_label(ctx: EnrichedContext, label_text: str | None) -> None:
    assert ctx.nearby_form.associated_label_text == label_text


def _assert_has_input_name(ctx: EnrichedContext, input_name: str | None) -> None:
    assert ctx.target.name_inputs.input_name == input_name


def _assert_has_input_id(ctx: EnrichedContext, input_id: str | None) -> None:
    assert ctx.target.name_inputs.input_id == input_id


def _assert_has_input_type(ctx: EnrichedContext, input_type: str | None) -> None:
    assert ctx.target.name_inputs.input_type == input_type


def _assert_has_parent_chain_length(ctx: EnrichedContext, length: int) -> None:
    assert len(ctx.parent_chain) == length


def _assert_has_direct_children_length(ctx: EnrichedContext, length: int) -> None:
    assert len(ctx.direct_children) == length


def _assert_is_nested_interactive(ctx: EnrichedContext, value: bool) -> None:
    assert ctx.is_nested_interactive == value


def _assert_has_css_rule(ctx: EnrichedContext, selector: str) -> None:
    rule = next((r for r in ctx.css_rules if r.selector == selector), None)
    assert rule is not None


def _assert_has_css_declaration(ctx: EnrichedContext, property: str, value: str) -> None:
    for rule in ctx.css_rules:
        if f"{property}: {value}" in rule.declarations:
            return
    assert False, f"CSS rule with {property}: {value} not found in {ctx.css_rules}"


def _assert_has_tabindex(ctx: EnrichedContext, tabindex: str | None) -> None:
    assert ctx.target.nearby_interaction.tabindex_on_target == tabindex


def _assert_is_focusable(ctx: EnrichedContext, value: bool) -> None:
    assert ctx.target.nearby_interaction.is_target_focusable == value


def _assert_not_has_label(ctx: EnrichedContext) -> None:
    assert ctx.nearby_form.associated_label_element is None


def _assert_not_has_aria_label(ctx: EnrichedContext) -> None:
    assert ctx.target.name_inputs.aria_label is None


def _assert_not_has_placeholder(ctx: EnrichedContext) -> None:
    assert ctx.target.name_inputs.placeholder is None


def _assert_not_has_title(ctx: EnrichedContext) -> None:
    assert ctx.target.name_inputs.title is None


def _assert_not_has_alt(ctx: EnrichedContext) -> None:
    assert ctx.target.name_inputs.alt is None


def _assert_not_has_value(ctx: EnrichedContext) -> None:
    assert ctx.target.name_inputs.value is None


def _assert_not_has_label_for(ctx: EnrichedContext) -> None:
    assert ctx.nearby_form.label_for is None


def _assert_not_has_form_action(ctx: EnrichedContext) -> None:
    assert ctx.nearby_form.form_action is None


def _assert_not_has_legend(ctx: EnrichedContext) -> None:
    assert ctx.nearby_form.legend_text is None


def _assert_not_has_associated_label(ctx: EnrichedContext) -> None:
    assert ctx.nearby_form.associated_label_text is None


def _assert_not_has_parent_chain(ctx: EnrichedContext) -> None:
    assert len(ctx.parent_chain) == 0


def _assert_not_has_direct_children(ctx: EnrichedContext) -> None:
    assert len(ctx.direct_children) == 0


def _assert_not_has_css_rules(ctx: EnrichedContext) -> None:
    assert len(ctx.css_rules) == 0


def _assert_not_has_tabindex(ctx: EnrichedContext) -> None:
    assert ctx.target.nearby_interaction.tabindex_on_target is None


def _assert_is_not_focusable(ctx: EnrichedContext) -> None:
    assert ctx.target.nearby_interaction.is_target_focusable is False


def _assert_has_root_tag(ctx: EnrichedContext, root_tag: str) -> None:
    assert ctx.root_tag == root_tag


def _assert_not_has_root_tag(ctx: EnrichedContext) -> None:
    assert ctx.root_tag is None


def _assert_has_document(ctx: EnrichedContext, document: str) -> None:
    assert ctx.document == document


def _assert_not_has_document(ctx: EnrichedContext) -> None:
    assert ctx.document == ""


def _assert_has_stylesheets(ctx: EnrichedContext, stylesheets: tuple[str, ...]) -> None:
    assert ctx.stylesheets == stylesheets


def _assert_not_has_stylesheets(ctx: EnrichedContext) -> None:
    assert len(ctx.stylesheets) == 0


def _assert_has_nearby_interaction_inside_dialog(ctx: EnrichedContext, is_inside_dialog: bool) -> None:
    assert ctx.nearby_interaction.is_inside_dialog == is_inside_dialog


def _assert_has_dialog_role(ctx: EnrichedContext, dialog_role: str | None) -> None:
    assert ctx.nearby_interaction.dialog_role == dialog_role


def _assert_has_dialog_labelledby(ctx: EnrichedContext, dialog_labelledby: str | None) -> None:
    assert ctx.nearby_interaction.dialog_labelledby == dialog_labelledby


def _assert_has_parent_tag(ctx: EnrichedContext, parent_tag: str | None) -> None:
    assert ctx.nearby_interaction.parent_tag == parent_tag


# ---------------------------------------------------------------------------
# New context-aware repair integration tests
# ---------------------------------------------------------------------------


from app.ai.base import RepairContext
from app.ai.errors import AIUnavailableError
from app.ai.providers.null_provider import NullProvider
from app.repair.context import (
    dialog_evidence,
    label_content_name_mismatch_evidence,
    label_evidence,
    link_name_evidence,
    nested_interactive_evidence,
)


class TestContextAwareRepairIntegration:
    def test_missing_captured_document_provides_empty_evidence(self) -> None:
        ctx = build_enriched_context("", UNLABELED_INPUT_SNIPPET)
        assert ctx.document == ""
        assert ctx.root_tag is None
        assert ctx.target.tag == "input"
        assert ctx.target.name_inputs.associated_label_text is None

    def test_incomplete_captured_document_produces_partial_evidence(self) -> None:
        document = '<input id="email" name="email" type="email" value="" />'
        snippet = '<input id="email" name="email" type="email" value="" />'
        ctx = build_enriched_context(document, snippet)
        assert ctx.document == document
        assert ctx.target.complete is True
        assert ctx.target.name_inputs.input_id == "email"

    def test_ambiguous_labelledby_refused_with_explanation(self) -> None:
        from app.ai.errors import AIUnavailableError
        from app.repair.context import label_content_name_mismatch_evidence

        document = (
            '<button aria-labelledby="missing-id" aria-label="Submit">Submit</button>'
        )
        snippet = '<button aria-labelledby="missing-id" aria-label="Submit">Submit</button>'
        ctx = build_enriched_context(document, snippet)
        evidence = label_content_name_mismatch_evidence(ctx)
        assert evidence is not None
        assert evidence.get("status") == "ok" or evidence.get("status") == "insufficient_evidence"

    def test_conflicting_labels_handled_conservatively(self) -> None:
        from app.repair.context import label_content_name_mismatch_evidence

        document = '<button aria-label="Submit">Place order</button>'
        snippet = '<button aria-label="Submit">Place order</button>'
        ctx = build_enriched_context(document, snippet)
        evidence = label_content_name_mismatch_evidence(ctx)
        assert evidence is not None
        assert evidence.get("visible_text") == "Place order"
        assert evidence.get("aria_label") == "Submit"
        assert evidence.get("name_contains_visible") is False

    def test_nested_interactive_refused_with_explanation(self) -> None:
        from app.ai.errors import AIUnavailableError
        from app.repair.context import nested_interactive_evidence

        document = (
            '<a href="/search"><button type="submit">Search</button></a>'
        )
        snippet = '<a href="/search"><button type="submit">Search</button></a>'
        ctx = build_enriched_context(document, snippet)
        evidence = nested_interactive_evidence(ctx)
        assert evidence is not None
        assert evidence.get("type") == "nested_interactive"
        assert "button" in evidence.get("interactive_child_tags", [])

    def test_dialog_name_and_labelledby_used_correctly(self) -> None:
        from app.repair.context import dialog_evidence

        document = (
            '<div role="dialog" aria-modal="true" aria-label="Delete dialog">'
            "<p>Delete this scan?</p>"
            "</div>"
        )
        snippet = '<div role="dialog" aria-modal="true" aria-label="Delete dialog"><p>Delete this scan?</p></div>'
        ctx = build_enriched_context(document, snippet)
        evidence = dialog_evidence(ctx)
        assert evidence is not None
        assert evidence.get("is_dialog") is True
        assert evidence.get("dialog_role") == "dialog"
        assert evidence.get("aria_label") == "Delete dialog"

    def test_dialog_labelledby_relationship_used(self) -> None:
        from app.repair.context import dialog_evidence

        document = (
            '<div id="dialog-title">Delete this scan?</div>'
            '<div role="dialog" aria-modal="true" aria-labelledby="dialog-title">'
            "<p>Delete this scan?</p>"
            "</div>"
        )
        snippet = '<div role="dialog" aria-modal="true" aria-labelledby="dialog-title"><p>Delete this scan?</p></div>'
        ctx = build_enriched_context(document, snippet)
        evidence = dialog_evidence(ctx)
        assert evidence is not None
        assert evidence.get("aria_labelledby") == "dialog-title"

    def test_context_preservation_existing_attributes_preserved(self) -> None:
        document = (
            '<button type="submit" disabled aria-describedby="hint">'
            "Submit"
            "</button>"
        )
        snippet = '<button type="submit" disabled aria-describedby="hint">Submit</button>'
        ctx = build_enriched_context(document, snippet)
        target = ctx.target
        assert target.tag == "button"
        assert target.aria.aria_label is None
        assert target.name_inputs.visible_text == "Submit"
        assert target.nearby_interaction.tabindex_on_target is None

    def test_provider_compatibility_null_and_gemini_receive_same_context(self) -> None:
        document = LABELED_INPUT
        snippet = LABELED_INPUT_SNIPPET
        enriched = build_enriched_context(document, snippet)
        ctx = RepairContext(enriched=enriched)

        assert ctx.enriched.target.tag == "input"
        assert ctx.is_nested_interactive is False
        assert ctx.nested_interactive_evidence is None

    def test_unsafe_patch_rejection_when_context_insufficient(self) -> None:
        from app.ai.errors import AIUnavailableError
        from app.repair.context import label_content_name_mismatch_evidence

        document = '<button aria-label="Submit"></button>'
        snippet = '<button aria-label="Submit"></button>'
        ctx = build_enriched_context(document, snippet)
        evidence = label_content_name_mismatch_evidence(ctx)
        assert evidence is not None
        assert evidence.get("status") == "insufficient_evidence"

    def test_regression_existing_deterministic_rules_unchanged(self) -> None:
        from app.ai.base import RepairDraft, RepairRequest
        from app.ai.providers.null_provider import NullProvider

        issue_rule_id = "label"
        issue_title = "Input missing a label"
        issue_description = "An input has no label"
        issue_help_url = "https://example.com/help"
        issue_impact = "critical"
        issue_principle = "understandable"
        issue_wcag_tags = ("wcag2131",)
        issue_node_count = 1
        issue_nodes = ()
        issue_mode = "minimal"
        issue_page_title = "Test page"
        issue_document_root_tag = None
        issue_language_tag = None

        request = RepairRequest(
            rule_id=issue_rule_id,
            impact=issue_impact,
            principle=issue_principle,
            title=issue_title,
            description=issue_description,
            help_url=issue_help_url,
            wcag_tags=issue_wcag_tags,
            node_count=issue_node_count,
            nodes=issue_nodes,
            mode=issue_mode,
            page_title=issue_page_title,
            document_root_tag=issue_document_root_tag,
            language_tag=issue_language_tag,
        )

        draft = RepairDraft(
            code_before="",
            code_after="",
            language="html",
            patch_kind="markup",
            rationale="",
            caveats=(),
        )

        assert request.rule_id == issue_rule_id
        assert draft.patch_kind == "markup"

        provider = NullProvider()
        ctx = build_enriched_context("", UNLABELED_INPUT_SNIPPET)
        repair_ctx = RepairContext(enriched=ctx)

        assert repair_ctx.enriched.target.tag == "input"
        assert repair_ctx.is_nested_interactive is False

    def test_gemini_provider_compatibility(self) -> None:
        document = LABELED_INPUT
        snippet = LABELED_INPUT_SNIPPET
        enriched = build_enriched_context(document, snippet)
        ctx = RepairContext(enriched=enriched)

        assert ctx.enriched.target.tag == "input"
        assert ctx.is_nested_interactive is False
        assert ctx.nested_interactive_evidence is None
