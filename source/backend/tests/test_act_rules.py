"""Tests for the Phase 4 ACT rule registry.

These tests verify that:
- ACT rules are stored in a structured, queryable form
- Deterministic checks produce the documented pass/fail/incomplete outcomes
- Insufficient evidence is routed to manual review rather than guessed
- The registry does not claim WCAG conformance from partial automated checks
"""

from __future__ import annotations

from app.repair.act_rules import (
    ACT_RULES,
    ActOutcome,
    act_manual_review_cases,
    act_outcome_from_evidence,
    get_act_rule,
)


def test_act_rule_registry_contains_selected_rules():
    expected_ids = {
        "button-name",
        "link-name",
        "label",
        "image-alt",
        "label-content-name-mismatch",
        "tabindex",
        "html-has-lang",
        "aria-dialog-name",
        "form-field-multiple-labels",
        "nested-interactive",
        "aria-allowed-attr",
        "aria-required-attr",
        "color-contrast",
        "region",
    }
    assert set(ACT_RULES) == expected_ids


def test_act_rule_fields_are_structured():
    rule = ACT_RULES["button-name"]
    assert rule.id == "button-name"
    assert rule.name
    assert rule.summary
    assert rule.description
    assert rule.wcag_mapping
    assert rule.automated_outcome == "fail"
    assert rule.incomplete_from_missing_evidence is True
    assert rule.applies_to == ("button",)


def test_act_rule_has_examples_and_references():
    rule = ACT_RULES["label-content-name-mismatch"]
    assert len(rule.examples) >= 1
    assert any("failed" in ex for ex in rule.examples)
    assert rule.references


def test_every_act_rule_has_required_structured_fields():
    required = (
        "id",
        "name",
        "summary",
        "description",
        "guidance",
        "wcag_mapping",
        "applies_to",
        "expectations",
        "examples",
        "references",
    )
    for key, rule in ACT_RULES.items():
        assert rule.id == key
        for field_name in required:
            value = getattr(rule, field_name)
            assert value, f"{key} is missing structured field {field_name}"
        assert all(item.startswith("wcag") for item in rule.wcag_mapping)
        assert all(isinstance(exp, dict) and exp.get("description") for exp in rule.expectations)
        assert all(isinstance(example, dict) for example in rule.examples)
        assert all(str(ref).startswith("https://") for ref in rule.references)


def test_get_act_rule_returns_none_for_unknown_rule():
    assert get_act_rule("no-such-rule") is None


def test_act_outcome_fail_for_deterministic_violation():
    outcome = act_outcome_from_evidence(
        "tabindex",
        "btn-tabindex",
        {"failed": True, "notes": ["tabindex='3' is positive"]},
    )
    assert outcome.rule_id == "tabindex"
    assert outcome.outcome == "fail"
    assert outcome.target == "btn-tabindex"
    assert outcome.manual_review is False


def test_act_outcome_pass_for_deterministic_pass():
    outcome = act_outcome_from_evidence(
        "tabindex",
        "btn-tabindex-zero",
        {"passed": True, "notes": ["tabindex='0' is allowed"]},
    )
    assert outcome.outcome == "pass"
    assert outcome.manual_review is False


def test_act_outcome_incomplete_for_insufficient_evidence():
    outcome = act_outcome_from_evidence(
        "label-content-name-mismatch",
        "btn-mismatch",
        {"status": "insufficient_evidence", "reason": "no visible text"},
    )
    assert outcome.outcome == "incomplete"
    assert outcome.manual_review is True


def test_act_outcome_pass_preserves_target_and_evidence():
    outcome = act_outcome_from_evidence(
        "button-name",
        "img-1",
        {"passed": True},
    )
    assert outcome.outcome == "pass"
    assert outcome.target == "img-1"
    assert outcome.evidence == {"passed": True}


def test_act_outcome_notapplicable_when_rule_does_not_apply():
    outcome = act_outcome_from_evidence(
        "tabindex",
        "btn-1",
        {"status": "notApplicable"},
    )
    assert outcome.outcome == "notApplicable"
    assert outcome.manual_review is False


def test_act_outcome_notapplicable_for_unregistered_rule():
    outcome = act_outcome_from_evidence("not-a-registered-rule", "btn-1", {})
    assert outcome.outcome == "notApplicable"
    assert outcome.manual_review is True


def test_act_outcome_categories_stay_separate():
    passed = act_outcome_from_evidence("tabindex", "btn-1", {"passed": True})
    failed = act_outcome_from_evidence("tabindex", "btn-1", {"failed": True})
    incomplete = act_outcome_from_evidence(
        "tabindex", "btn-1", {"status": "insufficient_evidence"}
    )
    not_applicable = act_outcome_from_evidence(
        "tabindex", "btn-1", {"status": "notApplicable"}
    )
    assert passed.outcome == "pass" and passed.manual_review is False
    assert failed.outcome == "fail" and failed.manual_review is False
    assert incomplete.outcome == "incomplete" and incomplete.manual_review is True
    assert not_applicable.outcome == "notApplicable" and not_applicable.manual_review is False
    assert len({passed.outcome, failed.outcome, incomplete.outcome, not_applicable.outcome}) == 4


def test_act_outcome_manual_review_for_ambiguous_aria_image():
    outcome = act_outcome_from_evidence(
        "image-alt",
        "img-aria-label",
        {"status": "ambiguous", "reason": "role=img with aria-label needs manual review"},
    )
    assert outcome.outcome == "incomplete"
    assert outcome.manual_review is True


def test_manual_review_cases_are_routed_not_claimed():
    manual = act_manual_review_cases()
    ids = {rule.id for rule in manual}
    assert "label-content-name-mismatch" in ids
    assert "image-alt" in ids
    assert "region" in ids


def test_act_outcome_does_not_claim_wcag_conformance():
    # An incomplete outcome must not be reported as a pass.
    outcome = act_outcome_from_evidence(
        "image-alt",
        "img-no-alt",
        {"status": "insufficient_evidence"},
    )
    assert outcome.outcome == "incomplete"
    assert outcome.manual_review is True


def test_act_outcome_preserves_evidence():
    evidence = {"visible_text": "Save", "aria_label": "Submit"}
    outcome = act_outcome_from_evidence(
        "label-content-name-mismatch",
        "btn-1",
        evidence,
    )
    assert outcome.evidence is evidence
