"""Tests for the Phase 4 independent unseen evaluation set and reports.

These tests verify that the Phase 4 deliverables claimed in the report exist:
- a new independently labelled repair evaluation dataset with hand-authored
  ground truth, separate from the frozen v1/v2 fixtures and interaction fixtures;
- fixtures whose names and content do not duplicate any earlier fixture;
- a four-pipeline comparison report that scores all four pipelines against those
  independent labels with precision, recall, F1, confidence intervals, coverage,
  repeatability and regression data.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BENCHMARK = ROOT / "benchmark"
DATASET_PATH = BENCHMARK / "phase4_eval_dataset.json"
FIXTURE_DIR = BENCHMARK / "phase4_eval_fixtures"
FROZEN_FIXTURE_DIR = BENCHMARK / "fixtures"
INTERACTION_FIXTURE_DIR = BENCHMARK / "interaction_fixtures"
REPORT_PATH = BENCHMARK / "reports" / "phase4-independent-comparison.json"
FROZEN_REPORT_PATH = BENCHMARK / "reports" / "phase4-comparison.json"
PIPELINES = ("original", "context_aware", "phase3c", "phase4")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_dataset() -> dict:
    return json.loads(DATASET_PATH.read_text(encoding="utf-8"))


def test_independent_eval_dataset_has_independent_ground_truth_metadata():
    dataset = _load_dataset()
    assert dataset["version"] >= 2
    assert dataset["fixtures_dir"] == "phase4_eval_fixtures"
    assert dataset["fixtures_dir"] != "fixtures"
    source = dataset["ground_truth_source"].lower()
    assert "hand-authored" in source
    assert "not derived" in source
    assert dataset["review_status"] == "independently-labelled"
    cases = dataset["cases"]
    assert len(cases) >= 15
    checks = [check for case in cases for check in case.get("checks", [])]
    assert len(checks) >= 60
    repairs = [repair for case in cases for repair in case.get("repairs", [])]
    assert len(repairs) >= 11


def test_independent_eval_fixtures_are_unseen_and_files_exist():
    dataset = _load_dataset()
    case_files = [case["file"] for case in dataset["cases"]]
    frozen_hashes = {_sha256(p) for p in FROZEN_FIXTURE_DIR.glob("*.html")}
    frozen_names = {p.name for p in FROZEN_FIXTURE_DIR.glob("*.html")}
    interaction_hashes = {_sha256(p) for p in INTERACTION_FIXTURE_DIR.glob("*.html")}
    interaction_names = {p.name for p in INTERACTION_FIXTURE_DIR.glob("*.html")}

    seen_names: set[str] = set()
    seen_hashes: set[str] = set()
    for name in case_files:
        path = FIXTURE_DIR / name
        assert path.is_file(), f"missing independent fixture {name}"
        assert name not in seen_names, f"duplicate fixture name {name}"
        assert name not in frozen_names
        assert name not in interaction_names
        digest = _sha256(path)
        assert digest not in seen_hashes, f"duplicate fixture content {name}"
        assert digest not in frozen_hashes, f"{name} duplicates a frozen v1 fixture"
        assert digest not in interaction_hashes, f"{name} duplicates an interaction fixture"
        seen_names.add(name)
        seen_hashes.add(digest)


def test_independent_eval_labels_are_complete_and_split_repairs_from_refusals():
    dataset = _load_dataset()
    allowed_semantic = {"acceptable", "acceptable_with_caveat"}
    handling_counts = {"repair": 0, "refusal": 0}
    for case in dataset["cases"]:
        for repair in case.get("repairs", []):
            handling = repair.get("expected_handling")
            assert handling in {"repair", "refusal"}
            handling_counts[handling] += 1
            assert repair.get("review_status") == "independently-labelled"
            assert repair.get("ground_truth_rationale")
            assert repair.get("expected_target") == repair.get("node")
            if handling == "repair":
                assert repair.get("expected_resolved") is True
                assert repair.get("expected_semantic") in allowed_semantic
                assert repair.get("expected_unrelated_preserved") is True
                assert repair.get("expected_new_violations") == 0
            else:
                assert repair.get("expected_resolved") is None
                assert repair.get("expected_semantic") is None
    assert handling_counts["repair"] >= 6
    assert handling_counts["refusal"] >= 2


def test_independent_four_pipeline_report_scores_ground_truth():
    dataset = _load_dataset()
    report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    assert report["dataset"] == "benchmark/phase4_eval_dataset.json"
    assert report["dataset_sha256"] == _sha256(DATASET_PATH)
    assert report["ground_truth_source"] == dataset["ground_truth_source"]
    assert report["fixture_independence"]["independent_unseen"] is True
    assert report["fixture_independence"]["fixture_count"] >= 9
    assert report["settings"]["repeats_per_spec_per_pipeline"] >= 5
    assert len(report["specs"]) >= 11
    assert all(not spec.get("error") for spec in report["specs"])

    ground_truth = report["ground_truth"]
    assert set(ground_truth) == set(PIPELINES)
    for name in PIPELINES:
        pipeline = ground_truth[name]
        assert pipeline["precision"]["ci95"] is not None
        assert pipeline["recall"]["ci95"] is not None
        assert pipeline["f1"] is not None
        assert pipeline["repair_coverage"]["total"] >= 6
        assert pipeline["correct_handling"]["total"] == len(report["specs"])
        assert 0 <= pipeline["correct_refusals"] <= pipeline["expected_refusals"]
        assert 0 <= pipeline["false_repairs_on_refusal_specs"] <= pipeline["expected_refusals"]

    for spec in report["specs"]:
        assert set(spec["pipelines"]) == set(PIPELINES)
        for name in PIPELINES:
            entry = spec["pipelines"][name]
            assert len(entry["generations"]) >= 5
            assert entry["repeatable"] in {True, False}
            if entry["generated"]:
                assert "verification" in entry
                assert "semantic_acceptability" in entry


def test_frozen_v1_comparison_report_remains_present_and_labelled():
    report = json.loads(FROZEN_REPORT_PATH.read_text(encoding="utf-8"))
    assert report["dataset"] == "benchmark/dataset.frozen.v1.json"
    assert report["ground_truth"] is None
    assert set(report["summary"]) == set(PIPELINES)
    assert report["settings"]["repeats_per_spec_per_pipeline"] >= 5
