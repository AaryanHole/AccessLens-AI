"""Phase 5A tests: two-reviewer blinded human semantic review scoring and reports.

Synthetic rows are only used in memory or temporary files to test the scorer.
They are never written as completed reviews for the project.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from benchmark import semantic_review as sr

ROOT = Path(__file__).resolve().parents[2]
REVIEW_DIR = ROOT / "benchmark" / "human_semantic_review"
REPORTS = ROOT / "benchmark" / "reports"
PACKET_PATH = REVIEW_DIR / "blinded_packet.json"


def _row(item_id: str, reviewer: str, decision: str = "accept", **overrides: str) -> dict[str, str]:
    row = {
        "item_id": item_id,
        "reviewer_id": reviewer,
        "usefulness": "pass",
        "accessible_name_quality": "pass",
        "preservation": "pass",
        "aria_correctness": "pass",
        "regression_risk": "none",
        "overall_decision": decision,
        "comments": "",
    }
    row.update(overrides)
    return row


def _small_packet(count: int = 2) -> dict:
    return {
        "packet_version": 1,
        "items": [
            {
                "item_id": f"HSR-{index:03d}",
                "rule_id": "button-name",
                "node": f"node-{index}",
                "case_id": f"case-{index}",
                "fixture_file": "fixture.html",
                "before_snippet": "<button></button>",
                "patch_kind": "markup",
                "patch_code": "<button aria-label='Save'>Save</button>",
                "rationale": "Adds label",
            }
            for index in range(1, count + 1)
        ],
    }


def test_phase5a_packet_has_cleaned_fixture_names_and_no_pipeline_identity():
    packet = json.loads(PACKET_PATH.read_text(encoding="utf-8"))
    assert packet["items"]
    for item in packet["items"]:
        assert set(item) <= {
            "item_id", "rule_id", "node", "case_id", "fixture_file",
            "before_snippet", "patch_kind", "patch_code", "rationale",
        }
        assert "pipeline" not in item
        assert "source" not in item
        assert "semantic_acceptability" not in item
        fixture = item.get("fixture_file") or ""
        assert "/" not in fixture and "\\" not in fixture
        assert "phase4_eval_fixtures" not in fixture
    serialized = json.dumps(packet).lower()
    for leaked in ("phase3c", "context_aware", "phase4_eval_fixtures", "reports/phase4"):
        assert leaked not in serialized


def test_phase5a_two_reviewer_scoring_and_cohens_kappa():
    packet = _small_packet(4)
    rows = [
        _row("HSR-001", "reviewer-a", "accept"),
        _row("HSR-001", "reviewer-b", "accept"),
        _row("HSR-002", "reviewer-a", "accept"),
        _row("HSR-002", "reviewer-b", "reject", usefulness="fail"),
        _row("HSR-003", "reviewer-a", "reject"),
        _row("HSR-003", "reviewer-b", "reject"),
        _row("HSR-004", "reviewer-a", "accept"),
        _row("HSR-004", "reviewer-b", "reject"),
    ]
    scored = sr.score_reviews(packet, rows)
    assert scored["status"] == "complete_reviews_pending_adjudication"
    assert scored["reviewers"] == ["reviewer-a", "reviewer-b"]
    assert scored["reviewer_count"] == 2
    assert scored["completed_review_rows"] == 8
    assert scored["paired_items"] == 4
    assert scored["overall_agreement"] == {"agree": 2, "total": 4, "rate": 0.5}
    # Binary accept vs not-accept: A=(1,1,0,1), B=(1,0,0,0).
    # p_o=0.5, p_A=0.75, p_B=0.25, p_e=0.375, kappa=(0.5-0.375)/(1-0.375)=0.2.
    assert scored["cohens_kappa_accept_vs_not_accept"] == pytest.approx(0.2)
    assert scored["items_missing_second_review"] == []
    assert len(scored["overall_decision_disagreements"]) == 2
    assert len(scored["disagreements_requiring_adjudication"]) == 2
    assert any(d["dimension"] == "usefulness" for d in scored["dimension_disagreements"])
    assert scored["unadjudicated_disagreements"] == ["HSR-002", "HSR-004"]
    assert scored["adjudication_status"] == "pending"
    assert scored["validation_errors"] == []
    assert "no human semantic validation is claimed" in scored["note"].lower()


def test_phase5a_rejects_missing_duplicate_and_extra_reviewers():
    packet = _small_packet(2)
    # One missing second review.
    incomplete = [_row("HSR-001", "A"), _row("HSR-002", "A"), _row("HSR-002", "B")]
    scored = sr.score_reviews(packet, incomplete)
    assert scored["status"] == "incomplete_reviews"
    assert scored["paired_items"] == 1
    assert scored["items_missing_second_review"] == ["HSR-001"]
    # Duplicate row from the same reviewer for one item.
    duplicate = [_row("HSR-001", "A"), _row("HSR-001", "A"), _row("HSR-001", "B"), _row("HSR-002", "B")]
    scored = sr.score_reviews(packet, duplicate)
    assert any("duplicate review row" in error for error in scored["validation_errors"])
    # Three reviewers must not be accepted as a valid two-reviewer result.
    three = [_row("HSR-001", "A"), _row("HSR-001", "B"), _row("HSR-001", "C")]
    scored = sr.score_reviews(packet, three)
    assert any("expected two independent reviewers" in error for error in scored["validation_errors"])
    assert scored["status"] == "invalid_reviews"


def test_phase5a_adjudication_is_validated_and_separate_from_disagreements():
    packet = _small_packet(2)
    rows = [
        _row("HSR-001", "A", "accept"),
        _row("HSR-001", "B", "reject", preservation="fail"),
        _row("HSR-002", "A", "accept"),
        _row("HSR-002", "B", "accept"),
    ]
    bad_adj = [{"item_id": "HSR-002", "final_decision": "accept", "rationale": "No conflict", "adjudicator_id": "C"}]
    scored = sr.score_reviews(packet, rows, adjudication_rows=bad_adj)
    assert any("no recorded disagreement" in error for error in scored["validation_errors"])
    assert scored["status"] == "invalid_reviews"

    good_adj = [
        {
            "item_id": "HSR-001",
            "reviewer_a_decision": "accept",
            "reviewer_b_decision": "reject",
            "agreement": "no",
            "final_decision": "needs_changes",
            "rationale": "Label needs safer wording.",
            "adjudicator_id": "lead",
        }
    ]
    scored = sr.score_reviews(packet, rows, adjudication_rows=good_adj)
    assert scored["status"] == "complete_adjudicated"
    assert scored["adjudication_status"] == "complete"
    assert scored["unadjudicated_disagreements"] == []
    assert len(scored["disagreements_requiring_adjudication"]) == 1
    assert len(scored["adjudications"]) == 1
    assert scored["adjudications"][0]["final_decision"] == "needs_changes"


def test_phase5a_report_is_reproducible_and_claims_nothing_when_pending():
    packet = _small_packet(1)
    scoring = sr.score_reviews(packet, [])
    report = sr.build_human_review_report(packet, scoring)
    assert report["status"] == "pending_no_completed_reviews"
    assert report["human_validation_complete"] is False
    assert report["completed_review_rows"] == 0
    assert report["reviewers"] == []
    assert report["automated_semantics_included"] is False
    assert "no human semantic validation is claimed" in report["human_validation_note"].lower()
    first_json = json.dumps(report, sort_keys=True)
    second_json = json.dumps(sr.build_human_review_report(packet, scoring), sort_keys=True)
    assert first_json == second_json
    first_md = sr.render_human_review_markdown(report)
    second_md = sr.render_human_review_markdown(report)
    assert first_md == second_md
    assert "No completed reviews are invented" in first_md
    assert "Human validation complete: no" in first_md


def test_phase5a_cli_scores_two_files_in_temp_dir(tmp_path: Path):
    packet_path = tmp_path / "packet.json"
    packet = _small_packet(1)
    packet_path.write_text(json.dumps(packet), encoding="utf-8")
    rows = [
        _row("HSR-001", "reviewer-a", "accept"),
        _row("HSR-001", "reviewer-b", "accept"),
    ]
    files = []
    for reviewer, subset in (("a", rows[:1]), ("b", rows[1:])):
        path = tmp_path / f"reviewer_{reviewer}.csv"
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=sr.FORM_COLUMNS)
            writer.writeheader()
            writer.writerows(subset)
        files.append(path)
    report_json = tmp_path / "report.json"
    report_md = tmp_path / "report.md"
    import sys

    old_argv = sys.argv
    try:
        sys.argv = [
            "semantic_review.py", "--score", str(files[0]), str(files[1]),
            "--packet", str(packet_path), "--report", str(report_json), "--markdown", str(report_md),
        ]
        assert sr.main() == 0
    finally:
        sys.argv = old_argv
    report = json.loads(report_json.read_text(encoding="utf-8"))
    assert report["status"] == "complete_paired_reviews"
    assert report["human_validation_complete"] is True
    assert report["completed_review_rows"] == 2
    assert report["paired_items"] == 1
    assert report["cohens_kappa_accept_vs_not_accept"] is None
    assert len(report["review_inputs"]["reviewer_files"]) == 2
    assert report_md.is_file()
    # The real pending report still exists and claims no human validation.
    pending = json.loads((REPORTS / "phase5a-human-semantic-review-report.json").read_text(encoding="utf-8"))
    assert pending["status"] == "pending_no_completed_reviews"
    assert pending["completed_review_rows"] == 0
    assert pending["human_validation_complete"] is False
