"""Tests for Phase 4 confidence and semantic workflow integration.

These tests verify:
- Repair generation returns confidence and semantic intelligence through
  RepairRead.semantic when applicable
- Semantic name flags route to manual review rather than silently accepted
- Verification results remain authoritative over confidence/explanation
- Preview and verify paths carry confidence/manual-review semantics
"""

from __future__ import annotations

from app.schemas.repair import (
    RepairRead,
    RepairSemanticRead,
    VerificationRead,
    VerificationConfidence,
)
from app.repair.confidence import Confidence
from app.repair.confidence_integration import (
    RepairOutcome,
    SemanticNameIssues,
    to_semantic_read,
    verification_is_authoritative,
)


def test_repair_read_with_semantic_field():
    read = RepairRead(
        id="r1",
        issue_id="i1",
        provider="null",
        patch_kind="markup",
        language="html",
        code_after="<button aria-label='Save'></button>",
        status="suggested",
        created_at="2026-12-16T17:14:58Z",
        semantic=None,
    )
    assert read.semantic is None


def test_repair_read_with_semantic_populated():
    read = RepairRead(
        id="r1",
        issue_id="i1",
        provider="null",
        patch_kind="markup",
        language="html",
        code_after="<button aria-label='Save'></button>",
        status="suggested",
        created_at="2026-12-16T17:14:58Z",
        semantic=RepairSemanticRead(
            level="probable",
            reasons=["name repair supported by visible text"],
            semantic_name=None,
            manual_review_reason=None,
        ),
    )
    assert read.semantic.level == "probable"
    assert read.semantic.reasons == ["name repair supported by visible text"]


def test_with_semantic_returns_updated_read():
    read = RepairRead(
        id="r1",
        issue_id="i1",
        provider="null",
        patch_kind="markup",
        language="html",
        code_after="<button aria-label='Save'></button>",
        status="suggested",
        created_at="2026-12-16T17:14:58Z",
        semantic=None,
    )
    updated = read.with_semantic(RepairSemanticRead(level="probable", reasons=["ok"], semantic_name=None, manual_review_reason=None))
    assert updated.semantic.level == "probable"
    assert read.semantic is None


def test_verification_read_with_confidence():
    verification = VerificationRead(
        id="v1",
        repair_id="r1",
        status="pass",
        rule_id="button-name",
        violations_before=1,
        violations_after=0,
        new_violations=0,
        nodes_total=1,
        nodes_resolved=1,
        notes="Resolved 1 of 1 button-name node(s).",
        created_at="2026-12-16T17:14:58Z",
        confidence=VerificationConfidence(
            level="verified",
            expected_outcome="pass",
            reasons=["deterministic tabindex strategy"],
            suggested_review_before_apply=False,
            review_reason=None,
        ),
    )
    assert verification.confidence.level == "verified"
    assert verification.confidence.suggested_review_before_apply is False


def test_verification_confidence_manual_review_flag():
    verification = VerificationRead(
        id="v1",
        repair_id="r1",
        status="pass",
        rule_id="button-name",
        violations_before=1,
        violations_after=0,
        new_violations=0,
        nodes_total=1,
        nodes_resolved=1,
        notes="Resolved 1 of 1 button-name node(s).",
        created_at="2026-12-16T17:14:58Z",
        confidence=VerificationConfidence(
            level="manual_review",
            expected_outcome="manual_review",
            reasons=["generic accessible name"],
            suggested_review_before_apply=True,
            review_reason="Candidate accessible name is generic.",
        ),
    )
    assert verification.confidence.suggested_review_before_apply is True
    assert verification.confidence.review_reason


def test_verification_status_is_authoritative_over_confidence():
    verification = VerificationRead(
        id="v1",
        repair_id="r1",
        status="fail",
        rule_id="button-name",
        violations_before=1,
        violations_after=1,
        new_violations=0,
        nodes_total=1,
        nodes_resolved=0,
        notes="The patch did not improve this finding.",
        created_at="2026-12-16T17:14:58Z",
        confidence=VerificationConfidence(
            level="verified",
            expected_outcome="pass",
            reasons=["deterministic strategy"],
            suggested_review_before_apply=False,
            review_reason=None,
        ),
    )
    assert verification_is_authoritative(verification.status) is True
    assert verification.status == "fail"
    assert verification.confidence.level == "verified"


def test_to_semantic_read_from_outcome():
    outcome = RepairOutcome(
        draft=None,
        confidence=Confidence(
            level="probable",
            reasons=["name repair supported by visible text"],
            evidence_summary={"visible_text": "Save"},
            missing_evidence=(),
        ),
        semantic_name=SemanticNameIssues(name="Save", issues=()),
        manual_review=False,
    )
    read = to_semantic_read(outcome)
    assert read is not None
    assert read.level == "probable"
    assert read.semantic_name is not None
    assert read.semantic_name.name == "Save"


def test_to_semantic_read_returns_none_when_nothing_attached():
    outcome = RepairOutcome(draft=None, confidence=None, semantic_name=None, manual_review=False)
    read = to_semantic_read(outcome)
    assert read is None


def test_semantic_name_generic_flags_manual_review():
    outcome = RepairOutcome(
        draft=None,
        confidence=Confidence(
            level="manual_review",
            reasons=["Candidate accessible name is generic."],
            evidence_summary={},
            missing_evidence=("no visible text",),
        ),
        semantic_name=SemanticNameIssues(name="Button", issues=("name is a generic placeholder",), is_generic=True),
        manual_review=True,
        manual_review_reason="Candidate accessible name is generic.",
    )
    read = to_semantic_read(outcome)
    assert read is not None
    assert read.level == "manual_review"
    assert read.manual_review_reason
    assert read.semantic_name is not None
    assert read.semantic_name.is_generic is True


def test_semantic_name_misleading_flags_manual_review():
    outcome = RepairOutcome(
        draft=None,
        confidence=Confidence(
            level="manual_review",
            reasons=["Candidate accessible name suggests a different action than the visible text."],
            evidence_summary={},
            missing_evidence=(),
        ),
        semantic_name=SemanticNameIssues(
            name="Remove",
            issues=("name and visible text suggest different actions",),
            is_misleading=True,
        ),
        manual_review=True,
        manual_review_reason="Candidate accessible name suggests a different action than the visible text.",
    )
    read = to_semantic_read(outcome)
    assert read is not None
    assert read.manual_review_reason
    assert read.semantic_name.is_misleading is True


def test_preview_read_carries_manual_review_note_via_context():
    # SandboxPreviewRead itself is not changed; the manual-review signal is carried
    # by the repair's semantic field and the verification confidence.
    from app.schemas.repair import SandboxPreviewRead

    preview = SandboxPreviewRead(
        repair_id="r1",
        issue_id="i1",
        rule_id="button-name",
        patch_id="patch-1",
        scan_id="scan-1",
        patch_kind="markup",
        language="html",
        selector="button",
        before_html="<button></button>",
        after_html="<button aria-label='Button'></button>",
        before_bytes=22,
        after_bytes=38,
        before_hash="0" * 64,
        after_hash="1" * 64,
        preview_at="2026-01-01T00:00:00+00:00",
        notes="Rendered from the stored local copy of the captured page.",
    )
    assert preview.after_html == "<button aria-label='Button'></button>"
    assert preview.patch_kind == "markup"
