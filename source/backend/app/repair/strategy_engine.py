"""Evidence-driven repair strategy engine.

The engine compares repair strategies using only the captured DOM evidence in
``RepairContext``. Every patch copies or removes values that are present in the
capture. When the evidence is missing or ambiguous, the engine refuses and
returns structured manual-review guidance instead of inventing a fix.
"""

from __future__ import annotations

import html as html_module
import re
from dataclasses import dataclass
from typing import Any

from app.ai.base import RepairContext, RepairDraft, RepairRequest
from app.ai.errors import AIUnavailableError
from app.ai.language_tags import InvalidLanguageTag, normalize_language_tag
from app.ai.validators import validate_repair
from app.repair.context import (
    aria_allowed_attr_evidence,
    aria_validation_evidence,
    aria_widget_evidence,
    button_name_evidence,
    describedby_evidence,
    dialog_evidence,
    heading_order_evidence,
    hidden_focus_evidence,
    icon_text_evidence,
    label_content_name_mismatch_evidence,
    label_evidence,
    landmark_evidence,
    language_attribute_evidence,
    link_name_evidence,
    nested_interactive_evidence,
)
from app.repair.manual_review import guidance_from_request
from app.scanner.node_context import parse_element, visible_text


@dataclass(frozen=True, slots=True)
class StrategyEvaluation:
    """Evaluation of one repair strategy."""

    name: str
    applicable: bool
    rationale: str
    evidence_used: dict[str, Any]
    missing_evidence: list[str]
    safety_concerns: list[str]
    preferred: bool = False


@dataclass(frozen=True, slots=True)
class StrategySelection:
    """The selected strategy and its justification."""

    strategy_name: str
    rationale: str
    evidence_summary: dict[str, Any]
    missing_evidence: list[str]
    safety_notes: list[str]
    patches: list[RepairDraft]


_PLACEHOLDER_NAMES = frozenset(
    {
        "button",
        "link",
        "input",
        "select",
        "textarea",
        "field",
        "form field",
        "form",
        "icon",
        "image",
        "img",
        "dialog",
        "modal",
        "widget",
        "element",
        "control",
        "menu",
        "menu item",
        "option",
        "tab",
        "checkbox",
        "radio",
    }
)
_CONCISE_GENERIC_NAMES = frozenset(
    {
        "click",
        "here",
        "more",
        "details",
        "read more",
        "click here",
        "submit",
        "go",
        "page",
        "item",
    }
)
_REQUIRED_CHILDREN: dict[str, tuple[str, ...]] = {
    "tablist": ("tab",),
    "listbox": ("option", "group"),
    "menu": ("menuitem", "menuitemcheckbox", "menuitemradio", "group"),
    "menubar": ("menuitem", "menuitemcheckbox", "menuitemradio", "group"),
    "radiogroup": ("radio",),
    "tree": ("treeitem", "group"),
    "grid": ("row", "rowgroup"),
    "treegrid": ("row", "rowgroup"),
    "row": ("cell", "gridcell", "columnheader", "rowheader"),
}
_REQUIRED_PARENTS: dict[str, tuple[str, ...]] = {
    "tab": ("tablist",),
    "option": ("listbox",),
    "menuitem": ("menu", "menubar", "group"),
    "menuitemcheckbox": ("menu", "menubar", "group"),
    "menuitemradio": ("menu", "menubar", "group"),
    "treeitem": ("tree", "group"),
    "row": ("grid", "treegrid", "rowgroup", "table"),
    "gridcell": ("row",),
    "cell": ("row",),
}
_REQUIRED_ATTRS: dict[str, tuple[str, ...]] = {
    "checkbox": ("aria-checked",),
    "radio": ("aria-checked",),
    "switch": ("aria-checked",),
    "slider": ("aria-valuenow",),
    "spinbutton": ("aria-valuenow",),
}


def _collapse(value: Any) -> str:
    return " ".join(str(value or "").split()).casefold()


def _usable_name(value: Any, *, strict_generic: bool = False) -> bool:
    text = " ".join(str(value or "").split()).strip()
    if not text:
        return False
    lowered = text.casefold()
    if lowered in _PLACEHOLDER_NAMES:
        return False
    if strict_generic and lowered in _CONCISE_GENERIC_NAMES:
        return False
    return True


def _parse_viewport(content: str) -> tuple[list[str], list[str]] | None:
    """Parse comma/semicolon separated viewport directives without guessing."""
    if not content.strip():
        return None
    raw = re.split(r"[,;]", content)
    directives: list[tuple[str, str, str]] = []
    for part in raw:
        item = part.strip()
        if not item:
            continue
        match = re.fullmatch(r"([a-z][a-z0-9_-]*)\s*=\s*([^,;\s]+)", item, re.I)
        if not match:
            return None
        key, value = match.group(1).casefold(), match.group(2).strip()
        if key == "maximum-scale":
            if not re.fullmatch(r"(?:\d+(?:\.\d*)?|\.\d+)", value):
                return None
            number = float(value)
            if number <= 0:
                return None
        if key == "user-scalable" and value.casefold() not in {"yes", "no", "1", "0"}:
            return None
        directives.append((key, value, item))
    if not directives:
        return None
    for key in {key for key, _, _ in directives}:
        values = {value.casefold() for k, value, _ in directives if k == key}
        if len(values) > 1:
            return None
    restrictive = [
        item for key, value, item in directives
        if (key == "user-scalable" and value.casefold() in {"no", "0"})
        or (key == "maximum-scale" and float(value) < 2)
    ]
    return ([item for _, _, item in directives if item not in restrictive], restrictive)


def _viewport_selector_is_unique(selector: str, document: str) -> bool:
    selector = selector.strip()
    if re.fullmatch(r"meta\s*\[\s*name\s*=\s*(['\"]?)viewport\1\s*\]", selector, re.I):
        matches = re.findall(r"<meta\b(?=[^>]*\bname\s*=\s*(['\"]?)viewport\1)[^>]*>", document, re.I)
        return len(matches) == 1
    if re.fullmatch(r"#[A-Za-z_][\w:.-]*", selector):
        identifier = re.escape(selector[1:])
        matches = list(re.finditer(r"<[A-Za-z][^>]*\bid\s*=\s*(['\"]?)" + identifier + r"\1[^>]*>", document, re.I))
        return len(matches) == 1 and bool(re.match(r"<meta\b", matches[0].group(0), re.I))
    return False


class RepairStrategyEngine:
    """Evidence-based repair strategy selection.

    The engine works from captured DOM evidence only. It never humanises an id
    or name into a guessed accessible name.
    """

    STRATEGIES = {
        "meta-viewport": ["remove_viewport_zoom_restrictions", "refuse_viewport_evidence"],
        "button-name": [
            "visible_text_name",
            "aria_label_preservation",
            "icon_text_alternative",
            "describedby_text_name",
            "title_fallback",
            "refuse_ambiguous",
        ],
        "input-button-name": [
            "value_based_name",
            "aria_label_preservation",
            "icon_text_alternative",
            "describedby_text_name",
            "refuse_ambiguous",
        ],
        "link-name": [
            "visible_text_name",
            "aria_label_preservation",
            "icon_text_alternative",
            "describedby_text_name",
            "title_fallback",
            "refuse_ambiguous",
        ],
        "label": [
            "associated_label_from_context",
            "captured_orphan_label",
            "refuse_missing_label",
        ],
        "select-name": [
            "associated_label_from_context",
            "captured_orphan_label",
            "refuse_missing_label",
        ],
        "form-field-multiple-labels": ["refuse_multiple_labels"],
        "image-alt": ["empty_alt_decorative", "refuse_meaningful_alt"],
        "label-content-name-mismatch": [
            "visible_text_containment",
            "aria_label_update",
            "refuse_insufficient",
        ],
        "tabindex": ["remove_positive_tabindex"],
        "color-contrast": ["neutral_color_override"],
        "html-has-lang": ["add_confirmed_language", "refuse_missing_language"],
        "html-lang-valid": ["normalize_captured_lang", "refuse_invalid_lang"],
        "valid-lang": ["normalize_captured_lang", "refuse_invalid_lang"],
        "nested-interactive": ["refuse_without_human_review"],
        "aria-dialog-name": [
            "labelledby_heading",
            "captured_heading_name",
            "refuse_without_human_review",
        ],
        "aria-hidden-focus": ["refuse_hidden_focus"],
        "heading-order": ["previous_heading_level", "refuse_missing_heading_context"],
        "empty-heading": ["refuse_empty_heading"],
        "region": ["refuse_landmark_context"],
        "aria-allowed-attr": ["remove_disallowed_aria_attr", "refuse_aria_attributes"],
        "aria-required-children": ["tablist_child_roles", "refuse_required_children"],
        "aria-required-parent": ["refuse_required_parent"],
        "aria-required-attr": ["refuse_required_attr"],
        "aria-valid-attr-value": ["refuse_invalid_aria_value"],
        "aria-valid-attr": ["refuse_unknown_aria_attr"],
        "aria-roles": ["refuse_invalid_role"],
        "aria-allowed-role": ["refuse_invalid_role"],
    }

    PREFERRED_STRATEGIES = {
        "button-name": ["visible_text_name", "aria_label_preservation"],
        "input-button-name": ["value_based_name", "aria_label_preservation"],
        "link-name": ["visible_text_name"],
        "label": ["associated_label_from_context", "captured_orphan_label"],
        "select-name": ["associated_label_from_context", "captured_orphan_label"],
        "image-alt": ["empty_alt_decorative"],
        "label-content-name-mismatch": ["visible_text_containment"],
        "heading-order": ["previous_heading_level"],
        "html-lang-valid": ["normalize_captured_lang"],
        "valid-lang": ["normalize_captured_lang"],
        "aria-dialog-name": ["labelledby_heading", "captured_heading_name"],
        "aria-allowed-attr": ["remove_disallowed_aria_attr"],
        "aria-required-children": ["tablist_child_roles"],
    }

    HUMAN_REVIEW_STRATEGIES = {
        "refuse_viewport_evidence",
        "refuse_ambiguous",
        "refuse_insufficient",
        "refuse_without_human_review",
        "refuse_meaningful_alt",
        "refuse_missing_label",
        "refuse_multiple_labels",
        "refuse_missing_language",
        "refuse_invalid_lang",
        "refuse_invalid_aria_value",
        "refuse_unknown_aria_attr",
        "refuse_hidden_focus",
        "refuse_missing_heading_context",
        "refuse_empty_heading",
        "refuse_landmark_context",
        "refuse_aria_attributes",
        "refuse_required_children",
        "refuse_required_parent",
        "refuse_required_attr",
        "refuse_invalid_role",
    }
    #: Implementations whose sibling strategy can still be refused while this
    #: one stays applicable (kept for the existing image-alt evaluation test).
    ALWAYS_APPLICABLE_REFUSALS = {"refuse_meaningful_alt", "refuse_insufficient"}
    CONDITIONAL_REFUSALS = HUMAN_REVIEW_STRATEGIES - ALWAYS_APPLICABLE_REFUSALS

    def evaluate_strategies(self, request: RepairRequest, context: RepairContext) -> list[StrategyEvaluation]:
        """Evaluate all strategies for this rule in declared order."""
        evaluations: list[StrategyEvaluation] = []
        for strategy_name in self.STRATEGIES.get(request.rule_id, []):
            evaluations.append(self._evaluate_strategy(strategy_name, request, context, tuple(evaluations)))
        return evaluations

    def _conditional_refusal_allowed(self, prior: tuple[StrategyEvaluation, ...]) -> bool:
        return not any(e.applicable and e.name not in self.HUMAN_REVIEW_STRATEGIES for e in prior)

    def _evaluate_strategy(
        self,
        strategy_name: str,
        request: RepairRequest,
        context: RepairContext,
        prior: tuple[StrategyEvaluation, ...] = (),
    ) -> StrategyEvaluation:
        rule = request.rule_id
        enriched = context.enriched
        target = enriched.target
        evidence_used: dict[str, Any] = {}
        missing: list[str] = []
        safety: list[str] = []

        if strategy_name in self.CONDITIONAL_REFUSALS and not self._conditional_refusal_allowed(prior):
            return StrategyEvaluation(
                name=strategy_name,
                applicable=False,
                rationale="Not needed because a safe evidence-backed strategy is applicable.",
                evidence_used={},
                missing_evidence=[],
                safety_concerns=[],
                preferred=False,
            )

        # ------------------------------------------------------------------
        # Accessible names for controls (including icon-only controls)
        # ------------------------------------------------------------------
        if strategy_name == "visible_text_name":
            if target.tag in {"button", "a"}:
                visible = target.name_inputs.visible_text.strip()
                if visible:
                    evidence_used.update({"visible_text": visible, "accessible_name": visible})
                    return StrategyEvaluation(strategy_name, True, f"Use captured visible text '{visible}' as the accessible name.", evidence_used, [], [], True)
                missing.append("no visible text in captured markup")
                return StrategyEvaluation(strategy_name, False, "Cannot use visible text: the element has no visible content.", {}, missing, [], False)
            if target.tag in {"input", "select", "textarea"}:
                label_ev = label_evidence(enriched)
                if label_ev and label_ev.get("associated_label_text"):
                    text = str(label_ev["associated_label_text"])
                    evidence_used.update({"associated_label_text": text, "accessible_name": text})
                    return StrategyEvaluation(strategy_name, True, f"Use captured associated label '{text}' as the accessible name.", evidence_used, [], [], True)
                missing.append("no associated visible label in context")
                return StrategyEvaluation(strategy_name, False, "No associated visible label was found in captured evidence.", {}, missing, [], False)
            return StrategyEvaluation(strategy_name, False, f"Strategy not applicable to <{target.tag}>.", {}, [], [], False)

        if strategy_name in {"remove_viewport_zoom_restrictions", "refuse_viewport_evidence"}:
            if rule != "meta-viewport":
                return StrategyEvaluation(strategy_name, False, "Strategy only applies to meta-viewport.", {}, [], [], False)
            if strategy_name == "refuse_viewport_evidence" and not self._conditional_refusal_allowed(prior):
                return StrategyEvaluation(strategy_name, False, "Not needed because a safe repair is applicable.", {}, [], [], False)
            reason = None
            if target.tag != "meta" or (target.attribute("name") or "").strip().casefold() != "viewport":
                reason = "captured target is not a meta[name=viewport] element"
            elif len(request.nodes) != 1 or len(request.nodes[0].selectors) != 1:
                reason = "viewport target is not uniquely identified by one captured node and selector"
            elif len(re.findall(r"<meta\b(?=[^>]*\bname\s*=\s*(['\"]?)viewport\1)[^>]*>", context.enriched.document, re.I)) != 1:
                reason = "captured document contains an ambiguous number of viewport meta elements"
            elif not _viewport_selector_is_unique(request.nodes[0].selectors[0], context.enriched.document):
                reason = "captured target selector is too broad or cannot be proven unique"
            elif target.attribute("content") is None:
                reason = "viewport content attribute is missing from captured evidence"
            else:
                parsed = _parse_viewport(target.attribute("content") or "")
                if parsed is None:
                    reason = "viewport content declaration is malformed or ambiguous"
                else:
                    directives, restrictive = parsed
                    if not restrictive:
                        reason = "no recognized restrictive viewport directive is present in captured content"
                    elif strategy_name == "remove_viewport_zoom_restrictions":
                        evidence_used.update({"content": target.attribute("content"), "removed_directives": restrictive, "remaining_directives": directives})
                        return StrategyEvaluation(strategy_name, True, "Remove captured directives that restrict browser zoom while preserving other viewport settings.", evidence_used, [], [], True)
            if reason:
                missing.append(reason)
                if strategy_name == "refuse_viewport_evidence":
                    return StrategyEvaluation(strategy_name, True, f"Refusing automatic viewport repair: {reason}.", {"refusal_category": "insufficient_evidence"}, missing, ["Requires manual review; Gemini cannot resolve missing or ambiguous captured evidence."], False)
                return StrategyEvaluation(strategy_name, False, reason, {}, missing, [], False)

        if strategy_name == "aria_label_preservation":
            aria_label = (target.name_inputs.aria_label or "").strip()
            if not aria_label:
                missing.append("no existing aria-label")
                return StrategyEvaluation(strategy_name, False, "No existing aria-label to preserve.", {}, missing, [], False)
            if not _usable_name(aria_label):
                missing.append(f"existing aria-label '{aria_label}' is a generic placeholder; no specific captured name evidence")
                return StrategyEvaluation(strategy_name, False, "Existing aria-label is generic and cannot be used as a specific accessible name.", {}, missing, [], False)
            evidence_used.update({"existing_aria_label": aria_label, "accessible_name": aria_label})
            return StrategyEvaluation(strategy_name, True, f"Preserve existing captured aria-label '{aria_label}'.", evidence_used, [], [], True)

        if strategy_name == "title_fallback":
            title = (target.name_inputs.title or "").strip()
            if title and _usable_name(title, strict_generic=True):
                evidence_used.update({"title": title, "accessible_name": title})
                return StrategyEvaluation(strategy_name, True, f"Use captured title attribute '{title}' as the accessible name.", evidence_used, [], [], False)
            missing.append("no specific non-generic title attribute in captured markup")
            return StrategyEvaluation(strategy_name, False, "No usable title attribute is present.", {}, missing, [], False)

        if strategy_name == "value_based_name":
            if target.tag != "input":
                return StrategyEvaluation(strategy_name, False, "Strategy only applies to input buttons.", {}, [], [], False)
            value = (target.name_inputs.value or "").strip()
            alt = (target.name_inputs.alt or "").strip()
            if value and _usable_name(value, strict_generic=True):
                evidence_used.update({"value": value, "accessible_name": value})
                return StrategyEvaluation(strategy_name, True, f"Use captured input value '{value}' as the accessible name.", evidence_used, [], [], True)
            if alt and _usable_name(alt, strict_generic=True):
                evidence_used.update({"alt": alt, "accessible_name": alt})
                return StrategyEvaluation(strategy_name, True, f"Use captured input alt '{alt}' as the accessible name.", evidence_used, [], [], True)
            missing.append("input button has no captured value or alt text")
            return StrategyEvaluation(strategy_name, False, "Input button has no value or alt text to use as a name.", {}, missing, [], False)

        if strategy_name == "icon_text_alternative":
            icon = icon_text_evidence(enriched)
            text = str(icon.get("text") or "").strip()
            source = str(icon.get("source") or "")
            if text and _usable_name(text, strict_generic=True):
                evidence_used.update({"icon_text": text, "icon_source": source, "accessible_name": text})
                rationale = f"Use captured icon text '{text}' from the non-hidden icon ({source}) as the accessible name."
                return StrategyEvaluation(strategy_name, True, rationale, evidence_used, [], [], True)
            missing.append("no visible text or non-hidden icon text alternative (img alt / svg title / icon aria-label) in captured DOM")
            return StrategyEvaluation(strategy_name, False, "The icon-only control has no captured text alternative.", {}, missing, [], False)

        if strategy_name == "describedby_text_name":
            described = describedby_evidence(enriched)["describedby"]
            texts = [str(item) for item in described.get("texts", [])]
            ids = [str(item) for item in described.get("resolved_ids", [])]
            combined = " ".join(texts).strip()
            concise = bool(combined) and len(combined) <= 80 and len(combined.split()) <= 12
            if described.get("usable") and concise and _usable_name(combined, strict_generic=True):
                evidence_used.update(
                    {
                        "describedby_ids": ids,
                        "describedby_text": combined,
                        "labelledby_value": " ".join(ids),
                        "accessible_name": combined,
                    }
                )
                rationale = (
                    f"Use the captured description text '{combined}' referenced by aria-describedby "
                    f"({', '.join('#' + item for item in ids)}) as the control's accessible name via aria-labelledby."
                )
                return StrategyEvaluation(strategy_name, True, rationale, evidence_used, [], [], True)
            if described.get("ids"):
                reasons: list[str] = []
                if described.get("unresolved_ids"):
                    reasons.append("aria-describedby references missing id(s): " + ", ".join(described["unresolved_ids"]))
                if described.get("hidden_ids"):
                    reasons.append("aria-describedby target(s) are hidden: " + ", ".join(described["hidden_ids"]))
                if described.get("empty_ids"):
                    reasons.append("aria-describedby target(s) have no captured text: " + ", ".join(described["empty_ids"]))
                if not reasons:
                    reasons.append(f"captured aria-describedby text '{combined}' is too long or generic to use as a name")
                missing.extend(reasons)
            else:
                missing.append("no aria-describedby reference with captured text")
            return StrategyEvaluation(strategy_name, False, "No concise captured aria-describedby text can name this control.", {}, missing, [], False)

        # ------------------------------------------------------------------
        # Form labels, descriptions and validation evidence
        # ------------------------------------------------------------------
        if strategy_name in {"associated_label_from_context", "captured_orphan_label"}:
            if target.tag not in {"input", "select", "textarea"}:
                return StrategyEvaluation(strategy_name, False, "Strategy only applies to form controls.", {}, [], [], False)
            evidence = label_evidence(enriched) or {}
            duplicates = [str(item) for item in evidence.get("duplicate_label_texts", [])]
            described_texts = [str(item) for item in evidence.get("describedby_texts", [])]
            validation = dict(evidence.get("validation") or {})
            if strategy_name == "associated_label_from_context":
                associated = str(evidence.get("associated_label_text") or "").strip()
                input_id = (str(evidence.get("input_id") or "")).strip()
                if input_id and enriched.document:
                    import re as _re
                    id_matches = _re.findall(
                        r'\bid\s*=\s*(?:"' + _re.escape(input_id) + r'"|\'' + _re.escape(input_id) + r'\')',
                        enriched.document,
                        flags=_re.IGNORECASE,
                    )
                    if len(id_matches) > 1:
                        missing.append(
                            f"duplicate id='{input_id}' appears {len(id_matches)} times in captured DOM; label association is ambiguous"
                        )
                        return StrategyEvaluation(
                            strategy_name,
                            False,
                            "Duplicate element IDs make label association ambiguous.",
                            {"duplicate_id": input_id, "duplicate_id_count": len(id_matches)},
                            missing,
                            [],
                            False,
                        )
                if duplicates:
                    missing.append(f"multiple labels target control #{evidence.get('input_id')}: " + ", ".join(f"'{item}'" for item in duplicates))
                    return StrategyEvaluation(strategy_name, False, "Multiple labels target the same control; choosing one would be ambiguous.", {}, missing, [], False)
                if associated and _usable_name(associated):
                    evidence_used.update(
                        {
                            "associated_label_text": associated,
                            "associated_label_element": evidence.get("associated_label_element"),
                            "label_for": evidence.get("label_for"),
                            "describedby_texts": described_texts,
                            "validation": validation,
                            "accessible_name": associated,
                        }
                    )
                    rationale = (
                        f"Copy captured label text '{associated}' into aria-label for <{target.tag}> "
                        f"(label element captured: {evidence.get('associated_label_element')})."
                    )
                    if described_texts:
                        rationale += f" Captured description/error text stays untouched: {', '.join(repr(t) for t in described_texts)}."
                    return StrategyEvaluation(strategy_name, True, rationale, evidence_used, [], [], True)
                missing.append(f"no label element, aria-label or resolvable aria-labelledby captured for <{target.tag} id={evidence.get('input_id')!r}>")
                return StrategyEvaluation(strategy_name, False, "No associated captured label can name this control.", {}, missing, [], False)

            # captured_orphan_label
            if evidence.get("associated_label_text"):
                return StrategyEvaluation(strategy_name, False, "An associated label is already present; no orphan label is needed.", {}, [], [], False)
            orphan = str(evidence.get("orphan_label_text") or "").strip()
            if orphan and _usable_name(orphan):
                evidence_used.update(
                    {
                        "orphan_label_text": orphan,
                        "orphan_label_for": evidence.get("orphan_label_for"),
                        "orphan_label_element": evidence.get("orphan_label_element"),
                        "describedby_texts": described_texts,
                        "validation": validation,
                        "accessible_name": orphan,
                    }
                )
                target_desc = (
                    f"for='{evidence.get('orphan_label_for')}' does not match any captured element"
                    if evidence.get("orphan_label_for")
                    else "has no for attribute"
                )
                rationale = (
                    f"Use captured label text '{orphan}' from the adjacent label element, whose {target_desc}. "
                    "The patch copies that captured text into aria-label and leaves the label element and descriptions unchanged."
                )
                if described_texts:
                    rationale += f" Captured description/error text stays untouched: {', '.join(repr(t) for t in described_texts)}."
                return StrategyEvaluation(strategy_name, True, rationale, evidence_used, [], [], True)
            missing.append(f"no associated or adjacent orphan label text captured for <{target.tag} id={evidence.get('input_id')!r}>")
            if evidence.get("name_inputs", {}).get("placeholder"):
                missing.append(
                    f"captured placeholder '{evidence['name_inputs']['placeholder']}' is not a programmatic label and was not used as a name"
                )
            if described_texts:
                missing.append(
                    "captured description/error text (" + ", ".join(repr(t) for t in described_texts) + ") is a description, not a label"
                )
            return StrategyEvaluation(strategy_name, False, "No captured label text can name this control.", {}, missing, [], False)

        if strategy_name == "refuse_missing_label":
            evidence = label_evidence(enriched) or {}
            described_texts = [str(item) for item in evidence.get("describedby_texts", [])]
            duplicates = [str(item) for item in evidence.get("duplicate_label_texts", [])]
            labelledby_raw = (target.attribute("aria-labelledby") or "").strip()
            has_broken_labelledby = False
            if labelledby_raw:
                from app.repair.context import _element_by_id
                from app.scanner.node_context import visible_text as _visible_text
                resolved_any = False
                for ref_id in labelledby_raw.split():
                    ref_el = _element_by_id(enriched.document, ref_id) if enriched.document else None
                    if ref_el is not None and _visible_text(ref_el.outer_html).strip():
                        resolved_any = True
                        break
                has_broken_labelledby = not resolved_any
            has_broken_for = bool(evidence.get("orphan_label_for"))
            if duplicates:
                missing.append(f"captured labels for #{evidence.get('input_id')}: " + ", ".join(f"'{item}'" for item in duplicates) + "; cannot choose the intended label")
            elif has_broken_labelledby:
                missing.append(
                    f"aria-labelledby='{labelledby_raw}' on <{target.tag}> does not resolve to non-empty captured text"
                )
            elif has_broken_for:
                missing.append(
                    f"nearby <label for='{evidence.get('orphan_label_for')}'> references a missing element id"
                )
            else:
                missing.append(
                    f"no captured label element, aria-label or resolvable aria-labelledby names <{target.tag} id={evidence.get('input_id')!r}>"
                )
            if not target.outer_html or not enriched.document:
                missing.append("captured document snapshot is missing or incomplete")
            if evidence.get("name_inputs", {}).get("placeholder"):
                missing.append(
                    f"captured placeholder '{evidence['name_inputs']['placeholder']}' is not a programmatic label"
                )
            if described_texts:
                missing.append(
                    "captured aria-describedby text is a description, not a label: " + ", ".join(repr(t) for t in described_texts)
                )
            validation = dict(evidence.get("validation") or {})
            if validation.get("aria_invalid") or validation.get("aria_required"):
                missing.append(f"captured validation state is {validation}; it does not establish the field's name")
            evidence_used.update({
                "tag": target.tag,
                "input_id": evidence.get("input_id"),
                "input_name": evidence.get("input_name"),
                "captured_element": target.outer_html or target.start_tag,
                "existing_associated_labels": list(evidence.get("matching_label_texts") or []),
                "orphan_label_text": evidence.get("orphan_label_text"),
                "orphan_label_for": evidence.get("orphan_label_for"),
                "has_broken_labelledby": has_broken_labelledby,
                "has_broken_for": has_broken_for,
                "document_complete": bool(enriched.document and target.outer_html),
                "placeholder": evidence.get("name_inputs", {}).get("placeholder"),
                "describedby_texts": described_texts,
                "validation": validation,
            })
            rationale = "Refusing to invent a label from the control's name, id, placeholder or description; no captured label evidence is sufficient."
            return StrategyEvaluation(strategy_name, True, rationale, evidence_used, missing, ["Requires human review: no evidence-backed label"], False)

        if strategy_name == "refuse_multiple_labels":
            evidence = label_evidence(enriched) or {}
            duplicates = [str(item) for item in evidence.get("duplicate_label_texts", [])]
            if duplicates:
                missing.append(
                    f"multiple label elements target #{evidence.get('input_id')} with conflicting text: "
                    + ", ".join(f"'{item}'" for item in duplicates)
                    + "; the intended programmatic label is not captured"
                )
            else:
                missing.append(f"multiple-label evidence for #{evidence.get('input_id')} could not be separated unambiguously in the captured DOM")
            evidence_used.update({"tag": target.tag, "input_id": evidence.get("input_id"), "duplicate_label_texts": duplicates, "aria_label": target.aria.aria_label})
            rationale = "Refusing to choose between captured labels without human confirmation of the visible wording."
            return StrategyEvaluation(strategy_name, True, rationale, evidence_used, missing, ["Requires human review: conflicting labels"], False)

        # ------------------------------------------------------------------
        # ARIA widgets and relationships
        # ------------------------------------------------------------------
        if strategy_name == "remove_disallowed_aria_attr":
            evidence = aria_allowed_attr_evidence(enriched)
            disallowed = list(evidence.get("disallowed_attributes") or [])
            role = evidence.get("role")
            if evidence.get("supported_role") and disallowed and not evidence.get("ambiguous_semantics"):
                names = [str(item["name"]) for item in disallowed]
                evidence_used.update(
                    {
                        "tag": target.tag,
                        "role": role,
                        "disallowed_attributes": disallowed,
                        "aria_attributes": evidence.get("aria_attributes"),
                    }
                )
                desc = ", ".join(f"{item['name']}='{item['value']}'" for item in disallowed)
                visible = (target.name_inputs.visible_text or "").strip()
                text_note = f" The captured visible text is '{visible}'." if visible else ""
                rationale = (
                    f"Remove ARIA attribute(s) captured on <{target.tag}> with role '{role}' that the rule aria-allowed-attr rejects: {desc}."
                    f" The captured role, text and other attributes stay unchanged.{text_note}"
                )
                return StrategyEvaluation(strategy_name, True, rationale, evidence_used, [], [], True)
            if not evidence.get("supported_role"):
                missing.append(f"captured role '{role}' is not in the conservative ARIA attribute support set; cannot prove which attribute is disallowed")
            else:
                missing.append(f"no disallowed ARIA attribute found in captured attributes for <{target.tag}> role '{role}'")
            return StrategyEvaluation(strategy_name, False, "No evidenced disallowed ARIA attribute can be removed safely.", {}, missing, [], False)

        if strategy_name == "refuse_aria_attributes":
            evidence = aria_allowed_attr_evidence(enriched)
            role = evidence.get("role")
            attrs = evidence.get("aria_attributes") or {}
            if not evidence.get("supported_role"):
                missing.append(f"captured role '{role}' on <{target.tag}> is outside the conservative ARIA attribute table; expected attribute semantics are not captured")
            else:
                missing.append(f"captured ARIA attributes {attrs} for <{target.tag}> role '{role}' could not be mapped to a safe removal using the captured evidence alone")
            missing.append("the axe failure summary is not available in the captured node evidence")
            evidence_used.update({"tag": target.tag, "role": role, "aria_attributes": attrs, "supported_role": evidence.get("supported_role")})
            return StrategyEvaluation(strategy_name, True, "Refusing to remove or guess ARIA attributes without a captured disallowance.", evidence_used, missing, ["Requires human review: ARIA attribute semantics"], False)

        if strategy_name == "tablist_child_roles":
            evidence = aria_widget_evidence(enriched)
            role = evidence.get("role")
            children = list(evidence.get("children") or [])
            if role != "tablist":
                missing.append(f"captured role is '{role}', not 'tablist'; automated child-role mapping is limited to a captured tablist")
                return StrategyEvaluation(strategy_name, False, "Only a captured role=tablist with native button children has an evidence-backed child-role mapping.", {}, missing, [], False)
            if not children:
                missing.append("captured tablist has no direct element children")
                return StrategyEvaluation(strategy_name, False, "No captured children are available to receive role=tab.", {}, missing, [], False)
            explicit_conflicts = [child for child in children if child.get("explicit_role")]
            if explicit_conflicts:
                desc = ", ".join(f"<{child['tag']}>#{child.get('id')} role='{child['explicit_role']}'" for child in explicit_conflicts)
                missing.append(f"captured child already has an explicit role ({desc}); overriding explicit child roles is not safe")
                return StrategyEvaluation(strategy_name, False, "Explicit child roles block automated tablist repair.", {}, missing, [], False)
            non_buttons = [child for child in children if child.get("tag") != "button"]
            if non_buttons:
                desc = ", ".join(f"<{child['tag']}>#{child.get('id')}" for child in non_buttons)
                missing.append(f"captured child is not a native button ({desc}); adding role=tab would be speculative")
                return StrategyEvaluation(strategy_name, False, "Only native button children are mapped to role=tab.", {}, missing, [], False)
            unnamed = [child for child in children if not str(child.get("text") or "").strip()]
            if unnamed:
                desc = ", ".join(f"<{child['tag']}>#{child.get('id')}" for child in unnamed)
                missing.append(f"captured child button has no visible text ({desc}); a tab without a name would create a new violation")
                return StrategyEvaluation(strategy_name, False, "A child button lacks a captured name.", {}, missing, [], False)
            child_summary = [
                {"tag": child["tag"], "id": child.get("id"), "text": child.get("text")}
                for child in children
            ]
            evidence_used.update(
                {
                    "role": "tablist",
                    "target_id": evidence.get("target_id"),
                    "children": child_summary,
                    "added_role": "tab",
                }
            )
            desc = ", ".join(f"button#{child.get('id')} ('{child.get('text')}')" for child in children)
            rationale = (
                f"Captured <{target.tag} role='tablist'> contains direct native button child(ren): {desc}. "
                "Add role='tab' to each captured button and keep its text, attributes and the container unchanged."
            )
            return StrategyEvaluation(strategy_name, True, rationale, evidence_used, [], [], True)

        if strategy_name == "refuse_required_children":
            evidence = aria_widget_evidence(enriched)
            role = evidence.get("role")
            children = list(evidence.get("children") or [])
            expected = _REQUIRED_CHILDREN.get(str(role))
            summary = (
                ", ".join(
                    f"<{child['tag']}>#{child.get('id')} role='{child.get('role')}'"
                    + (f" explicit_role='{child.get('explicit_role')}'" if child.get("explicit_role") else "")
                    for child in children
                )
                or "none"
            )
            if expected:
                missing.append(
                    f"captured role='{role}' on #{evidence.get('target_id')} requires child role(s) {', '.join(expected)}; captured direct children: {summary}"
                )
                explicit_conflict = any(child.get("explicit_role") for child in children)
                if explicit_conflict:
                    missing.append("a captured child has an explicit conflicting role; overriding it would change author intent and is not speculative-safe")
            else:
                missing.append(f"captured role '{role}' has no conservative required-children mapping; captured direct children: {summary}")
            evidence_used.update({"role": role, "required_children": list(expected or ()), "children": [{"tag": c["tag"], "id": c.get("id"), "role": c.get("role"), "explicit_role": c.get("explicit_role")} for c in children]})
            rationale = "Refusing to rewrite ARIA widget children without an evidence-backed role mapping."
            return StrategyEvaluation(strategy_name, True, rationale, evidence_used, missing, ["Requires human review: ARIA widget child roles"], False)

        if strategy_name == "refuse_required_parent":
            evidence = aria_widget_evidence(enriched)
            role = str(evidence.get("role") or "")
            expected = _REQUIRED_PARENTS.get(role)
            parents = list(evidence.get("parents") or [])
            parent_desc = ", ".join(f"<{p['tag']}> role='{p.get('role')}'" for p in parents) or "none captured"
            if expected:
                missing.append(
                    f"captured role='{role}' on #{evidence.get('target_id')} requires an ancestor role in {', '.join(expected)}; captured ancestors: {parent_desc}"
                )
            else:
                missing.append(f"captured role '{role}' has no conservative required-parent mapping; captured ancestors: {parent_desc}")
            missing.append("moving or wrapping the widget changes layout and keyboard behavior, so it is left for manual review")
            evidence_used.update({"role": role, "required_parents": list(expected or ()), "parents": parents})
            return StrategyEvaluation(strategy_name, True, f"Refusing to move or wrap role='{role}' to satisfy aria-required-parent.", evidence_used, missing, ["Requires human review: ARIA widget parent relationship"], False)

        if strategy_name == "refuse_required_attr":
            evidence = aria_widget_evidence(enriched)
            role = str(evidence.get("role") or "")
            attrs = dict(evidence.get("aria_attributes") or {})
            expected = list(_REQUIRED_ATTRS.get(role, ()))
            absent = [name for name in expected if name not in attrs]
            if absent:
                missing.append(
                    f"captured role='{role}' on #{evidence.get('target_id')} is missing required ARIA attribute(s) {', '.join(absent)}; captured attributes: {attrs or 'none'}"
                )
            else:
                missing.append(f"captured role='{role}' has no missing attribute in the conservative required-attribute table; captured attributes: {attrs or 'none'}")
            missing.append("the element's real state or value is not captured in the DOM snapshot, so the missing attribute value cannot be inferred")
            evidence_used.update({"role": role, "required_attributes": expected, "aria_attributes": attrs})
            return StrategyEvaluation(strategy_name, True, "Refusing to add an ARIA state attribute without captured state evidence.", evidence_used, missing, ["Requires human review: missing ARIA state"], False)

        if strategy_name == "refuse_invalid_aria_value":
            evidence = aria_validation_evidence(enriched)
            invalid_values = dict(evidence.get("invalid_validation_values") or {})
            attrs = dict(evidence.get("aria_attributes") or {})
            if invalid_values:
                for name, value in sorted(invalid_values.items()):
                    allowed = "true, false, grammar, spelling" if name == "aria-invalid" else "the ARIA value grammar"
                    missing.append(
                        f"captured {name}='{value}' on #{evidence.get('target_id')} is not one of {allowed}; the real validation state is not in the captured DOM"
                    )
            else:
                missing.append(
                    f"captured ARIA attributes on #{evidence.get('target_id')} are {attrs or 'none'}; the intended valid value or referenced id is not established by the capture"
                )
            missing.append("fixing an ARIA value without knowing the live state could hide a real validation error or broken relationship")
            evidence_used.update({"aria_attributes": attrs, "validation": evidence.get("validation"), "invalid_validation_values": invalid_values, "target_id": evidence.get("target_id")})
            return StrategyEvaluation(strategy_name, True, "Refusing to guess an ARIA state value or relationship target.", evidence_used, missing, ["Requires human review: invalid ARIA value"], False)

        if strategy_name == "refuse_unknown_aria_attr":
            evidence = aria_validation_evidence(enriched)
            attrs = dict(evidence.get("aria_attributes") or {})
            missing.append(
                f"captured ARIA attributes on #{evidence.get('target_id')}: {attrs or 'none'}; unknown or misspelled ARIA attribute names are not auto-corrected"
            )
            missing.append("the intended ARIA attribute and value need confirmation from the component author")
            evidence_used.update({"aria_attributes": attrs, "target_id": evidence.get("target_id")})
            return StrategyEvaluation(strategy_name, True, "Refusing to rename or remove an unknown ARIA attribute automatically.", evidence_used, missing, ["Requires human review: unknown ARIA attribute"], False)

        if strategy_name == "refuse_invalid_role":
            evidence = aria_widget_evidence(enriched)
            role = evidence.get("role")
            explicit = evidence.get("explicit_role")
            missing.append(
                f"captured role attribute on #{evidence.get('target_id')} is {('role=' + repr(explicit)) if explicit else 'not present'}; the intended valid role for <{target.tag}> is not in the capture"
            )
            missing.append("choosing a replacement role changes semantics and needs human confirmation")
            evidence_used.update({"tag": target.tag, "role": role, "explicit_role": explicit})
            return StrategyEvaluation(strategy_name, True, "Refusing to guess a replacement ARIA role.", evidence_used, missing, ["Requires human review: invalid role"], False)

        if strategy_name == "refuse_without_human_review" and rule == "nested-interactive":
            evidence = nested_interactive_evidence(enriched)
            if evidence and evidence.get("interactive_child_tags"):
                tags = ", ".join(str(item) for item in evidence["interactive_child_tags"])
                missing.append(f"captured interactive child element(s) ({tags}) inside interactive <{target.tag}>; flattening changes the click target and focus behavior")
            elif evidence and evidence.get("interactive_parent_tags"):
                tags = ", ".join(str(item) for item in evidence["interactive_parent_tags"])
                missing.append(f"captured interactive <{target.tag}> nested inside interactive parent(s) ({tags}); restructuring changes layout and activation behavior")
            else:
                missing.append("no nested interactive relationship was found in the captured DOM; verify the finding before editing")
            evidence_used.update({"nested_interactive": evidence})
            return StrategyEvaluation(strategy_name, True, "Refusing to flatten nested interactive controls without human review.", evidence_used, missing, ["Requires human review: nested interactive controls"], False)

        # ------------------------------------------------------------------
        # Dialog naming and focus evidence
        # ------------------------------------------------------------------
        if strategy_name in {"labelledby_heading", "captured_heading_name"}:
            evidence = dialog_evidence(enriched)
            if not evidence:
                missing.append(f"captured target <{target.tag}> is not a role=dialog/alertdialog or native <dialog>")
                return StrategyEvaluation(strategy_name, False, "Dialog evidence is not present.", {}, missing, [], False)
            ambiguous = list(evidence.get("ambiguous_headings") or [])
            heading = evidence.get("selected_heading") if isinstance(evidence.get("selected_heading"), dict) else None
            focusable = list(evidence.get("focusable_controls") or [])
            focus_summary = [f"{item['tag']}#{item.get('id')}" if item.get("id") else str(item["tag"]) for item in focusable]
            if ambiguous:
                texts = ", ".join(repr(str(item["text"])) for item in ambiguous)
                missing.append(f"multiple top-level headings inside dialog #{target.attribute('id')}: {texts}; the intended dialog title is ambiguous")
                return StrategyEvaluation(strategy_name, False, "Dialog headings are ambiguous.", {}, missing, [], False)
            if not heading:
                missing.append(f"no h1-h6 or role=heading element with captured text inside dialog #{target.attribute('id')}; paragraph text is not treated as a dialog title")
                return StrategyEvaluation(strategy_name, False, "No captured dialog heading can name this dialog.", {}, missing, [], False)
            heading_text = str(heading.get("text") or "").strip()
            heading_id = heading.get("id")
            if not _usable_name(heading_text):
                missing.append(f"captured dialog heading text '{heading_text}' is generic and cannot be used as a specific name")
                return StrategyEvaluation(strategy_name, False, "Captured heading is not usable as a dialog name.", {}, missing, [], False)
            if strategy_name == "labelledby_heading":
                if not heading_id:
                    missing.append(f"captured dialog heading <{heading['tag']}> '{heading_text}' has no id, so aria-labelledby cannot reference it")
                    return StrategyEvaluation(strategy_name, False, "The captured dialog heading has no id.", {}, missing, [], False)
                evidence_used.update(
                    {
                        "heading_tag": heading["tag"],
                        "heading_id": heading_id,
                        "heading_text": heading_text,
                        "focusable_controls": focus_summary,
                        "autofocus_present": evidence.get("autofocus_present"),
                        "labelledby_value": heading_id,
                        "accessible_name": heading_text,
                    }
                )
                rationale = (
                    f"Use the captured dialog heading <{heading['tag']} id='{heading_id}'> '{heading_text}' as the dialog name "
                    f"by adding aria-labelledby='{heading_id}'. Captured focusable controls: {', '.join(focus_summary) or 'none'}; "
                    "this patch does not change focus behavior."
                )
                return StrategyEvaluation(strategy_name, True, rationale, evidence_used, [], [], True)
            if heading_id:
                return StrategyEvaluation(strategy_name, False, "Captured dialog heading has an id; use aria-labelledby instead of aria-label.", {}, [], [], False)
            evidence_used.update(
                {
                    "heading_tag": heading["tag"],
                    "heading_text": heading_text,
                    "focusable_controls": focus_summary,
                    "autofocus_present": evidence.get("autofocus_present"),
                    "accessible_name": heading_text,
                }
            )
            rationale = (
                f"Copy the captured dialog heading text '{heading_text}' from <{heading['tag']}> into aria-label because the heading has no id. "
                f"Captured focusable controls: {', '.join(focus_summary) or 'none'}; this patch does not change focus behavior."
            )
            return StrategyEvaluation(strategy_name, True, rationale, evidence_used, [], [], True)

        if strategy_name == "refuse_without_human_review" and rule == "aria-dialog-name":
            evidence = dialog_evidence(enriched)
            if not evidence:
                missing.append(f"captured target <{target.tag}> is not a role=dialog/alertdialog or native <dialog>")
                evidence_used.update({"dialog": None})
            else:
                headings = list(evidence.get("headings") or [])
                ambiguous = list(evidence.get("ambiguous_headings") or [])
                focusable = list(evidence.get("focusable_controls") or [])
                focus_summary = [f"{item['tag']}#{item.get('id')}" if item.get("id") else str(item["tag"]) for item in focusable]
                if ambiguous:
                    missing.append(
                        "multiple top-level dialog headings are ambiguous: "
                        + ", ".join(repr(str(item["text"])) for item in ambiguous)
                    )
                elif not headings:
                    missing.append(
                        f"no h1-h6 or role=heading with text inside dialog #{target.attribute('id')}; paragraph copy is not treated as a dialog title"
                    )
                else:
                    missing.append(
                        "captured dialog headings do not provide a usable id or specific text: "
                        + ", ".join(f"<{item['tag']}> '{item['text']}'" for item in headings)
                    )
                if focusable:
                    missing.append(
                        "focus management is not observable from the DOM snapshot; captured focusable controls inside dialog: "
                        + ", ".join(focus_summary)
                    )
                else:
                    missing.append("no focusable descendant was captured; focus entry, trap and return behavior cannot be verified from the snapshot")
                evidence_used.update(
                    {
                        "headings": [{"tag": h["tag"], "id": h.get("id"), "text": h["text"]} for h in headings],
                        "focusable_controls": focus_summary,
                        "autofocus_present": evidence.get("autofocus_present"),
                        "dialog_id": target.attribute("id"),
                    }
                )
            rationale = "Refusing to synthesize a dialog name without a captured heading or a specific aria-label."
            return StrategyEvaluation(strategy_name, True, rationale, evidence_used, missing, ["Requires human review: dialog name and focus management"], False)

        if strategy_name == "refuse_hidden_focus":
            evidence = hidden_focus_evidence(enriched)
            mechanism = evidence.get("hidden_mechanism")
            ancestor = evidence.get("hidden_ancestor")
            descendants = list(evidence.get("focusable_descendants") or [])
            focusables: list[str] = []
            if evidence.get("is_target_focusable"):
                focusables.append(f"<{evidence.get('target_tag')}>#{evidence.get('target_id')}")
            focusables.extend(
                f"<{item['tag']}>#{item.get('id')}" if item.get("id") else f"<{item['tag']}>"
                for item in descendants
            )
            if mechanism:
                where = f" via ancestor {ancestor}" if ancestor else ""
                missing.append(
                    f"captured target is hidden{where} ({mechanism}) while focusable controls remain: {', '.join(focusables) or 'none found'}; "
                    "decide whether to expose the region or remove controls from the tab order"
                )
            else:
                missing.append(
                    "no hidden mechanism (aria-hidden or hidden attribute) was captured on the target or its bounded ancestors; "
                    "the rendered hidden state needs human verification"
                )
            missing.append("changing hidden state or tab order changes UX and requires interactive keyboard verification")
            evidence_used.update({"hidden_mechanism": mechanism, "hidden_ancestor": ancestor, "focusable_controls": focusables, "is_target_focusable": evidence.get("is_target_focusable")})
            return StrategyEvaluation(strategy_name, True, "Refusing to change hidden state or focusability without observing the live interaction.", evidence_used, missing, ["Requires human review: hidden focusable controls"], False)

        # ------------------------------------------------------------------
        # Multilingual content and language attributes
        # ------------------------------------------------------------------
        if strategy_name == "normalize_captured_lang":
            evidence = language_attribute_evidence(enriched)
            raw = evidence.get("captured_lang")
            if raw is None:
                missing.append(f"no lang attribute was captured on <{target.tag}> or the document root")
                return StrategyEvaluation(strategy_name, False, "No captured lang attribute to normalize.", {}, missing, [], False)
            raw_text = str(raw).strip()
            candidates = [raw_text]
            if "_" in raw_text:
                candidates.append(raw_text.replace("_", "-"))
            normalized: str | None = None
            for candidate in candidates:
                try:
                    normalized = normalize_language_tag(candidate)
                    break
                except InvalidLanguageTag:
                    continue
            if normalized is None:
                missing.append(f"captured lang='{raw_text}' cannot be normalized to a valid BCP 47 tag; the intended language is not in the captured DOM")
                return StrategyEvaluation(strategy_name, False, "Captured lang attribute is not a recoverable BCP 47 tag.", {}, missing, [], False)
            if normalized == raw_text:
                missing.append(f"captured lang='{raw_text}' is already a valid canonical BCP 47 tag; no evidence-backed change is needed")
                return StrategyEvaluation(strategy_name, False, "Captured lang attribute already matches its canonical form.", {}, missing, [], False)
            normalization = "underscore replaced with hyphen" if "_" in raw_text and normalized != raw_text and "_" in raw_text else "canonical BCP 47 casing"
            if "_" in raw_text:
                normalization = "underscore replaced with hyphen and canonical BCP 47 casing"
            evidence_used.update(
                {
                    "captured_lang": raw_text,
                    "normalized_lang": normalized,
                    "normalization": normalization,
                    "is_root": bool(evidence.get("is_root")),
                    "root_tag": evidence.get("root_tag"),
                    "target_tag": target.tag,
                }
            )
            rationale = (
                f"Normalize the captured lang='{raw_text}' on <{target.tag}> to '{normalized}' using the BCP 47 canonical form "
                f"({normalization}). All other attributes, text and page structure stay unchanged."
            )
            return StrategyEvaluation(strategy_name, True, rationale, evidence_used, [], [], True)

        if strategy_name == "refuse_invalid_lang":
            evidence = language_attribute_evidence(enriched)
            raw = evidence.get("captured_lang")
            if raw is None:
                missing.append(f"no lang attribute was captured on <{target.tag}> or the document root; the intended language is not in the DOM")
            else:
                raw_text = str(raw).strip()
                error_text = ""
                for candidate in [raw_text, raw_text.replace("_", "-") if "_" in raw_text else raw_text]:
                    try:
                        normalize_language_tag(candidate)
                        error_text = ""
                        break
                    except InvalidLanguageTag as exc:
                        error_text = str(exc)
                if error_text:
                    missing.append(
                        f"captured lang='{raw_text}' is not a valid BCP 47 tag ({error_text}); the intended language is not otherwise captured in the DOM"
                    )
                else:
                    missing.append(
                        f"captured lang='{raw_text}' is already a recoverable BCP 47 tag; the finding may be stale or needs a full re-scan"
                    )
            missing.append("guessing a language tag makes screen readers use the wrong voice and pronunciation rules")
            evidence_used.update({"captured_lang": raw, "is_root": evidence.get("is_root"), "root_tag": evidence.get("root_tag"), "target_tag": target.tag})
            return StrategyEvaluation(strategy_name, True, "Refusing to guess a language tag that is not evidenced in the captured DOM.", evidence_used, missing, ["Requires human review: language tag"], False)

        if strategy_name == "refuse_missing_language":
            missing.append("no confirmed BCP 47 language tag is present in the repair request; the captured DOM cannot establish the page's primary language")
            missing.append("the confirmed tag must come from a person who knows the page, because a wrong tag changes pronunciation for the whole page")
            evidence_used.update({"confirmed_language": request.language_tag, "root_tag": request.document_root_tag})
            return StrategyEvaluation(strategy_name, True, "Refusing to guess the page language.", evidence_used, missing, ["Requires human review: confirmed page language missing"], False)

        # ------------------------------------------------------------------
        # Landmark and heading relationships
        # ------------------------------------------------------------------
        if strategy_name == "previous_heading_level":
            evidence = heading_order_evidence(enriched)
            target_info = dict(evidence.get("target") or {})
            target_level = target_info.get("level")
            if target_level is None:
                missing.append(f"captured target <{target.tag}> is not a native h1-h6 heading; heading level changes are limited to native heading tags")
                return StrategyEvaluation(strategy_name, False, "Target is not a native heading tag.", {}, missing, [], False)
            if not evidence.get("document_available"):
                missing.append("the captured document is not available, so the preceding heading in document order cannot be determined")
                return StrategyEvaluation(strategy_name, False, "No captured document for heading-order evidence.", {}, missing, [], False)
            previous = evidence.get("previous")
            if not isinstance(previous, dict):
                missing.append(f"no preceding heading was captured before <{target.tag} id={target_info.get('id')!r}>; the correct heading level cannot be inferred")
                return StrategyEvaluation(strategy_name, False, "No preceding heading in captured document.", {}, missing, [], False)
            recommended = evidence.get("recommended_level")
            if recommended is None:
                missing.append(
                    f"captured preceding heading is <{previous['tag']} id={previous.get('id')!r}> '{previous.get('text')}'; "
                    f"target <{target.tag}> does not skip a level from that captured preceding heading"
                )
                return StrategyEvaluation(strategy_name, False, "Captured preceding heading does not prove a skipped level.", {}, missing, [], False)
            evidence_used.update(
                {
                    "previous_heading_tag": previous["tag"],
                    "previous_heading_level": previous["level"],
                    "previous_heading_text": previous.get("text"),
                    "previous_heading_id": previous.get("id"),
                    "target_heading_tag": target.tag,
                    "target_heading_level": target_level,
                    "target_heading_id": target_info.get("id"),
                    "recommended_level": recommended,
                }
            )
            rationale = (
                f"The preceding heading in the captured document is <{previous['tag']} id={previous.get('id')!r}> '{previous.get('text')}'. "
                f"Change <{target.tag} id={target_info.get('id')!r}> to h{recommended} so the level steps from {previous['level']} to {recommended}. "
                "The captured text, attributes and position stay unchanged."
            )
            return StrategyEvaluation(strategy_name, True, rationale, evidence_used, [], [], True)

        if strategy_name == "refuse_missing_heading_context":
            evidence = heading_order_evidence(enriched)
            target_info = dict(evidence.get("target") or {})
            previous = evidence.get("previous")
            if target_info.get("level") is None:
                missing.append(f"captured target <{target.tag}> is not a native h1-h6 heading; the intended heading level is not captured")
            elif not evidence.get("document_available"):
                missing.append("no captured document was available to locate the preceding heading")
            elif not isinstance(previous, dict):
                missing.append(f"no preceding heading was captured before <{target.tag} id={target_info.get('id')!r}>; the correct level cannot be inferred")
            else:
                missing.append(
                    f"captured preceding heading <{previous['tag']} id={previous.get('id')!r}> '{previous.get('text')}' does not by itself justify a safe heading-tag change"
                )
            if evidence.get("previous_before_target"):
                following = evidence["previous_before_target"]
                missing.append(f"next captured heading is <{following['tag']} id={following.get('id')!r}> '{following.get('text')}'; re-check the outline after any manual change")
            evidence_used.update({"target": target_info, "previous": previous, "document_available": evidence.get("document_available")})
            return StrategyEvaluation(strategy_name, True, "Refusing to choose a heading level without captured heading-order context.", evidence_used, missing, ["Requires human review: heading context"], False)

        if strategy_name == "refuse_empty_heading":
            evidence = heading_order_evidence(enriched)
            target_info = dict(evidence.get("target") or {})
            missing.append(
                f"captured heading <{target.tag} id={target_info.get('id')!r}> has no text in the DOM; the section title is not present in the capture, so a name cannot be copied"
            )
            missing.append("decide manually whether the heading needs real text from the page content or should be removed as decorative")
            evidence_used.update({"target": target_info, "previous": evidence.get("previous"), "previous_before_target": evidence.get("previous_before_target")})
            return StrategyEvaluation(strategy_name, True, "Refusing to invent heading text for an empty heading.", evidence_used, missing, ["Requires human review: empty heading text"], False)

        if strategy_name == "refuse_landmark_context":
            evidence = landmark_evidence(enriched)
            target_info = dict(evidence.get("target") or {})
            landmarks = list(evidence.get("landmarks") or [])
            landmark_desc = ", ".join(
                f"<{item['tag']}>" + (f"#{item.get('id')}" if item.get("id") else "") + (f" role='{item.get('role')}'" if item.get("role") else "")
                for item in landmarks
            ) or "none captured"
            missing.append(
                f"captured <{target_info.get('tag')}> id={target_info.get('id')!r} with text {target_info.get('text')!r} is reported outside a landmark; "
                "the intended landmark role or move target is not established by the captured DOM"
            )
            missing.append(f"existing captured landmarks: {landmark_desc}; moving content or adding/changing a landmark role changes page semantics and layout")
            evidence_used.update({"target": target_info, "landmarks": landmarks})
            return StrategyEvaluation(strategy_name, True, "Refusing to wrap or move content into a landmark without human confirmation.", evidence_used, missing, ["Requires human review: landmark placement"], False)

        # ------------------------------------------------------------------
        # Existing deterministic rules and generic refusals
        # ------------------------------------------------------------------
        if strategy_name == "empty_alt_decorative":
            if target.tag == "img":
                evidence_used.update({"tag": "img", "decision": "empty alt decorative assumption"})
                return StrategyEvaluation(strategy_name, True, "Add empty alt to mark the captured image as decorative.", evidence_used, [], ["Assume the image is decorative; verify this is correct"], True)
            return StrategyEvaluation(strategy_name, False, "Strategy only applies to img elements.", {}, [], [], False)

        if strategy_name == "refuse_meaningful_alt":
            if target.tag == "img":
                missing.append("the captured markup does not prove the image is decorative; meaningful alt text is not in the DOM")
                evidence_used.update({"tag": "img", "alt_present": target.name_inputs.alt is not None})
                return StrategyEvaluation(strategy_name, True, "Cannot invent alt text for a meaningful image; human review is needed.", evidence_used, missing, ["Refusing to generate alt text without human input"], False)
            return StrategyEvaluation(strategy_name, False, "Strategy only applies to img elements.", {}, [], [], False)

        if strategy_name in {"visible_text_containment", "aria_label_update"}:
            if rule != "label-content-name-mismatch":
                return StrategyEvaluation(strategy_name, False, f"Strategy only applies to label-content-name-mismatch.", {}, [], [], False)
            evidence = label_content_name_mismatch_evidence(enriched)
            if evidence and evidence.get("status") == "ok":
                visible = str(evidence.get("visible_text") or "")
                if visible:
                    existing_name = evidence.get("aria_label") or evidence.get("title") or ""
                    if strategy_name == "visible_text_containment":
                        evidence_used.update({"visible_text": visible, "existing_name": existing_name, "accessible_name": visible})
                        return StrategyEvaluation(strategy_name, True, f"Update aria-label to contain captured visible text '{visible}'.", evidence_used, [], [], True)
                    evidence_used.update({"visible_text": visible, "accessible_name": visible})
                    return StrategyEvaluation(strategy_name, True, f"Set aria-label to captured visible text '{visible}'.", evidence_used, [], [], True)
                missing.append("no visible text in captured markup")
                return StrategyEvaluation(strategy_name, False, "No visible text is available for containment.", {}, missing, [], False)
            if evidence and evidence.get("status") == "insufficient_evidence":
                missing.append(str(evidence.get("reason") or "insufficient evidence"))
                evidence_used.update({"status": evidence.get("status")})
                if strategy_name == "visible_text_containment":
                    return StrategyEvaluation(strategy_name, True, "Refuse: insufficient evidence to repair label-content-name-mismatch.", evidence_used, missing, ["Insufficient evidence; refusing to patch"], False)
                return StrategyEvaluation(strategy_name, False, "Cannot update aria-label with insufficient evidence.", {}, missing, [], False)
            missing.append("no label-content-name-mismatch evidence in captured context")
            return StrategyEvaluation(strategy_name, False, "No evidence is available for this repair.", {}, missing, [], False)

        if strategy_name == "refuse_insufficient":
            evidence = label_content_name_mismatch_evidence(enriched) if rule == "label-content-name-mismatch" else None
            if evidence and evidence.get("status") == "insufficient_evidence":
                missing.append(str(evidence.get("reason") or "insufficient evidence"))
            else:
                missing.append("no safe automated repair strategy was supported by the captured evidence")
            evidence_used.update({"status": evidence.get("status") if evidence else None})
            return StrategyEvaluation(strategy_name, True, "Refusing: insufficient evidence for a safe repair.", evidence_used, missing, ["Refusing to patch due to insufficient evidence"], False)

        if strategy_name == "remove_positive_tabindex":
            if rule != "tabindex":
                return StrategyEvaluation(strategy_name, False, "Strategy only applies to tabindex.", {}, [], [], False)
            tabindex = target.nearby_interaction.tabindex_on_target
            if tabindex:
                try:
                    value = int(tabindex)
                    if value > 0:
                        evidence_used["tabindex_value"] = value
                        return StrategyEvaluation(strategy_name, True, f"Remove captured positive tabindex={value}.", evidence_used, [], [], True)
                    return StrategyEvaluation(strategy_name, False, f"Captured tabindex={value} is not positive.", {}, [], [], False)
                except ValueError:
                    missing.append(f"captured tabindex='{tabindex}' is not an integer")
                    return StrategyEvaluation(strategy_name, False, "Captured tabindex value is invalid.", {}, missing, [], False)
            missing.append("no tabindex attribute is present on the captured target")
            return StrategyEvaluation(strategy_name, False, "Element has no tabindex to remove.", {}, missing, [], False)

        if strategy_name == "neutral_color_override":
            if rule == "color-contrast":
                return StrategyEvaluation(strategy_name, True, "Override text colour using the captured contrast failure summary.", {}, [], [], True)
            return StrategyEvaluation(strategy_name, False, "Strategy only applies to color-contrast.", {}, [], [], False)

        if strategy_name == "add_confirmed_language":
            if rule != "html-has-lang":
                return StrategyEvaluation(strategy_name, False, "Strategy only applies to html-has-lang.", {}, [], [], False)
            if request.language_tag:
                evidence_used["confirmed_language"] = request.language_tag
                return StrategyEvaluation(strategy_name, True, f"Add confirmed language '{request.language_tag}' to <html>.", evidence_used, [], [], True)
            missing.append("no confirmed language tag in the repair request")
            return StrategyEvaluation(strategy_name, False, "No language tag was confirmed by a person.", {}, missing, [], False)

        if strategy_name == "refuse_ambiguous":
            missing.append(f"no captured visible text, specific aria-label, icon text alternative, title or concise description can name <{target.tag} id={target.attribute('id')!r}>")
            missing.append("generic names derived from tag, role, id, name, placeholder or href are not generated")
            evidence_used.update({"tag": target.tag, "id": target.attribute("id"), "href": target.attribute("href"), "placeholder": target.name_inputs.placeholder})
            return StrategyEvaluation(strategy_name, True, "Refusing: no evidence-backed accessible name is available.", evidence_used, missing, ["Requires human review: no evidence-backed name"], False)

        if strategy_name in self.HUMAN_REVIEW_STRATEGIES:
            missing.append(f"strategy {strategy_name} requires human review for rule {rule}")
            return StrategyEvaluation(strategy_name, True, f"Refusing: {strategy_name.replace('_', ' ')} requires human review.", {}, missing, [], False)

        return StrategyEvaluation(strategy_name, False, f"Unknown strategy: {strategy_name}.", {}, [], [], False)

    def select_strategy(self, request: RepairRequest, context: RepairContext) -> StrategySelection:
        """Select the best strategy or refuse with structured manual-review guidance."""
        evaluations = self.evaluate_strategies(request, context)
        applicable = [e for e in evaluations if e.applicable]

        if not applicable:
            missing = set()
            for evaluation in evaluations:
                missing.update(evaluation.missing_evidence)
            if not missing:
                missing.add("no applicable evidence-backed repair strategy was found in the captured DOM")
            ordered_missing = sorted(missing)
            viewport_refusal = request.rule_id == "meta-viewport"
            refusal_reason = (
                "No applicable repair strategy for meta-viewport. Captured evidence is insufficient or ambiguous."
                if viewport_refusal else
                f"No applicable repair strategy for {request.rule_id}. Missing evidence: {', '.join(ordered_missing)}. Configure Gemini for a generated patch, or fix it by hand."
            )
            guidance = guidance_from_request(
                request,
                reason="No applicable repair strategy was found from the captured evidence.",
                refusal_reason=refusal_reason,
                missing_evidence=ordered_missing,
            )
            raise AIUnavailableError(
                refusal_reason,
                details={
                    "rule": request.rule_id,
                    "refusal_category": "insufficient_evidence" if viewport_refusal else "provider_unavailable",
                    "gemini_relevant": not viewport_refusal,
                    "missing_evidence": ordered_missing,
                    "affected_elements": guidance.to_dict().get("affected_elements", []),
                    "recommended_action": guidance.to_dict().get("recommended_action", ""),
                    "verification_requirements": guidance.to_dict().get("verification_steps", []),
                    "manual_review": guidance.to_dict(),
                },
            )

        human_review = [e for e in applicable if e.name in self.HUMAN_REVIEW_STRATEGIES]
        if human_review and len(human_review) == len(applicable):
            selected = human_review[0]
            missing = set(selected.missing_evidence)
            for evaluation in applicable:
                missing.update(evaluation.missing_evidence)
            if not missing:
                missing.add("no safe automated repair strategy; human judgement needed")
            ordered_missing = sorted(missing)
            unsafe_strategies = {
                "refuse_aria_attributes",
                "refuse_required_children",
                "refuse_required_parent",
                "refuse_landmark_context",
            }
            ev = selected.evidence_used or {}
            if selected.name == "refuse_multiple_labels" or ev.get("duplicate_label_texts"):
                refusal_category = "ambiguous_label"
            elif ev.get("has_broken_labelledby") or ev.get("has_broken_for"):
                refusal_category = "broken_label_association"
            elif ev.get("document_complete") is False:
                refusal_category = "incomplete_dom_capture"
            elif selected.name in unsafe_strategies:
                refusal_category = "unsafe_automatic_repair"
            else:
                refusal_category = "insufficient_evidence"
            guidance = guidance_from_request(
                request,
                reason=selected.rationale,
                refusal_reason=f"Repair requires human review: {selected.rationale} Fix in source HTML or resolve via Manual Review.",
                missing_evidence=ordered_missing,
            )
            raise AIUnavailableError(
                f"Repair requires human review: {selected.rationale} Fix in source HTML or resolve via Manual Review.",
                details={
                    "rule": request.rule_id,
                    "strategy": selected.name,
                    "refusal_category": refusal_category,
                    "gemini_relevant": False,
                    "missing_evidence": ordered_missing,
                    "affected_elements": guidance.to_dict().get("affected_elements", []),
                    "recommended_action": guidance.to_dict().get("recommended_action", ""),
                    "verification_requirements": guidance.to_dict().get("verification_steps", []),
                    "safety_concerns": selected.safety_concerns,
                    "evidence_summary": ev,
                    "manual_review": guidance.to_dict(),
                },
            )

        preferred = [e for e in applicable if e.preferred]
        selected = preferred[0] if preferred else applicable[0]
        all_missing = set(selected.missing_evidence)
        all_safety = list(selected.safety_concerns)
        for evaluation in applicable:
            all_missing.update(evaluation.missing_evidence)
            for concern in evaluation.safety_concerns:
                if concern not in all_safety:
                    all_safety.append(concern)
        return StrategySelection(
            strategy_name=selected.name,
            rationale=selected.rationale,
            evidence_summary=dict(selected.evidence_used),
            missing_evidence=sorted(all_missing),
            safety_notes=all_safety,
            patches=[],
        )

    @staticmethod
    def _wcag_refs(request: RepairRequest) -> tuple[str, ...]:
        refs: list[str] = []
        for tag in request.wcag_tags:
            if tag.startswith("wcag") and len(tag) == 7 and tag[4:].isdigit():
                refs.append(f"{tag[4]}.{tag[5]}.{tag[6]}")
        return tuple(dict.fromkeys(refs))

    def _make_draft(
        self,
        request: RepairRequest,
        *,
        code_before: str,
        code_after: str,
        rationale: str,
        caveats: list[str],
        original_snippet: str | None = None,
        selectors: tuple[str, ...] | None = None,
    ) -> RepairDraft:
        resolved_selectors = selectors or tuple(
            selector for node in request.nodes for selector in node.selectors
        )
        return validate_repair(
            {
                "code_before": code_before,
                "code_after": code_after,
                "language": "html",
                "rationale": rationale,
                "caveats": caveats,
            },
            mode=request.mode,
            original_snippet=original_snippet if original_snippet is not None else code_before,
            selectors=resolved_selectors,
            wcag_refs=self._wcag_refs(request),
        )

    def _missing_selection_error(self, request: RepairRequest, reason: str) -> AIUnavailableError:
        guidance = guidance_from_request(request, reason=reason, refusal_reason=reason)
        return AIUnavailableError(
            f"Repair requires human review: {reason} Fix in source HTML or resolve via Manual Review.",
            details={
                "rule": request.rule_id,
                "refusal_category": "insufficient_evidence",
                "gemini_relevant": False,
                "manual_review": guidance.to_dict(),
            },
        )

    def generate_repair(self, request: RepairRequest, context: RepairContext) -> RepairDraft:
        """Generate a repair using the selected evidence-backed strategy."""
        selection = self.select_strategy(request, context)
        draft = self._generate_patch(request, context, selection)
        try:
            selectors = tuple(selector for node in request.nodes for selector in node.selectors)
            original_snippet = request.document_root_tag or (
                request.nodes[0].html_snippet if request.nodes else ""
            )
            validate_repair(
                draft.as_payload(),
                mode=request.mode,
                original_snippet=original_snippet,
                selectors=selectors,
                wcag_refs=self._wcag_refs(request),
            )
        except Exception as exc:
            raise AIUnavailableError(
                f"Generated patch failed validation: {exc}",
                details={"rule": request.rule_id, "strategy": selection.strategy_name},
            ) from exc
        return draft

    def _generate_patch(
        self,
        request: RepairRequest,
        context: RepairContext,
        selection: StrategySelection,
    ) -> RepairDraft:
        from app.ai.providers.null_provider import (
            _contrast_repair,
            _lang_repair,
            _remove_attribute,
            _replace_first_tag,
            _set_attribute,
            _tabindex_repair,
        )

        rule = request.rule_id
        if rule == "label-content-name-mismatch":
            return self._generate_label_content_name_mismatch(request, context, selection)
        if rule == "meta-viewport":
            node = request.nodes[0]
            original = context.enriched.target.outer_html
            content = context.enriched.target.attribute("content")
            parsed = _parse_viewport(content or "")
            if parsed is None or not parsed[1]:
                raise self._missing_selection_error(request, "captured viewport declaration is not safely repairable")
            remaining, _ = parsed
            replacement = ", ".join(remaining)
            tag = re.sub(r"(\bcontent\s*=\s*)(['\"])(.*?)\2", lambda m: m.group(1) + m.group(2) + html_module.escape(replacement, quote=False) + m.group(2), original, count=1, flags=re.I | re.S)
            if tag == original:
                raise self._missing_selection_error(request, "captured content attribute could not be safely updated")
            return self._make_draft(request, code_before=original, code_after=tag, rationale="Removed the captured zoom restriction(s): " + ", ".join(parsed[1]) + ". Preserved all other viewport directives.", caveats=[], original_snippet=original, selectors=node.selectors)
        if rule in {"label", "select-name"}:
            return self._generate_label(request, context, selection)
        if rule in {"button-name", "input-button-name"}:
            return self._generate_button_name(request, context, selection)
        if rule == "link-name":
            return self._generate_link_name(request, context, selection)
        if rule == "image-alt":
            return self._generate_image_alt(request, context, selection)
        if rule == "tabindex":
            return _tabindex_repair(request)
        if rule == "html-has-lang":
            return _lang_repair(request)
        if rule in {"valid-lang", "html-lang-valid"}:
            return self._generate_language_attr(request, context, selection)
        if rule == "heading-order":
            return self._generate_heading_order(request, context, selection)
        if rule == "aria-dialog-name":
            return self._generate_dialog_name(request, context, selection)
        if rule == "aria-allowed-attr":
            return self._generate_aria_allowed_attr(request, context, selection)
        if rule == "aria-required-children":
            return self._generate_required_children(request, context, selection)
        if rule == "color-contrast":
            return _contrast_repair(request)
        raise self._missing_selection_error(
            request,
            f"no evidence-backed patch generator is available for rule {rule!r}",
        )

    def _generate_label_content_name_mismatch(self, request, context, selection):
        from app.ai.providers.null_provider import _collapse, _set_attribute

        evidence = label_content_name_mismatch_evidence(context.enriched)
        if evidence is None or evidence.get("status") == "insufficient_evidence":
            reason = (evidence or {}).get("reason", "Insufficient evidence for label-content-name-mismatch repair")
            raise self._missing_selection_error(request, str(reason))
        visible = str(evidence.get("visible_text") or "").strip()
        if not visible:
            raise self._missing_selection_error(request, "no visible text for label-content-name-mismatch repair")
        existing_name = evidence.get("aria_label") or evidence.get("title") or ""
        if _collapse(visible) in _collapse(existing_name):
            raise AIUnavailableError(
                "The accessible name already contains the captured visible text.",
                details={"rule": request.rule_id, "reason": "already_compliant"},
            )
        new_name = visible if request.mode == "minimal" else (
            f"{visible} — {existing_name}" if existing_name else visible
        )
        for node in request.nodes:
            element = parse_element(node.html_snippet)
            if element is None:
                continue
            if element.attribute("aria-labelledby"):
                raise self._missing_selection_error(request, "the name comes from aria-labelledby; refusing to replace it")
            updated = _set_attribute(element.start_tag, "aria-label", new_name)
            code_after = updated + element.inner_html + element.end_tag
            rationale = (
                f"The accessible name '{existing_name}' did not contain the captured visible text '{visible}'. "
                "This patch sets aria-label from that captured text; nothing is invented."
            )
            caveats = [
                "Check that the updated name still describes the action and matches the visible wording.",
                "Only the first affected element is patched; review any other nodes reported by the scan.",
            ]
            return self._make_draft(
                request,
                code_before=node.html_snippet.strip(),
                code_after=code_after,
                rationale=rationale,
                caveats=caveats,
                original_snippet=node.html_snippet,
                selectors=node.selectors,
            )
        raise self._missing_selection_error(request, "no stored node markup could be parsed for this finding")

    def _generate_label(self, request, context, selection):
        from app.ai.providers.null_provider import _replace_first_tag, _set_attribute

        evidence = label_evidence(context.enriched) or {}
        candidate = ""
        for key in ("associated_label_text", "orphan_label_text"):
            value = selection.evidence_summary.get(key)
            if isinstance(value, str) and value.strip():
                candidate = " ".join(value.split())
                break
        if not candidate or not _usable_name(candidate):
            raise self._missing_selection_error(request, "no specific captured label text was found for this form control")
        described_texts = [str(item) for item in evidence.get("describedby_texts", [])]
        related = ""
        if described_texts:
            related += " Captured description/error text stays untouched: " + ", ".join(repr(t) for t in described_texts) + "."
        validation = dict(evidence.get("validation") or {})
        if validation.get("aria_invalid") or validation.get("aria_required"):
            related += f" Captured validation attributes stay untouched: {validation}."
        for node in request.nodes:
            snippet = node.html_snippet.strip()
            element = parse_element(snippet)
            if element is None or not element.complete:
                continue
            if element.tag not in {"input", "select", "textarea"}:
                continue
            updated = _set_attribute(element.start_tag, "aria-label", candidate)
            code_after = _replace_first_tag(snippet, element, updated)
            if code_after == snippet:
                continue
            source_kind = selection.strategy_name
            rationale = (
                f"Copies captured label text '{candidate}' into aria-label for <{element.tag}> "
                f"({source_kind} from the captured DOM evidence), preserving existing attributes, text and validation state."
                + related
            )
            caveats = [
                "The name is copied from captured label evidence. Confirm it matches the visible label and purpose of the field.",
                "A programmatic label element is preferred when possible; fix the label's for/id relationship or add a visible label by hand if needed.",
            ]
            return self._make_draft(
                request,
                code_before=snippet,
                code_after=code_after,
                rationale=rationale,
                caveats=caveats,
                original_snippet=node.html_snippet,
                selectors=node.selectors,
            )
        raise self._missing_selection_error(request, "no complete form-control markup could be patched for this label finding")

    def _generate_button_name(self, request, context, selection):
        from app.ai.providers.null_provider import _replace_first_tag, _set_attribute

        return self._generate_named_control(request, context, selection, rule_label="button")

    def _generate_link_name(self, request, context, selection):
        return self._generate_named_control(request, context, selection, rule_label="link")

    def _generate_named_control(self, request, context, selection, *, rule_label: str):
        from app.ai.providers.null_provider import _replace_first_tag, _set_attribute

        candidate = ""
        for key in ("accessible_name", "visible_text", "icon_text", "describedby_text", "existing_aria_label", "value", "alt", "title"):
            value = selection.evidence_summary.get(key)
            if isinstance(value, str) and value.strip():
                candidate = " ".join(value.split())
                break
        if not candidate or not _usable_name(candidate, strict_generic=selection.strategy_name in {"icon_text_alternative", "describedby_text_name", "title_fallback", "value_based_name"}):
            raise self._missing_selection_error(request, f"no specific captured name evidence was found for this {rule_label}")

        labelledby_value = selection.evidence_summary.get("labelledby_value")
        for node in request.nodes:
            snippet = node.html_snippet.strip()
            element = parse_element(snippet)
            if element is None:
                continue
            if rule_label == "link" and element.tag != "a":
                continue
            if rule_label == "button" and element.tag not in {"button", "input"}:
                continue
            if not element.complete:
                continue
            if selection.strategy_name == "describedby_text_name" and isinstance(labelledby_value, str) and labelledby_value.strip():
                updated = _set_attribute(element.start_tag, "aria-labelledby", labelledby_value)
                source = (
                    f"captured aria-describedby target(s) {', '.join('#' + item for item in labelledby_value.split())} "
                    f"with text '{candidate}'"
                )
            else:
                updated = _set_attribute(element.start_tag, "aria-label", candidate)
                source = {
                    "visible_text_name": "captured visible text",
                    "icon_text_alternative": "captured non-hidden icon text alternative",
                    "title_fallback": "captured title attribute",
                    "value_based_name": "captured input value/alt",
                    "aria_label_preservation": "captured aria-label",
                }.get(selection.strategy_name, "captured label evidence")
            code_after = _replace_first_tag(snippet, element, updated)
            if code_after == snippet:
                continue
            rationale = (
                f"Sets the {rule_label}'s accessible name from the {source} ('{candidate}') captured in the DOM. "
                "All existing attributes, children and unrelated markup stay unchanged."
            )
            caveats = [
                f"Confirm that '{candidate}' names the {rule_label}'s action or destination in context, not just its shape.",
                "Check the control with a screen reader and voice control; do not rely on generic placeholder names.",
            ]
            if selection.strategy_name == "describedby_text_name":
                caveats.append("The text was captured as a description; confirm it is suitable as the accessible name and not only supplementary help.")
            return self._make_draft(
                request,
                code_before=snippet,
                code_after=code_after,
                rationale=rationale,
                caveats=caveats,
                original_snippet=node.html_snippet,
                selectors=node.selectors,
            )
        raise self._missing_selection_error(request, f"no complete {rule_label} markup could be patched for this finding")

    def _generate_image_alt(self, request, context, selection):
        from app.ai.providers.null_provider import _replace_first_tag, _set_attribute

        for node in request.nodes:
            snippet = node.html_snippet.strip()
            element = parse_element(snippet)
            if element is None or element.tag != "img" or not element.complete:
                continue
            updated = _set_attribute(element.start_tag, "alt", "")
            if request.mode == "recommended":
                updated = _set_attribute(updated, "role", "presentation")
            code_after = _replace_first_tag(snippet, element, updated)
            if code_after == snippet:
                continue
            rationale = (
                "Adds empty alt, marking the captured image as decorative so assistive technology skips it."
                + (" The recommended patch also adds role=presentation." if request.mode == "recommended" else "")
            )
            caveats = [
                "Only use empty alt when the image is genuinely decorative. Otherwise replace it with a short description of its purpose.",
                "Empty alt hides the image from screen readers; check that no meaning is lost.",
            ]
            return self._make_draft(
                request,
                code_before=snippet,
                code_after=code_after,
                rationale=rationale,
                caveats=caveats,
                original_snippet=node.html_snippet,
                selectors=node.selectors,
            )
        raise self._missing_selection_error(request, "no complete img markup could be patched for this image-alt finding")

    def _generate_language_attr(self, request, context, selection):
        from app.ai.providers.null_provider import _replace_first_tag, _set_attribute

        evidence = language_attribute_evidence(context.enriched)
        raw = str(evidence.get("captured_lang") or "").strip()
        normalized = str(selection.evidence_summary.get("normalized_lang") or "").strip()
        if not raw or not normalized:
            raise self._missing_selection_error(request, "no captured language tag could be normalized safely")
        is_root = bool(evidence.get("is_root")) or context.enriched.target.tag == "html"
        if is_root:
            requested_root = str(request.document_root_tag or "").strip()
            if "<html" in requested_root:
                root_tag = requested_root
            else:
                root_tag = context.enriched.target.start_tag
            updated = _set_attribute(str(root_tag), "lang", normalized)
            rationale = (
                f"Normalizes captured lang='{raw}' on the root <html> element to '{normalized}' in place. "
                "Every other root attribute and the whole document stay unchanged."
            )
            caveats = [
                f"Confirm that {normalized} is the correct BCP 47 tag for this content; a wrong tag changes screen-reader pronunciation.",
                "Only the lang attribute changes; check nested passages that use a different language.",
            ]
            return self._make_draft(
                request,
                code_before=str(root_tag),
                code_after=updated,
                rationale=rationale,
                caveats=caveats,
                original_snippet=str(root_tag),
            )
        for node in request.nodes:
            snippet = node.html_snippet.strip()
            element = parse_element(snippet)
            if element is None or not element.complete:
                continue
            if element.attribute("lang") is None:
                continue
            updated = _set_attribute(element.start_tag, "lang", normalized)
            code_after = _replace_first_tag(snippet, element, updated)
            if code_after == snippet:
                continue
            rationale = (
                f"Normalizes captured lang='{raw}' on <{element.tag}> to '{normalized}' using the BCP 47 canonical form. "
                "The element's text, other attributes and surrounding markup stay unchanged."
            )
            caveats = [
                f"Confirm that {normalized} is the correct language for this passage; a wrong tag changes screen-reader pronunciation.",
                "Check that nearby passages in other languages still carry their own correct lang attributes.",
            ]
            return self._make_draft(
                request,
                code_before=snippet,
                code_after=code_after,
                rationale=rationale,
                caveats=caveats,
                original_snippet=node.html_snippet,
                selectors=node.selectors,
            )
        raise self._missing_selection_error(request, "no complete element with the captured lang attribute could be patched")

    def _generate_heading_order(self, request, context, selection):
        evidence = heading_order_evidence(context.enriched)
        target_info = dict(evidence.get("target") or {})
        previous = dict(evidence.get("previous") or {}) if isinstance(evidence.get("previous"), dict) else {}
        old_level = target_info.get("level")
        new_level = selection.evidence_summary.get("recommended_level")
        if not isinstance(old_level, int) or not isinstance(new_level, int):
            raise self._missing_selection_error(request, "no captured heading level recommendation is available")
        for node in request.nodes:
            snippet = node.html_snippet.strip()
            element = parse_element(snippet)
            if element is None or not element.complete:
                continue
            if element.tag != f"h{old_level}":
                continue
            new_start = re.sub(rf"^<\s*h{old_level}\b", f"<h{new_level}", element.start_tag, count=1, flags=re.IGNORECASE)
            if new_start == element.start_tag:
                continue
            new_end = re.sub(rf"^</\s*h{old_level}\s*>$", f"</h{new_level}>", element.end_tag, count=1, flags=re.IGNORECASE)
            if not new_end:
                continue
            code_after = new_start + element.inner_html + new_end
            rationale = (
                f"The preceding captured heading is <{previous.get('tag')} id={previous.get('id')!r}> '{previous.get('text')}'. "
                f"Changes <{element.tag} id={target_info.get('id')!r}> to <h{new_level}> so the level steps from {previous.get('level')} to {new_level}; "
                "text, attributes and inner markup are preserved."
            )
            caveats = [
                "Check the full heading outline after this change, including headings that follow this element.",
                "Only the first affected node is patched; apply the same review to other skipped headings reported by the scan.",
            ]
            return self._make_draft(
                request,
                code_before=snippet,
                code_after=code_after,
                rationale=rationale,
                caveats=caveats,
                original_snippet=node.html_snippet,
                selectors=node.selectors,
            )
        raise self._missing_selection_error(request, "no complete native heading element could be patched for heading-order")

    def _generate_dialog_name(self, request, context, selection):
        from app.ai.providers.null_provider import _replace_first_tag, _set_attribute

        evidence = dialog_evidence(context.enriched) or {}
        heading = evidence.get("selected_heading") if isinstance(evidence.get("selected_heading"), dict) else None
        if not heading:
            raise self._missing_selection_error(request, "no captured dialog heading is available to name the dialog")
        heading_text = str(heading.get("text") or "").strip()
        heading_id = str(heading.get("id") or "").strip()
        strategy = selection.strategy_name
        if strategy == "labelledby_heading":
            if not heading_id:
                raise self._missing_selection_error(request, "the captured dialog heading has no id for aria-labelledby")
        elif not _usable_name(heading_text):
            raise self._missing_selection_error(request, "the captured dialog heading text is generic")
        for node in request.nodes:
            snippet = node.html_snippet.strip()
            element = parse_element(snippet)
            if element is None or not element.complete:
                continue
            if element.tag not in {"div", "dialog", "section", "form"}:
                continue
            if strategy == "labelledby_heading":
                updated = _set_attribute(element.start_tag, "aria-labelledby", heading_id)
                rationale = (
                    f"Uses the captured dialog heading <{heading.get('tag')} id='{heading_id}'> '{heading_text}' as the dialog name "
                    f"by adding aria-labelledby='{heading_id}'. Captured focusable controls inside the dialog are unchanged; "
                    "this patch does not add focus trapping or return-focus behavior."
                )
            else:
                updated = _set_attribute(element.start_tag, "aria-label", heading_text)
                rationale = (
                    f"Copies the captured dialog heading text '{heading_text}' from <{heading.get('tag')}> into aria-label because the heading has no id. "
                    "All existing dialog attributes, content and focusable controls stay unchanged; this patch does not add focus management."
                )
            code_after = _replace_first_tag(snippet, element, updated)
            if code_after == snippet:
                continue
            focusable = evidence.get("focusable_controls") or []
            focus_desc = ", ".join(
                f"<{item['tag']}>" + (f"#{item.get('id')}" if item.get("id") else "") for item in focusable
            ) or "none captured"
            caveats = [
                "Verify the dialog name in the accessibility tree and confirm it matches the visible heading.",
                f"Focus management was not changed. Captured focusable controls: {focus_desc}. Test initial focus, focus containment and focus return on close in Chromium and Firefox.",
            ]
            return self._make_draft(
                request,
                code_before=snippet,
                code_after=code_after,
                rationale=rationale,
                caveats=caveats,
                original_snippet=node.html_snippet,
                selectors=node.selectors,
            )
        raise self._missing_selection_error(request, "no complete dialog element could be patched for aria-dialog-name")

    def _generate_aria_allowed_attr(self, request, context, selection):
        from app.ai.providers.null_provider import _remove_attribute, _replace_first_tag

        evidence = aria_allowed_attr_evidence(context.enriched)
        disallowed = list(evidence.get("disallowed_attributes") or [])
        if not disallowed:
            raise self._missing_selection_error(request, "no captured disallowed ARIA attributes are available to remove")
        names = [str(item["name"]) for item in disallowed]
        for node in request.nodes:
            snippet = node.html_snippet.strip()
            element = parse_element(snippet)
            if element is None or not element.complete:
                continue
            updated = element.start_tag
            for name in names:
                updated = _remove_attribute(updated, name)
            if updated == element.start_tag:
                continue
            code_after = _replace_first_tag(snippet, element, updated)
            desc = ", ".join(f"{item['name']}='{item['value']}'" for item in disallowed)
            visible = (context.enriched.target.name_inputs.visible_text or "").strip()
            text_note = f" The captured visible text is '{visible}'." if visible else ""
            rationale = (
                f"Removes ARIA attribute(s) rejected by aria-allowed-attr on captured <{element.tag}> with role '{evidence.get('role')}': {desc}."
                f" The captured role, text, children and all other attributes stay unchanged.{text_note}"
            )
            caveats = [
                "Removing the attribute does not choose a replacement state. If the widget needs that state, use a valid ARIA role/pattern and test it.",
                "Check the widget with keyboard and screen reader in Chromium and Firefox after applying the patch.",
            ]
            return self._make_draft(
                request,
                code_before=snippet,
                code_after=code_after,
                rationale=rationale,
                caveats=caveats,
                original_snippet=node.html_snippet,
                selectors=node.selectors,
            )
        raise self._missing_selection_error(request, "no complete element with the disallowed ARIA attribute could be patched")

    def _generate_required_children(self, request, context, selection):
        from app.ai.providers.null_provider import _set_attribute

        evidence = aria_widget_evidence(context.enriched)
        children = list(evidence.get("children") or [])
        if evidence.get("role") != "tablist" or not children:
            raise self._missing_selection_error(request, "no captured tablist children are available for role=tab assignment")
        for node in request.nodes:
            snippet = node.html_snippet.strip()
            element = parse_element(snippet)
            if element is None or not element.complete:
                continue
            inner = element.inner_html
            changed = 0
            for child in children:
                child_outer = str(child.get("outer_html") or "")
                child_start = str(child.get("start_tag") or "")
                if not child_outer or not child_start or child.get("explicit_role"):
                    continue
                if child.get("tag") != "button":
                    continue
                new_start = _set_attribute(child_start, "role", "tab")
                new_outer = new_start + child_outer[len(child_start):]
                if child_outer in inner:
                    inner = inner.replace(child_outer, new_outer, 1)
                    changed += 1
            if changed == 0:
                continue
            code_after = element.start_tag + inner + element.end_tag
            desc = ", ".join(f"button#{child.get('id')} ('{child.get('text')}')" for child in children)
            rationale = (
                f"Captured <{element.tag} role='tablist'> has direct native button children: {desc}. "
                "Adds role='tab' to each captured button while preserving its text, other attributes and the container markup."
            )
            caveats = [
                "role='tab' aligns the captured buttons with the required tablist structure, but keyboard interaction and aria-selected state were not changed. Verify arrow-key, Tab and activation behavior in Chromium and Firefox.",
                "Only the first affected container is patched; review any other tablists reported by the scan.",
            ]
            return self._make_draft(
                request,
                code_before=snippet,
                code_after=code_after,
                rationale=rationale,
                caveats=caveats,
                original_snippet=node.html_snippet,
                selectors=node.selectors,
            )
        raise self._missing_selection_error(request, "no complete tablist element could be patched for aria-required-children")


_strategy_engine = RepairStrategyEngine()


def get_strategy_engine() -> RepairStrategyEngine:
    """Get the repair strategy engine instance."""
    return _strategy_engine
