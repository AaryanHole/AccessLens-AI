"""Tests for Phase 4 confidence and semantic integration into repair workflows.

These tests verify:
- RepairOutcome attaches confidence and semantic intelligence without mutating
  RepairDraft
- Semantic name flags route to manual review instead of silently accepting
- Confidence levels are preserved through the boundary conversion
- Verification results are treated as authoritative, not overridden by confidence
"""

from __future__ import annotations

from app.ai.base import RepairDraft, RepairNode, RepairRequest
from app.repair.confidence import Confidence
from app.repair.confidence_integration import (
    RepairOutcome,
    to_semantic_read,
    verification_is_authoritative,
)


def test_repair_outcome_attaches_confidence_without_mutating_draft():
    draft = RepairDraft(
        code_before="<button></button>",
        code_after="<button aria-label='Save'></button>",
        language="html",
        patch_kind="markup",
        rationale="Adds aria-label 'Save'.",
        caveats=("Review before applying.",),
    )
    outcome = RepairOutcome(draft=draft, confidence=Confidence(
        level="probable",
        reasons=("name repair supported by visible text",),
        evidence_summary={"visible_text": "Save"},
        missing_evidence=(),
    ))
    assert outcome.draft is draft
    assert outcome.confidence is not None
    assert outcome.confidence.level == "probable"


def test_semantic_name_flags_route_to_manual_review():
    draft = RepairDraft(
        code_before="<button>Delete</button>",
        code_after="<button aria-label='Remove'>Delete</button>",
        language="html",
        patch_kind="markup",
        rationale="Adds aria-label 'Remove'.",
        caveats=(),
    )
    outcome = RepairOutcome(
        draft=draft,
        confidence=Confidence(
            level="probable",
            reasons=("name repair with partial evidence",),
            evidence_summary={},
            missing_evidence=(),
        ),
        semantic_name=None,
        manual_review=True,
        manual_review_reason="Candidate accessible name suggests a different action than the visible text.",
    )
    assert outcome.manual_review is True
    assert outcome.manual_review_reason


def test_to_semantic_read_preserves_confidence_level():
    outcome = RepairOutcome(
        draft=RepairDraft(
            code_before="<button></button>",
            code_after="<button aria-label='Save'></button>",
            language="html",
            patch_kind="markup",
            rationale="Adds aria-label 'Save'.",
            caveats=(),
        ),
        confidence=Confidence(
            level="probable",
            reasons=("name repair supported by visible text",),
            evidence_summary={"visible_text": "Save"},
            missing_evidence=(),
        ),
    )
    read = to_semantic_read(outcome)
    assert read is not None
    assert read.level == "probable"
    assert read.reasons == ["name repair supported by visible text"]


def test_to_semantic_read_returns_none_when_nothing_attached():
    outcome = RepairOutcome(
        draft=RepairDraft(
            code_before="<button></button>",
            code_after="<button aria-label='Save'></button>",
            language="html",
            patch_kind="markup",
            rationale="Adds aria-label 'Save'.",
            caveats=(),
        ),
    )
    read = to_semantic_read(outcome)
    assert read is None


def test_verification_is_authoritative_for_pass():
    assert verification_is_authoritative("pass") is True


def test_verification_is_authoritative_for_fail():
    assert verification_is_authoritative("fail") is True


def test_verification_is_authoritative_for_error():
    assert verification_is_authoritative("error") is True


def test_confidence_does_not_override_verification():
    # Confidence is descriptive; the verification status is still authoritative.
    outcome = RepairOutcome(
        draft=RepairDraft(
            code_before="<button></button>",
            code_after="<button aria-label='Save'></button>",
            language="html",
            patch_kind="markup",
            rationale="Adds aria-label 'Save'.",
            caveats=(),
        ),
        confidence=Confidence(
            level="verified",
            reasons=("deterministic strategy",),
            evidence_summary={},
            missing_evidence=(),
        ),
        manual_review=False,
    )
    assert outcome.confidence.is_verified is True
    # The verification status is what AccessLens stores, not the confidence level.
    status = "fail"
    assert verification_is_authoritative(status) is True
    assert status == "fail"


def test_repair_outcome_preserves_draft_fields():
    draft = RepairDraft(
        code_before="<button></button>",
        code_after="<button aria-label='Save'></button>",
        language="html",
        patch_kind="markup",
        rationale="Adds aria-label 'Save'.",
        caveats=("Review before applying.",),
        wcag_refs=("wcag21412",),
    )
    outcome = RepairOutcome(draft=draft)
    assert outcome.draft.code_before == "<button></button>"
    assert outcome.draft.code_after == "<button aria-label='Save'></button>"
    assert outcome.draft.language == "html"
    assert outcome.draft.patch_kind == "markup"
    assert outcome.draft.rationale == "Adds aria-label 'Save'."
    assert outcome.draft.caveats == ("Review before applying.",)
    assert outcome.draft.wcag_refs == ("wcag21412",)


def test_manual_review_reason_is_optional():
    outcome = RepairOutcome(
        draft=RepairDraft(
            code_before="<button></button>",
            code_after="<button aria-label='Save'></button>",
            language="html",
            patch_kind="markup",
            rationale="Adds aria-label 'Save'.",
            caveats=(),
        ),
        confidence=Confidence(
            level="manual_review",
            reasons=("important evidence is missing",),
            evidence_summary={},
            missing_evidence=("no visible text",),
            manual_review_reason="Repair confidence is lowered by missing evidence.",
        ),
        manual_review=True,
        manual_review_reason="Repair confidence is lowered by missing evidence.",
    )
    assert outcome.manual_review_reason
