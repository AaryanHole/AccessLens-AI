"""Phase 4 evidence-based confidence and semantic repair intelligence.

This module adds three things to the existing repair pipeline without changing its
public contracts:

1. Evidence-based confidence levels for generated repairs, with explicit reasons.
   Levels are: verified, probable, manual_review.

2. Semantic name quality checks for accessible names that the engine may produce.
   This detects generic, duplicated, misleading, and contextually incorrect names.

3. Safe deterministic strategy helpers for high-value unsupported rules where the
   evidence AccessLens already captures is sufficient. Unsafe or ambiguous cases
   are refused or routed to manual review.

Nothing here invents meaningful labels or image descriptions. When the evidence is
insufficient, it routes to manual review rather than guessing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.repair.act_rules import ActOutcome, act_outcome_from_evidence
from app.repair.context import (
    button_name_evidence,
    build_enriched_context,
    dialog_evidence,
    label_content_name_mismatch_evidence,
    label_evidence,
    link_name_evidence,
    nested_interactive_evidence,
)

# ---------------------------------------------------------------------------
# Confidence levels
# ---------------------------------------------------------------------------

ConfidenceLevel = str
CONFIDENCE_VERIFIED = "verified"
CONFIDENCE_PROBABLE = "probable"
CONFIDENCE_MANUAL_REVIEW = "manual_review"


@dataclass(frozen=True, slots=True)
class Confidence:
    """An evidence-based confidence assessment for one repair suggestion.

    This is intentionally separate from the actual verification result. A provider
    may only attach confidence that is supported by the evidence it actually saw.
    The real verification result comes from axe and from the sandbox, not from this
    field. An AI-generated explanation must never override the actual verification.
    """

    level: ConfidenceLevel
    reasons: tuple[str, ...]
    evidence_summary: dict[str, Any]
    missing_evidence: tuple[str, ...]
    manual_review_reason: str | None = None

    @property
    def is_manual_review(self) -> bool:
        return self.level == CONFIDENCE_MANUAL_REVIEW

    @property
    def is_verified(self) -> bool:
        return self.level == CONFIDENCE_VERIFIED

    @property
    def is_probable(self) -> bool:
        return self.level == CONFIDENCE_PROBABLE


# ---------------------------------------------------------------------------
# Semantic name quality
# ---------------------------------------------------------------------------

GENERIC_NAMES = frozenset(
    {
        "button",
        "link",
        "input",
        "field",
        "form field",
        "form",
        "click",
        "here",
        "more",
        "details",
        "read more",
        "click here",
        "submit",
        "go",
        "menu",
        "dialog",
        "modal",
        "widget",
        "element",
        "control",
        "page",
    }
)


@dataclass(frozen=True, slots=True)
class SemanticNameIssues:
    """Issues found in a candidate accessible name."""

    name: str
    issues: tuple[str, ...] = field(default_factory=tuple)
    is_generic: bool = False
    is_duplicated: bool = False
    is_misleading: bool = False
    is_contextually_incorrect: bool = False

    @property
    def has_issues(self) -> bool:
        return bool(self.issues)


def assess_semantic_name(
    candidate_name: str,
    *,
    rule_id: str,
    element_tag: str,
    visible_text: str | None = None,
    existing_name: str | None = None,
    associated_label_text: str | None = None,
    context_text: str | None = None,
) -> SemanticNameIssues:
    """Assess the semantic quality of a candidate accessible name.

    This does not reject names on its own. It reports issues so the strategy engine
    can prefer better names or route to manual review when the evidence is weak.
    """
    name = (candidate_name or "").strip()
    issues: list[str] = []

    if not name:
        return SemanticNameIssues(name=name, issues=("empty name",))

    lowered = name.casefold()
    tokens = lowered.split()

    # Generic placeholder names
    if lowered in GENERIC_NAMES:
        issues.append("name is a generic placeholder")
    elif set(tokens) <= GENERIC_NAMES and len(tokens) <= 2:
        issues.append("name is built only from generic terms")

    # Duplicated across visible text and name
    if visible_text and existing_name:
        if _collapse(visible_text) == _collapse(existing_name):
            issues.append("name duplicates visible text exactly")
        elif _collapse(visible_text) in _collapse(existing_name) and _collapse(existing_name).strip() == _collapse(visible_text).strip():
            issues.append("name repeats the visible text with no added meaning")

    # Misleading: name and visible text point to different actions
    if visible_text and existing_name:
        if not _collapse(visible_text) in _collapse(existing_name) and not _collapse(existing_name) in _collapse(visible_text):
            if _different_action_words(visible_text, existing_name):
                issues.append("name and visible text suggest different actions")

    # Contextually incorrect: name does not match nearby label or context
    if associated_label_text and name:
        if associated_label_text.strip() and not _collapse(associated_label_text) in _collapse(name):
            issues.append("name does not match the associated visible label")

    if context_text and name:
        if context_text.strip() and not _collapse(context_text) in _collapse(name):
            issues.append("name does not match nearby context")

    if issues:
        return SemanticNameIssues(
            name=name,
            issues=tuple(issues),
            is_generic=any("generic" in i for i in issues),
            is_duplicated=any("duplicat" in i for i in issues),
            is_misleading=any("different actions" in i for i in issues),
            is_contextually_incorrect=any("does not match" in i for i in issues),
        )

    return SemanticNameIssues(name=name)


# ---------------------------------------------------------------------------
# Confidence builders
# ---------------------------------------------------------------------------

def confidence_from_selection_and_context(
    rule_id: str,
    request: Any,
    selection: Any,
    context: Any,
) -> Confidence:
    """Build a confidence assessment from a strategy selection and enriched context.

    This uses the same evidence the strategy engine used. It never invents evidence
    to raise confidence.
    """
    enriched = getattr(context, "enriched", None)
    if enriched is None:
        return Confidence(
            level=CONFIDENCE_MANUAL_REVIEW,
            reasons=("no enriched context",),
            evidence_summary={},
            missing_evidence=("enriched context",),
            manual_review_reason="The repair could not be assessed from the available evidence.",
        )

    goal = _confidence_goal(rule_id, request, selection, enriched)
    return Confidence(
        level=goal.level,
        reasons=goal.reasons,
        evidence_summary=goal.evidence_summary,
        missing_evidence=goal.missing_evidence,
        manual_review_reason=goal.manual_review_reason,
    )


@dataclass(frozen=True, slots=True)
class _ConfidenceGoal:
    level: ConfidenceLevel
    reasons: tuple[str, ...]
    evidence_summary: dict[str, Any]
    missing_evidence: tuple[str, ...]
    manual_review_reason: str | None = None


def _confidence_goal(rule_id: str, request: Any, selection: Any, enriched: Any) -> _ConfidenceGoal:
    """Determine the appropriate confidence level for one repair selection."""
    strategy = getattr(selection, "strategy_name", None)
    safety_notes = tuple(getattr(selection, "safety_notes", []) or ())
    missing = tuple(getattr(selection, "missing_evidence", []) or ())
    evidence = getattr(selection, "evidence_summary", {}) or {}

    target = getattr(enriched, "target", None)
    tag = getattr(target, "tag", None) if target is not None else None

    # Strategy-level signals
    is_human_review_strategy = strategy in {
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

    if is_human_review_strategy:
        return _ConfidenceGoal(
            level=CONFIDENCE_MANUAL_REVIEW,
            reasons=(f"strategy requires human review: {strategy}",),
            evidence_summary=evidence,
            missing_evidence=missing,
            manual_review_reason="No safe automated strategy was available for this repair.",
        )

    # Safety concerns from the selection
    if any("human review" in note for note in safety_notes):
        return _ConfidenceGoal(
            level=CONFIDENCE_MANUAL_REVIEW,
            reasons=(f"safety concern requires human review: {safety_notes[0]}",),
            evidence_summary=evidence,
            missing_evidence=missing,
            manual_review_reason="The selected strategy flagged a safety concern.",
        )

    # Missing evidence that matters for the rule
    if _has_substantive_missing_evidence(rule_id, missing, tag):
        return _ConfidenceGoal(
            level=CONFIDENCE_MANUAL_REVIEW,
            reasons=("Important evidence is missing for this repair.",),
            evidence_summary=evidence,
            missing_evidence=missing,
            manual_review_reason="Repair confidence is lowered by missing evidence.",
        )

    # Deterministic, directly verifiable repairs
    if rule_id in {"tabindex", "html-has-lang", "color-contrast", "valid-lang", "html-lang-valid", "heading-order", "aria-allowed-attr", "aria-required-children"}:
        return _ConfidenceGoal(
            level=CONFIDENCE_VERIFIED,
            reasons=(f"deterministic strategy for {rule_id}",),
            evidence_summary=evidence,
            missing_evidence=missing,
        )

    # Name-based repairs are probable by default; verified only if evidence is strong
    if rule_id in {"button-name", "link-name", "label", "select-name", "input-button-name", "label-content-name-mismatch"}:
        if _has_strong_name_evidence(rule_id, tag, target, evidence):
            return _ConfidenceGoal(
                level=CONFIDENCE_PROBABLE,
                reasons=(f"name repair supported by visible or associated label evidence",),
                evidence_summary=evidence,
                missing_evidence=missing,
            )
        return _ConfidenceGoal(
            level=CONFIDENCE_PROBABLE,
            reasons=(f"name repair with partial evidence for {rule_id}",),
            evidence_summary=evidence,
            missing_evidence=missing,
        )

    # Image alt is probable only when decorative assumption is explicitly acceptable
    if rule_id == "image-alt":
        return _ConfidenceGoal(
            level=CONFIDENCE_PROBABLE,
            reasons=("empty alt is a safe default but the decorative assumption must be verified",),
            evidence_summary=evidence,
            missing_evidence=missing,
        )

    # Fallback
    if missing:
        return _ConfidenceGoal(
            level=CONFIDENCE_MANUAL_REVIEW,
            reasons=("Repair selected on limited evidence.",),
            evidence_summary=evidence,
            missing_evidence=missing,
            manual_review_reason="Insufficient evidence to raise confidence.",
        )

    return _ConfidenceGoal(
        level=CONFIDENCE_PROBABLE,
        reasons=("Repair selected from available evidence.",),
        evidence_summary=evidence,
        missing_evidence=missing,
    )


def _has_substantive_missing_evidence(rule_id: str, missing: tuple[str, ...], tag: str | None) -> bool:
    """Return True when missing evidence is significant enough to lower confidence."""
    if rule_id in {"tabindex", "html-has-lang", "color-contrast", "valid-lang", "html-lang-valid", "heading-order", "aria-allowed-attr", "aria-required-children"}:
        return False
    substantive = {
        "no visible text",
        "no visible text in captured markup",
        "no associated visible label",
        "no associated visible label in context",
        "no associated label in context",
        "no name or id attribute",
        "no id attribute",
        "no existing aria-label",
        "no title attribute",
        "no href attribute",
        "no better naming evidence available",
        "existing aria-label is generic placeholder",
    }
    return any(m.strip() in substantive for m in missing)


def _has_strong_name_evidence(rule_id: str, tag: str | None, target: Any, evidence: dict[str, Any]) -> bool:
    """Return True when name evidence is strong enough to be called probable and specific."""
    if rule_id == "label-content-name-mismatch":
        return bool(
            evidence.get("visible_text")
            and isinstance(evidence.get("visible_text"), str)
            and evidence["visible_text"].strip()
        )
    if rule_id in {"button-name", "input-button-name"}:
        if target is None:
            return False
        label_ev = button_name_evidence(
            type("c", (), {"enriched": target})()
            if not hasattr(target, "tag")
            else None
        ) if False else None
        return bool(
            evidence.get("visible_text")
            or evidence.get("label")
            or evidence.get("accessible_name")
            or evidence.get("icon_text")
            or evidence.get("describedby_text")
            or evidence.get("associated_label_text")
            or evidence.get("existing_aria_label")
            or evidence.get("title")
            or evidence.get("value")
        )
    if rule_id in {"label", "select-name"}:
        return bool(
            (evidence.get("associated_label_text") and isinstance(evidence.get("associated_label_text"), str) and evidence["associated_label_text"].strip())
            or (evidence.get("orphan_label_text") and isinstance(evidence.get("orphan_label_text"), str) and evidence["orphan_label_text"].strip())
        )
    if rule_id == "link-name":
        return bool(
            (evidence.get("visible_text") and isinstance(evidence.get("visible_text"), str) and evidence["visible_text"].strip())
            or evidence.get("accessible_name")
            or evidence.get("icon_text")
            or evidence.get("describedby_text")
        )
    return False


def _different_action_words(visible_text: str, existing_name: str) -> bool:
    """Return True when the visible text and existing name look like different actions."""
    v = _collapse(visible_text)
    n = _collapse(existing_name)
    if not v or not n:
        return False
    small = {"add", "save", "delete", "remove", "open", "close", "new", "edit", "cancel", "send"}
    v_has = bool(set(v.split()) & small)
    n_has = bool(set(n.split()) & small)
    return v_has and n_has and v != n


def _collapse(text: str) -> str:
    return " ".join((text or "").split()).casefold()


# ---------------------------------------------------------------------------
# ACT-based confidence input
# ---------------------------------------------------------------------------

def confidence_from_act_outcome(outcome: ActOutcome) -> Confidence:
    """Map an ACT outcome to a confidence level.

    ACT outcomes are about rule expectations, not the full repair. This mapping is
    intentionally conservative:
    - pass outcomes may support a probable confidence when the repair is also verified
    - fail outcomes do not raise confidence by themselves
    - incomplete outcomes route to manual review
    - notApplicable outcomes do not support the repair
    """
    if outcome.outcome == "pass":
        return Confidence(
            level=CONFIDENCE_PROBABLE,
            reasons=(f"ACT rule {outcome.rule_id} passed for the captured evidence",),
            evidence_summary=outcome.evidence,
            missing_evidence=(),
        )
    if outcome.outcome == "incomplete":
        return Confidence(
            level=CONFIDENCE_MANUAL_REVIEW,
            reasons=(f"ACT rule {outcome.rule_id} could not be decided from the captured evidence",),
            evidence_summary=outcome.evidence,
            missing_evidence=("insufficient evidence for ACT rule",),
            manual_review_reason="ACT outcome is incomplete; manual review is needed.",
        )
    if outcome.outcome == "notApplicable":
        return Confidence(
            level=CONFIDENCE_MANUAL_REVIEW,
            reasons=(f"ACT rule {outcome.rule_id} does not apply to this target",),
            evidence_summary=outcome.evidence,
            missing_evidence=("ACT rule not applicable",),
            manual_review_reason="ACT rule is not applicable to this target.",
        )
    # fail
    return Confidence(
        level=CONFIDENCE_MANUAL_REVIEW,
        reasons=(f"ACT rule {outcome.rule_id} failed on the captured evidence",),
        evidence_summary=outcome.evidence,
        missing_evidence=(),
        manual_review_reason="ACT rule failure must be reviewed before claiming a fix.",
    )
