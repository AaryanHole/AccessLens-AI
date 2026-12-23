"""Synthetic-fixture evaluation for the complementary deterministic checks.

This module runs the two new DOM checks against the self-contained fixture set
and reports per-rule results with evidence. It does not touch the frozen v1/v2
dataset or the axe benchmark scoring, and it does not contact any live site.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_BACKEND = _PROJECT_ROOT / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from app.scanner.deterministic import (  # noqa: E402
    aria_reference_target_missing_to_findings,
    find_aria_reference_target_missing,
    find_focusable_inside_hidden,
    focusable_inside_hidden_to_findings,
    parse_dom_tree,
    triage_findings,
)

FIXTURE_PATH = _BACKEND / "app" / "scanner" / "deterministic_fixtures.html"

#: Expected outcomes written from the fixture markup, not from tool output.
EXPECTED_FOCUSABLE_POSITIVES = frozenset(
    {
        "focusable-inside-aria-hidden",
        "focusable-inside-display-none",
        "focusable-inside-visibility-hidden",
        "focusable-inside-hidden-attr",
        "focusable-inside-nested-hidden",
    }
)
EXPECTED_FOCUSABLE_NEGATIVES = frozenset(
    {
        "focusable-visible",
        "focusable-inside-aria-hidden-false",
        "focusable-inside-aria-hidden-empty",
        "focusable-outside-hidden",
    }
)
EXPECTED_ARIA_CONFIRMED = frozenset(
    {
        ("ref-host", "aria-labelledby", "missing-labelledby"),
        ("ref-input-missing", "aria-describedby", "missing-describedby"),
        ("ref-button-missing", "aria-controls", "missing-controls"),
        ("ref-host-multi", "aria-labelledby", "missing-one"),
        ("ref-host-multi", "aria-labelledby", "missing-two"),
        ("ref-host-hidden-present", "aria-labelledby", "present-but-hidden"),
    }
)
EXPECTED_ARIA_LOW_CONFIDENCE = frozenset({("ref-empty", "aria-labelledby", "")})
EXPECTED_ARIA_NEGATIVES = frozenset({"label-host", "no-ref"})


def _selector_id(selector: str) -> str:
    return selector[1:] if selector.startswith("#") else selector


def evaluate_deterministic_fixtures(fixture_path: Path | None = None) -> dict[str, Any]:
    """Run both deterministic checks on the synthetic fixtures and score them."""
    path = fixture_path or FIXTURE_PATH
    html = path.read_text(encoding="utf-8")
    tree = parse_dom_tree(html)

    focusable_evidence = find_focusable_inside_hidden(html, tree)
    aria_evidence = find_aria_reference_target_missing(html, tree)

    focusable_findings = focusable_inside_hidden_to_findings(focusable_evidence)
    aria_findings = aria_reference_target_missing_to_findings(aria_evidence)
    all_findings = focusable_findings + aria_findings
    clusters = triage_findings(all_findings)

    def _fixture_metrics(tp: int, fp: int, fn: int, tn: int) -> dict[str, Any]:
        precision = tp / (tp + fp) if (tp + fp) else None
        recall = tp / (tp + fn) if (tp + fn) else None
        if precision is None or recall is None:
            f1 = None
        elif precision + recall == 0:
            f1 = 0.0
        else:
            f1 = 2 * precision * recall / (precision + recall)
        return {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "tn": tn,
            "precision": precision,
            "recall": recall,
            "f1": f1,
        }

    focusable_ids = {_selector_id(item["selector"]) for item in focusable_evidence}
    focusable_true_positives = sorted(focusable_ids & EXPECTED_FOCUSABLE_POSITIVES)
    focusable_false_positives = sorted(focusable_ids & EXPECTED_FOCUSABLE_NEGATIVES)
    focusable_false_negatives = sorted(
        EXPECTED_FOCUSABLE_POSITIVES - focusable_ids
    )
    focusable_unexpected = sorted(
        focusable_ids
        - EXPECTED_FOCUSABLE_POSITIVES
        - EXPECTED_FOCUSABLE_NEGATIVES
    )
    focusable_tn = len(EXPECTED_FOCUSABLE_NEGATIVES) - len(focusable_false_positives)

    aria_confirmed = {
        (
            _selector_id(item["selector"]),
            item["attribute"],
            item["missing_target_id"],
        )
        for item in aria_evidence
        if item.get("confidence") in {"high", "medium"}
    }
    aria_low = {
        (
            _selector_id(item["selector"]),
            item["attribute"],
            item["missing_target_id"],
        )
        for item in aria_evidence
        if item.get("confidence") == "low"
    }
    aria_all_ids = {_selector_id(item["selector"]) for item in aria_evidence}
    aria_false_positives = sorted(aria_all_ids & EXPECTED_ARIA_NEGATIVES)
    aria_false_negatives = sorted(EXPECTED_ARIA_CONFIRMED - aria_confirmed)
    aria_missed_low = sorted(EXPECTED_ARIA_LOW_CONFIDENCE - aria_low)
    aria_tn = len(EXPECTED_ARIA_NEGATIVES) - len(aria_false_positives)

    by_rule = {
        "focusable-inside-hidden": {
            "present": bool(focusable_evidence),
            "expected_positives": len(EXPECTED_FOCUSABLE_POSITIVES),
            "detected_true_positives": len(focusable_true_positives),
            "false_positives": focusable_false_positives,
            "false_negatives": focusable_false_negatives,
            "unexpected": focusable_unexpected,
            "confirmed_findings": sum(
                1 for f in focusable_findings if f.confirmed_failure
            ),
            "manual_review_findings": sum(
                1 for f in focusable_findings if f.manual_review_required
            ),
            "findings": focusable_evidence,
            "confidence_tiers": sorted({f.confidence for f in focusable_findings}),
            "manual_review_count": sum(
                1 for f in focusable_findings if f.manual_review_required
            ),
            "evidence_bearing": all(bool(f.dom_evidence) for f in focusable_findings),
            "metrics": _fixture_metrics(
                len(focusable_true_positives),
                len(focusable_false_positives),
                len(focusable_false_negatives),
                focusable_tn,
            ),
        },
        "aria-reference-target-exists": {
            "present": bool(aria_evidence),
            "expected_confirmed_positives": len(EXPECTED_ARIA_CONFIRMED),
            "detected_confirmed_true_positives": len(aria_confirmed),
            "low_confidence_unresolved": sorted(
                {"selector": item[0], "attribute": item[1], "target_id": item[2]}
                for item in aria_low
            ),
            "manual_review_count": sum(
                1 for f in aria_findings if f.manual_review_required
            ),
            "false_positives": aria_false_positives,
            "false_negatives": sorted(
                {"selector": item[0], "attribute": item[1], "target_id": item[2]}
                for item in aria_false_negatives
            ),
            "missed_low_confidence": len(aria_missed_low),
            "confirmed_findings": sum(
                1 for f in aria_findings if f.confirmed_failure
            ),
            "manual_review_findings": sum(
                1 for f in aria_findings if f.manual_review_required
            ),
            "findings": aria_evidence,
            "confidence_tiers": sorted({f.confidence for f in aria_findings}),
            "evidence_bearing": all(bool(f.dom_evidence) for f in aria_findings),
            "metrics": _fixture_metrics(
                len(aria_confirmed),
                len(aria_false_positives),
                len(aria_false_negatives),
                aria_tn,
            ),
        },
    }

    return {
        "fixture": str(path.relative_to(_PROJECT_ROOT)).replace("\\", "/"),
        "note": (
            "Synthetic fixtures for the complementary deterministic checks. "
            "These are not part of the frozen v1/v2 benchmark ground truth."
        ),
        "rules": by_rule,
        "total_findings": len(all_findings),
        "triage_clusters": len(clusters),
        "manual_review_required": sum(
            1 for cluster in clusters if cluster.manual_review_required
        ),
        "all_evidence_bearing": all(bool(f.dom_evidence) for f in all_findings),
    }


def main() -> None:
    result = evaluate_deterministic_fixtures()
    out = _PROJECT_ROOT / "benchmark" / "reports" / "deterministic-fixtures.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
