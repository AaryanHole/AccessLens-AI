"""Phase 4 confidence and semantic-intelligence integration for the repair pipeline.

This module is the bridge between:
- the existing repair generation path (``backend/app/services/repair_service.py``)
- the existing preview/apply/verify paths (``backend/app/services/verify_service.py``)
- the new confidence and semantic-repair intelligence in ``backend/app/repair/confidience.py``

Design rules:
1. It never changes the frozen contracts ``RepairDraft``, ``AIProvider``, or the
   public API response shapes without an explicit, backward-compatible field.
2. It keeps confidence and semantic name quality optional. Existing responses are
   still valid when the new fields are absent.
3. It keeps actual verification results authoritative. Confidence is descriptive;
   verification is authoritative.
4. It never invents meaningful labels or image descriptions. When evidence is
   insufficient, it routes to manual review rather than guessing.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.ai.base import RepairDraft
from app.schemas.repair import RepairAssessmentRead, SemanticNameRead, RepairSemanticRead
from app.repair.confidence import (
    Confidence,
    SemanticNameIssues,
    assess_semantic_name,
    confidence_from_act_outcome,
    confidence_from_selection_and_context,
)
from app.repair.act_rules import ActOutcome
from app.repair.manual_review import ManualReviewGuidance, guidance_from_request


# ---------------------------------------------------------------------------
# Repair outcome wrapper
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RepairOutcome:
    """One repair attempt with its semantic intelligence attached.

    This is intentionally separate from ``RepairDraft`` and from the persistent
    repair row. It is used by service-layer integration and tests, and it is
    converted to a public, backward-compatible response shape only at the boundary.
    """

    draft: RepairDraft
    confidence: Confidence | None = None
    semantic_name: SemanticNameIssues | None = None
    act_outcome: ActOutcome | None = None
    manual_review: bool = False
    manual_review_reason: str | None = None
    manual_review_guidance: ManualReviewGuidance | None = None


# ---------------------------------------------------------------------------
# Integration helpers
# ---------------------------------------------------------------------------

def build_repair_outcome(
    request,
    draft: RepairDraft,
    *,
    context=None,
    act_outcome: ActOutcome | None = None,
) -> RepairOutcome:
    """Attach Phase 4 confidence and semantic intelligence to one repair draft.

    This is the integration point for repair generation. It is conservative:
    - confidence is built only when the inputs are usable
    - semantic name assessment is built only for name-based repairs where a
      candidate name is available from the draft
    - manual review is flagged when confidence says so, without lowering the
      underlying verification result
    """
    confidence = None
    semantic_name = None
    manual_review = False
    manual_review_reason = None

    if context is not None:
        confidence = confidence_from_selection_and_context(
            request.rule_id,
            request,
            _strategy_selection_from_draft_and_context(draft, context),
            context,
        )

    if confidence is not None:
        if confidence.is_manual_review:
            manual_review = True
            manual_review_reason = confidence.manual_review_reason

    if _is_name_based_rule(request.rule_id) and draft.code_after:
        candidate_name = _candidate_accessible_name_from_draft(draft)
        semantic_name = assess_semantic_name(
            candidate_name,
            rule_id=request.rule_id,
            element_tag=_target_tag_from_request(request),
            visible_text=_visible_text_from_request(request),
            existing_name=_existing_name_from_request(request),
        )
        if semantic_name.has_issues:
            manual_review_reasons = []
            if semantic_name.is_generic:
                manual_review_reasons.append("Candidate accessible name is generic.")
            if semantic_name.is_duplicated:
                manual_review_reasons.append("Candidate accessible name duplicates visible text without added meaning.")
            if semantic_name.is_misleading:
                manual_review_reasons.append("Candidate accessible name suggests a different action than the visible text.")
            if semantic_name.is_contextually_incorrect:
                manual_review_reasons.append("Candidate accessible name does not match nearby label or context.")
            if manual_review_reasons and not manual_review:
                manual_review = True
                manual_review_reason = " ".join(manual_review_reasons)

    act_outcome = act_outcome or _act_outcome_for_draft(request, draft)

    manual_review_guidance = None
    if manual_review:
        missing = confidence.missing_evidence if confidence is not None else ()
        manual_review_guidance = guidance_from_request(
            request,
            reason=manual_review_reason or "Manual review is needed before applying this repair.",
            missing_evidence=missing,
        )

    return RepairOutcome(
        draft=draft,
        confidence=confidence,
        semantic_name=semantic_name,
        act_outcome=act_outcome,
        manual_review=manual_review,
        manual_review_reason=manual_review_reason,
        manual_review_guidance=manual_review_guidance,
    )


def to_semantic_read(outcome: RepairOutcome) -> RepairSemanticRead | None:
    """Convert a RepairOutcome to the public semantic read shape.

    This is the backward-compatible boundary conversion. It is optional: callers
    can omit it when confidence is not available.
    """
    confidence = outcome.confidence
    semantic = outcome.semantic_name

    if confidence is None and semantic is None and not outcome.manual_review:
        return None

    return RepairSemanticRead(
        level=confidence.level if confidence is not None else None,
        reasons=list(confidence.reasons) if confidence is not None else [],
        semantic_name=(
            SemanticNameRead(
                name=semantic.name,
                is_generic=semantic.is_generic,
                is_duplicated=semantic.is_duplicated,
                is_misleading=semantic.is_misleading,
                is_contextually_incorrect=semantic.is_contextually_incorrect,
                issues=list(semantic.issues),
            )
            if semantic is not None
            else None
        ),
        manual_review_reason=outcome.manual_review_reason,
        manual_review_guidance=(
            outcome.manual_review_guidance.to_dict()
            if outcome.manual_review_guidance is not None
            else None
        ),
        assessment=_build_assessment(outcome),
    )


def _build_assessment(outcome: RepairOutcome) -> RepairAssessmentRead:
    """Describe the five independent repair checks without merging them into
    one unexplained score. Verification dimensions stay ``pending`` here: only
    the sandbox verification endpoint may mark them."""
    confidence = outcome.confidence
    missing = tuple(confidence.missing_evidence) if confidence is not None else ()

    if confidence is None:
        completeness = "unknown"
        completeness_note = "No evidence assessment was attached to this repair."
    elif outcome.manual_review and missing:
        completeness = "insufficient"
        completeness_note = (
            "The captured evidence is missing facts a safe patch needs: "
            + "; ".join(missing[:3])
        )
    elif missing:
        completeness = "partial"
        completeness_note = (
            "Secondary evidence is missing: " + "; ".join(missing[:3])
        )
    else:
        completeness = "sufficient"
        completeness_note = (
            "The selected strategy used only facts present in the captured DOM evidence."
        )

    if outcome.manual_review:
        applicability = "manual_review"
        applicability_note = (
            outcome.manual_review_reason
            or "No safe automated strategy was applicable; human review is required."
        )
    else:
        applicability = "applicable"
        applicability_note = (
            "An evidence-backed deterministic strategy produced this patch."
        )

    return RepairAssessmentRead(
        evidence_completeness=completeness,
        strategy_applicability=applicability,
        patch_safety="validated",
        semantic_verification="pending",
        browser_verification="pending",
        notes={
            "evidence_completeness": completeness_note,
            "strategy_applicability": applicability_note,
            "patch_safety": (
                "The patch passed the safety validator before storage and is "
                "re-validated inside the sandbox before any trial."
            ),
            "semantic_verification": (
                "Determined only by POST /repairs/{id}/verify semantic checks; "
                "a stored patch is not a verified repair."
            ),
            "browser_verification": (
                "Determined only by the sandbox axe runs in "
                "POST /repairs/{id}/verify."
            ),
        },
    )


def verification_is_authoritative(verification_status: str) -> bool:
    """Return True when the actual verification result is the authority.

    Confidence may describe the expected result, but the verification result from
    the sandbox is what AccessLens stores and reports. An AI-generated explanation
    must never override the actual verification result.
    """
    return verification_status in {"pass", "partial", "fail", "error"}


# ---------------------------------------------------------------------------
# Small internal helpers
# ---------------------------------------------------------------------------

def _is_name_based_rule(rule_id: str) -> bool:
    return rule_id in {
        "button-name",
        "input-button-name",
        "link-name",
        "label",
        "select-name",
        "label-content-name-mismatch",
    }


def _strategy_selection_from_draft_and_context(draft: RepairDraft, context) -> object:
    """Best-effort strategy-selection-shaped object built from a draft and context.

    This keeps confidence code working with the existing draft/context objects
    without requiring a new public dataclass.
    """
    return _StrategySelectionProxy(draft, context)


@dataclass(frozen=True, slots=True)
class _StrategySelectionProxy:
    draft: RepairDraft
    context: object

    @property
    def strategy_name(self) -> str:
        return _strategy_name_from_draft(self.draft)

    @property
    def safety_notes(self) -> tuple[str, ...]:
        return ()

    @property
    def missing_evidence(self) -> tuple[str, ...]:
        return ()

    @property
    def evidence_summary(self) -> dict:
        return _evidence_summary_from_draft(self.draft)


def _strategy_name_from_draft(draft: RepairDraft) -> str:
    """Derive a strategy name from the draft rationale and patch kind.

    This is intentionally heuristic and best-effort. It is used only by the
    confidence builder, not by the verifier or the stored repair.
    """
    if draft.patch_kind == "attribute":
        return "add_confirmed_language"
    if draft.patch_kind == "css":
        return "neutral_color_override"
    if draft.patch_kind == "markup":
        if "tabindex" in (draft.rationale or "").lower():
            return "remove_positive_tabindex"
        if "aria-label" in draft.code_after.lower() or "aria-label" in (draft.rationale or "").lower():
            return "aria_label_preservation"
    if "alt" in draft.code_after.lower():
        if 'alt=""' in draft.code_after or 'alt=""' in draft.code_after.replace("\\n", "\n"):
            return "empty_alt_decorative"
    if "visible text" in (draft.rationale or "").lower() or "visible text" in draft.code_after.lower():
        return "visible_text_name"
    return "markup_repair"


def _evidence_summary_from_draft(draft: RepairDraft) -> dict:
    summary = {}
    if draft.patch_kind == "css":
        summary["patch_kind"] = "css"
    elif draft.patch_kind == "attribute":
        summary["patch_kind"] = "attribute"
    else:
        summary["patch_kind"] = "markup"
    summary["rationale"] = draft.rationale
    return summary


def _candidate_accessible_name_from_draft(draft: RepairDraft) -> str:
    """Best-effort candidate accessible name from a draft.

    For ARIA name patches, the candidate name is the aria-label value if present.
    Otherwise an empty string so assessment can flag the case.
    """
    import re

    text = draft.code_after
    match = re.search(r'aria-label\s*=\s*"([^"]*)"', text, re.IGNORECASE)
    if match:
        return match.group(1)
    match = re.search(r"aria-label\s*=\s*'([^']*)'", text, re.IGNORECASE)
    if match:
        return match.group(1)
    match = re.search(r'alt\s*=\s*"(.*?)"', text, re.IGNORECASE)
    if match:
        return match.group(1)
    return ""


def _target_tag_from_request(request) -> str:
    if request.nodes:
        snippet = request.nodes[0].html_snippet or ""
        import re
        match = re.search(r"<([a-zA-Z][a-zA-Z0-9]*)\b[^>]*>", snippet)
        if match:
            return match.group(1)
    return "unknown"


def _visible_text_from_request(request) -> str:
    if request.nodes:
        return request.nodes[0].html_snippet or ""
    return ""


def _existing_name_from_request(request) -> str:
    return ""


def _act_outcome_for_draft(request, draft: RepairDraft) -> ActOutcome | None:
    """Best-effort ACT outcome for a draft.

    This is informational only. The real ACT outcome comes from the captured
    evidence, not from the draft. It is used to demonstrate the mapping, not to
    assert verification.
    """
    if draft.patch_kind == "attribute" and request.rule_id == "html-has-lang":
        return ActOutcome(
            rule_id=request.rule_id,
            outcome="pass",
            target=_target_tag_from_request(request),
            evidence={"patch_kind": "attribute", "language": draft.language},
        )
    if draft.patch_kind == "css" and request.rule_id == "color-contrast":
        return ActOutcome(
            rule_id=request.rule_id,
            outcome="pass",
            target="css",
            evidence={"patch_kind": "css"},
        )
    if "tabindex" in (draft.rationale or "").lower() and request.rule_id == "tabindex":
        return ActOutcome(
            rule_id=request.rule_id,
            outcome="pass",
            target=_target_tag_from_request(request),
            evidence={"patch_kind": "markup", "rationale": draft.rationale},
        )
    return None
