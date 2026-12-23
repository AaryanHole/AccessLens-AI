"""Tests for Phase 4 evidence-based confidence and semantic repair intelligence.

These tests verify:
- Confidence levels distinguish verified, probable, and manual_review
- Confidence reasons are explicit and evidence-based
- Semantic name quality detects generic, duplicated, misleading, and
  contextually incorrect names without guessing
- Manual review routing happens on insufficient evidence
- ACT outcomes map conservatively into confidence
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.repair.act_rules import ActOutcome
from app.repair.confidence import (
    CONFIDENCE_MANUAL_REVIEW,
    CONFIDENCE_PROBABLE,
    CONFIDENCE_VERIFIED,
    Confidence,
    SemanticNameIssues,
    assess_semantic_name,
    confidence_from_act_outcome,
    confidence_from_selection_and_context,
)


def test_confidence_level_constants_are_distinct():
    assert CONFIDENCE_VERIFIED == "verified"
    assert CONFIDENCE_PROBABLE == "probable"
    assert CONFIDENCE_MANUAL_REVIEW == "manual_review"
    assert {CONFIDENCE_VERIFIED, CONFIDENCE_PROBABLE, CONFIDENCE_MANUAL_REVIEW} == {
        "verified",
        "probable",
        "manual_review",
    }


def test_confidence_has_explicit_reasons():
    confidence = Confidence(
        level="probable",
        reasons=("name repair supported by visible text",),
        evidence_summary={"visible_text": "Save"},
        missing_evidence=(),
    )
    assert confidence.reasons
    assert len(confidence.reasons) >= 1
    assert confidence.evidence_summary == {"visible_text": "Save"}


def test_confidence_manual_review_has_reason():
    confidence = Confidence(
        level="manual_review",
        reasons=("important evidence is missing",),
        evidence_summary={},
        missing_evidence=("no visible text",),
        manual_review_reason="Repair confidence is lowered by missing evidence.",
    )
    assert confidence.is_manual_review is True
    assert confidence.manual_review_reason


def test_deterministic_rules_get_verified_confidence_with_evidence():
    @dataclass(frozen=True, slots=True)
    class FakeSelection:
        strategy_name: str
        safety_notes: tuple[str, ...] = ()
        missing_evidence: tuple[str, ...] = ()
        evidence_summary: dict = field(default_factory=dict)

    @dataclass(frozen=True, slots=True)
    class FakeTarget:
        tag: str = "html"

    @dataclass(frozen=True, slots=True)
    class FakeEnriched:
        target: FakeTarget = FakeTarget()

    @dataclass(frozen=True, slots=True)
    class FakeContext:
        enriched: FakeEnriched = FakeEnriched()

    selection = FakeSelection(strategy_name="remove_positive_tabindex", evidence_summary={"tabindex_value": "3"})
    context = FakeContext()
    confidence = confidence_from_selection_and_context("tabindex", object(), selection, context)
    assert confidence.level == CONFIDENCE_VERIFIED


def test_missing_visible_text_lowers_confidence():
    @dataclass(frozen=True, slots=True)
    class FakeSelection:
        strategy_name: str
        safety_notes: tuple[str, ...] = ()
        missing_evidence: tuple[str, ...] = ("no visible text",)
        evidence_summary: dict = field(default_factory=dict)

    @dataclass(frozen=True, slots=True)
    class FakeTarget:
        tag: str = "button"

    @dataclass(frozen=True, slots=True)
    class FakeEnriched:
        target: FakeTarget = FakeTarget()

    @dataclass(frozen=True, slots=True)
    class FakeContext:
        enriched: FakeEnriched = FakeEnriched()

    selection = FakeSelection(strategy_name="visible_text_name")
    context = FakeContext()
    confidence = confidence_from_selection_and_context("button-name", object(), selection, context)
    assert confidence.is_manual_review is True
    assert confidence.manual_review_reason is not None


def test_generic_name_is_detected():
    issues = assess_semantic_name("Button", rule_id="button-name", element_tag="button")
    assert issues.is_generic is True
    assert issues.has_issues is True


def test_duplicated_name_is_detected():
    issues = assess_semantic_name(
        "Delete",
        rule_id="label-content-name-mismatch",
        element_tag="button",
        visible_text="Delete",
        existing_name="Delete",
    )
    assert issues.is_duplicated is True
    assert issues.has_issues is True


def test_misleading_different_action_words_is_detected():
    issues = assess_semantic_name(
        "Remove",
        rule_id="label-content-name-mismatch",
        element_tag="button",
        visible_text="Delete",
        existing_name="Remove",
    )
    assert issues.is_misleading is True
    assert issues.has_issues is True


def test_contextually_incorrect_name_does_not_match_associated_label():
    issues = assess_semantic_name(
        "Submit",
        rule_id="label",
        element_tag="input",
        visible_text="",
        existing_name="Submit",
        associated_label_text="Search",
        context_text="Search the site",
    )
    assert issues.is_contextually_incorrect is True
    assert issues.has_issues is True


def test_reasonable_name_has_no_issues():
    issues = assess_semantic_name(
        "Save changes",
        rule_id="button-name",
        element_tag="button",
        visible_text="Save changes",
        existing_name="Submit",
    )
    assert issues.has_issues is False


def test_empty_name_is_reported():
    issues = assess_semantic_name("", rule_id="button-name", element_tag="button")
    assert issues.has_issues is True
    assert "empty name" in issues.issues


def test_act_pass_supports_probable_confidence():
    outcome = ActOutcome(
        rule_id="button-name",
        outcome="pass",
        target="btn-1",
        evidence={"visible_text": "Save"},
    )
    confidence = confidence_from_act_outcome(outcome)
    assert confidence.level == CONFIDENCE_PROBABLE
    assert "ACT rule button-name passed" in confidence.reasons[0]


def test_act_incomplete_routes_to_manual_review():
        outcome = ActOutcome(
            rule_id="image-alt",
            outcome="incomplete",
            target="img-1",
            evidence={"status": "insufficient_evidence"},
        )
        confidence = confidence_from_act_outcome(outcome)
        assert confidence.is_manual_review is True
        assert "could not be decided" in confidence.reasons[0]


def test_act_notapplicable_does_not_support_repair():
    outcome = ActOutcome(
        rule_id="button-name",
        outcome="notApplicable",
        target="img-1",
        evidence={},
    )
    confidence = confidence_from_act_outcome(outcome)
    assert confidence.is_manual_review is True
    assert "does not apply" in confidence.reasons[0]


def test_act_fail_routes_to_manual_review():
    outcome = ActOutcome(
        rule_id="tabindex",
        outcome="fail",
        target="btn-tabindex",
        evidence={"violation": True},
    )
    confidence = confidence_from_act_outcome(outcome)
    assert confidence.is_manual_review is True
    assert "failed" in confidence.reasons[0]


def test_confidence_reasons_stay_whole_strings():
    @dataclass(frozen=True, slots=True)
    class FakeSelection:
        strategy_name: str
        safety_notes: tuple[str, ...] = ()
        missing_evidence: tuple[str, ...] = ()
        evidence_summary: dict = field(default_factory=dict)

    @dataclass(frozen=True, slots=True)
    class FakeTarget:
        tag: str = "img"

    @dataclass(frozen=True, slots=True)
    class FakeEnriched:
        target: FakeTarget = FakeTarget()

    @dataclass(frozen=True, slots=True)
    class FakeContext:
        enriched: FakeEnriched = FakeEnriched()

    context = FakeContext()
    image_confidence = confidence_from_selection_and_context(
        "image-alt",
        object(),
        FakeSelection(strategy_name="empty_alt_decorative"),
        context,
    )
    assert image_confidence.reasons == (
        "empty alt is a safe default but the decorative assumption must be verified",
    )

    name_confidence = confidence_from_selection_and_context(
        "button-name",
        object(),
        FakeSelection(strategy_name="visible_text_name"),
        context,
    )
    assert all(len(reason) > 1 for reason in name_confidence.reasons)
