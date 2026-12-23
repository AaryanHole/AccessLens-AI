"""Pure evaluation logic for the independent accuracy benchmark.

Nothing in this module runs a browser or a scanner. It takes the ground truth
from ``dataset.json`` and the observations recorded by ``runner.py``, then
computes:

* detection confusion counts and precision / recall / F1, overall and per rule;
* repeatability across identical scans, overall and per rule;
* repair outcomes (patch generation, target identification, resolution, new
  violations, preservation of unrelated markup, repeatability);
* a comparison against a recorded baseline so an accuracy drop is visible.

Ground truth labels live only in the dataset. A finding is never called a true
positive unless a labelled check says the violation is expected, and an
unlabelled finding is reported separately instead of being guessed into a
false-positive or true-positive bucket.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

RULES_SUPPORTED_OFFLINE = frozenset(
    {
        "image-alt",
        "label",
        "select-name",
        "link-name",
        "button-name",
        "input-button-name",
        "tabindex",
        "color-contrast",
        "label-content-name-mismatch",
        "html-has-lang",
    }
)

EXPECTED_OUTCOMES = ("violation", "pass", "ambiguous")
FINDING_KINDS = ("violation", "incomplete", "manual_review")
_RULE_RE = re.compile(r"^[a-z][a-z0-9-]*$")
RATE_EPSILON = 1e-12


# ---------------------------------------------------------------------------
# Dataset helpers
# ---------------------------------------------------------------------------


def load_dataset(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def ruleset_for(dataset: dict[str, Any], case: dict[str, Any]) -> str:
    return str(case.get("ruleset") or dataset.get("default_ruleset") or "")


def dataset_composition(dataset: dict[str, Any]) -> dict[str, Any]:
    cases = dataset.get("cases") or []
    by_category: dict[str, int] = {}
    by_expected: dict[str, int] = {name: 0 for name in EXPECTED_OUTCOMES}
    by_rule: dict[str, int] = {}
    check_count = 0
    repair_count = 0
    for case in cases:
        category = str(case.get("category") or "uncategorised")
        by_category[category] = by_category.get(category, 0) + 1
        for check in case.get("checks") or []:
            check_count += 1
            expected = str(check.get("expected") or "")
            if expected in by_expected:
                by_expected[expected] += 1
            rule_id = str(check.get("rule_id") or "")
            by_rule[rule_id] = by_rule.get(rule_id, 0) + 1
        repair_count += len(case.get("repairs") or [])
    return {
        "cases": len(cases),
        "checks": check_count,
        "repairs": repair_count,
        "by_category": dict(sorted(by_category.items())),
        "by_expected": by_expected,
        "by_rule": dict(sorted(by_rule.items())),
        "case_ids": [str(case.get("id") or "") for case in cases],
    }


# ---------------------------------------------------------------------------
# Detection scoring
# ---------------------------------------------------------------------------


def _metrics(tp: int, fp: int, fn: int, tn: int) -> dict[str, Any]:
    precision = tp / (tp + fp) if (tp + fp) else None
    recall = tp / (tp + fn) if (tp + fn) else None
    if precision is None or recall is None:
        f1 = None
    elif precision + recall == 0:
        f1 = 0.0
    else:
        f1 = 2 * precision * recall / (precision + recall)
    total = tp + fp + fn + tn
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "checks": total,
        "precision": precision,
        "recall": recall,
        "f1": f1,
    }


def _finding_key(finding: dict[str, Any]) -> tuple[str, str | None, str]:
    return (
        str(finding.get("rule_id") or ""),
        finding.get("node"),
        str(finding.get("kind") or "violation"),
    )


def _is_manual_review(finding: dict[str, Any]) -> bool:
    return bool(finding.get("manual_review_required")) or str(
        finding.get("kind") or ""
    ) == "manual_review"


def _pair_state(
    findings: list[dict[str, Any]], rule_id: str, node: str
) -> str | None:
    """Return 'violation', 'incomplete' or None for one (rule, node) pair."""
    states = {
        str(finding.get("kind") or "violation")
        for finding in findings
        if str(finding.get("rule_id") or "") == rule_id
        and finding.get("node") == node
    }
    if "violation" in states:
        return "violation"
    if "incomplete" in states:
        return "incomplete"
    return None


def _findings_for(
    findings: list[dict[str, Any]], rule_id: str, node: str
) -> list[dict[str, Any]]:
    return [
        finding
        for finding in findings
        if str(finding.get("rule_id") or "") == rule_id and finding.get("node") == node
    ]


def _finding_brief(finding: dict[str, Any]) -> dict[str, Any]:
    return {
        "rule_id": finding.get("rule_id"),
        "node": finding.get("node"),
        "kind": finding.get("kind"),
        "selector": finding.get("selector"),
        "help": finding.get("help"),
        "failure_summary": finding.get("failure_summary"),
        "source": finding.get("source"),
        "confidence": finding.get("confidence"),
        "uncertainty": finding.get("uncertainty"),
        "manual_review_required": bool(finding.get("manual_review_required")),
        "duplicate_of": list(finding.get("duplicate_of") or []),
        "wcag_criterion": finding.get("wcag_criterion"),
    }


def _check_result(expected: str, actual: str | None) -> tuple[str, str | None]:
    """Classify one labelled check. Returns (bucket, explanation)."""
    observed = actual or "pass"
    if expected == "violation":
        if observed == "violation":
            return "tp", None
        if observed == "incomplete":
            return (
                "fn",
                "The rule returned 'incomplete' (needs manual review) instead of a "
                "confirmed violation, so the benchmark does not count it as detected.",
            )
        return "fn", "No violation was reported for this labelled element."
    if expected == "pass":
        if observed == "violation":
            return "fp", "A violation was reported for a compliant element."
        if observed == "incomplete":
            return (
                "tn",
                "The rule returned 'incomplete' (needs manual review). This is not a "
                "confirmed violation, so it is not counted as a false positive.",
            )
        return "tn", None
    # Ambiguous ground truth: excluded from the confusion matrix.
    return "ambiguous", (
        f"Ground truth is ambiguous; the scanner reported it as '{observed}'. "
        "The case is listed for review and excluded from precision and recall."
    )


def _finding_kind_bucket(finding: dict[str, Any]) -> str:
    kind = str(finding.get("kind") or "violation")
    if kind == "manual_review" or finding.get("manual_review_required"):
        return "manual_review"
    return "incomplete" if kind == "incomplete" else "violation"


def _pair_state_full(
    findings: list[dict[str, Any]], rule_id: str, node: str
) -> dict[str, Any]:
    """Return counts of violation / incomplete / manual / pass observations for one
    labelled (rule, node) pair across all findings on that element."""
    v = 0
    i = 0
    m = 0
    for finding in findings:
        if str(finding.get("rule_id") or "") != rule_id or finding.get("node") != node:
            continue
        bucket = _finding_kind_bucket(finding)
        if bucket == "violation":
            v += 1
        elif bucket == "manual_review":
            m += 1
        else:
            i += 1
    return {"violations": v, "incomplete": i, "manual_review": m, "pass": 0}


def _check_result_full(expected: str, obs: dict[str, Any]) -> tuple[str, str | None]:
    """Classify one labelled check using the full observation."""
    manual = int(obs.get("manual_review", 0))
    if expected == "ambiguous":
        return (
            "ambiguous", (
                f"Ground truth is ambiguous; the scanner reported {obs['violations']} violation(s), "
                f"{obs['incomplete']} incomplete(s) and {manual} manual-review finding(s). "
                "The case is excluded from precision and recall."
            ))
    if expected == "violation":
        if obs["violations"] > 0:
            return "tp", None
        if manual > 0:
            return (
                "fn",
                "Only a manual-review finding was recorded; this is not a confirmed violation, "
                "so the benchmark does not count it as detected.",
            )
        if obs["incomplete"] > 0:
            return (
                "fn",
                "The rule returned 'incomplete' (needs manual review) instead of a confirmed "
                "violation, so the benchmark does not count it as detected.",
            )
        return "fn", "No violation was reported for this labelled element."
    # expected == "pass"
    if obs["violations"] > 0:
        return "fp", "A violation was reported for a compliant element."
    if manual > 0 or obs["incomplete"] > 0:
        return (
            "tn",
            "Only a manual-review or incomplete observation was recorded. This is not a "
            "confirmed violation, so it is not counted as a false positive.",
        )
    return "tn", None


def score_detection(
    dataset: dict[str, Any], runs: list[dict[str, Any]]
) -> dict[str, Any]:
    """Score detection observations against the dataset ground truth.

    ``runs`` is a list of ``{case_id, repeat, findings, error, browser}`` records.
    Repeat 1 is used for the confusion matrix; all repeats are used for repeatability.
    """
    cases = {str(case.get("id")): case for case in dataset.get("cases") or []}
    first_by_case: dict[str, dict[str, Any]] = {}
    runs_by_case: dict[str, list[dict[str, Any]]] = {}
    for run in runs:
        case_id = str(run.get("case_id") or "")
        runs_by_case.setdefault(case_id, []).append(run)
        if int(run.get("repeat") or 1) == 1:
            first_by_case[case_id] = run

    counts: dict[str, dict[str, int]] = {}
    case_reports: list[dict[str, Any]] = []
    failed_cases: list[dict[str, Any]] = []
    ambiguous_cases: list[dict[str, Any]] = []
    unlabelled_cases: list[dict[str, Any]] = []
    manual_review_cases: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    def _bucket(rule_id: str) -> dict[str, int]:
        return counts.setdefault(rule_id, {"tp": 0, "fp": 0, "fn": 0, "tn": 0})

    for case_id, case in cases.items():
        run = first_by_case.get(case_id)
        if run is None:
            errors.append({"case_id": case_id, "error": "No run was recorded."})
            continue
        if run.get("error"):
            errors.append({"case_id": case_id, "error": str(run["error"])})
            case_reports.append(
                {"case_id": case_id, "title": case.get("title"), "category": case.get("category"), "error": str(run["error"]), "checks": []}
            )
            failed_cases.append(
                {"case_id": case_id, "reason": "scan_error", "explanation": str(run["error"]), "checks": []}
            )
            continue

        findings = list(run.get("findings") or [])
        labelled_pairs = {
            (str(check.get("rule_id") or ""), str(check.get("node") or ""))
            for check in case.get("checks") or []
        }

        check_reports: list[dict[str, Any]] = []
        mismatches: list[dict[str, Any]] = []
        case_ambiguous: list[dict[str, Any]] = []
        case_outcome_counts: dict[str, dict[str, int]] = {
            "violations": 0, "passes": 0, "incomplete": 0,
            "manual_review": 0, "inapplicable": 0,
        }

        for check in case.get("checks") or []:
            rule_id = str(check.get("rule_id") or "")
            node = str(check.get("node") or "")
            expected = str(check.get("expected") or "")
            obs = _pair_state_full(findings, rule_id, node)
            bucket, explanation = _check_result_full(expected, obs)
            entry: dict[str, Any] = {
                "rule_id": rule_id,
                "node": node,
                "expected": expected,
                "observed": obs,
                "result": bucket,
                "evidence": check.get("evidence") or "",
            }
            if explanation:
                entry["explanation"] = explanation
            observed = _findings_for(findings, rule_id, node)
            if observed:
                entry["observed_findings"] = [_finding_brief(item) for item in observed]
            if bucket in {"tp", "fp", "fn", "tn"}:
                _bucket(rule_id)[bucket] += 1
            check_reports.append(entry)
            if bucket in {"fp", "fn"}:
                mismatches.append(entry)
            if bucket == "ambiguous":
                case_ambiguous.append(entry)
                ambiguous_cases.append(
                    {
                        "case_id": case_id,
                        "rule_id": rule_id,
                        "node": node,
                        "actual": f"violations={obs['violations']}, incomplete={obs['incomplete']}",
                        "explanation": explanation,
                        "evidence": check.get("evidence") or "",
                    }
                )
            # outcome-type tally
            if expected == "ambiguous":
                case_outcome_counts["inapplicable"] += 1
            elif obs["violations"] > 0:
                case_outcome_counts["violations"] += 1
            elif obs["incomplete"] > 0:
                case_outcome_counts["incomplete"] += 1
            elif int(obs.get("manual_review", 0)) > 0:
                case_outcome_counts["manual_review"] += 1
            else:
                case_outcome_counts["passes"] += 1

        unlabelled = []
        case_manual_review = []
        seen_unlabelled: set[tuple[str, str | None, str]] = set()
        seen_manual: set[tuple[str, str | None, str]] = set()
        for finding in findings:
            key = _finding_key(finding)
            if _is_manual_review(finding):
                if key in seen_manual:
                    continue
                seen_manual.add(key)
                case_manual_review.append(_finding_brief(finding))
                continue
            pair = (str(finding.get("rule_id") or ""), finding.get("node"))
            if pair in labelled_pairs:
                continue
            if key in seen_unlabelled:
                continue
            seen_unlabelled.add(key)
            unlabelled.append(_finding_brief(finding))
        if unlabelled:
            unlabelled_cases.append({"case_id": case_id, "findings": unlabelled})
        if case_manual_review:
            manual_review_cases.append(
                {"case_id": case_id, "findings": case_manual_review}
            )

        case_reports.append(
            {
                "case_id": case_id,
                "title": case.get("title"),
                "category": case.get("category"),
                "file": case.get("file"),
                "error": None,
                "checks": check_reports,
                "outcome_counts": case_outcome_counts,
                "unlabelled_findings": unlabelled,
                "manual_review_findings": case_manual_review,
                "mismatched_checks": len(mismatches),
            }
        )
        if mismatches:
            failed_cases.append(
                {
                    "case_id": case_id,
                    "reason": "detection_mismatch",
                    "explanation": (
                        f"{len(mismatches)} labelled check(s) did not match the expected outcome."
                    ),
                    "checks": mismatches,
                }
            )

    # Aggregate metrics.
    overall_counts = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
    per_rule: dict[str, Any] = {}
    for rule_id in sorted(counts):
        rule_counts = counts[rule_id]
        for key in overall_counts:
            overall_counts[key] += rule_counts[key]
        per_rule[rule_id] = _metrics(**rule_counts)

    # Repeatability across identical runs.
    case_repeatability: list[dict[str, Any]] = []
    rule_case_sets: dict[str, dict[str, list[set[str]]]] = {}
    unstable: list[dict[str, Any]] = []
    compared = 0
    repeatable = 0
    for case_id, case in cases.items():
        case_runs = sorted(
            runs_by_case.get(case_id, []), key=lambda item: int(item.get("repeat") or 1)
        )
        if len(case_runs) < 2:
            continue
        compared += 1
        violation_sets: list[set[str]] = []
        incomplete_sets: list[set[str]] = []
        manual_sets: list[set[str]] = []
        browser_differs = any(
            item.get("browser") != case_runs[0].get("browser")
            for item in case_runs[1:]
        )
        had_error = any(item.get("error") for item in case_runs)
        for item in case_runs:
            findings = list(item.get("findings") or [])
            violation_sets.append(
                {
                    f"{finding.get('rule_id')}::{finding.get('node')}"
                    for finding in findings
                    if str(finding.get("kind") or "violation") == "violation"
                }
            )
            incomplete_sets.append(
                {
                    f"{finding.get('rule_id')}::{finding.get('node')}"
                    for finding in findings
                    if _finding_kind_bucket(finding) == "incomplete"
                }
            )
            manual_sets.append(
                {
                    f"{finding.get('rule_id')}::{finding.get('node')}"
                    for finding in findings
                    if _finding_kind_bucket(finding) == "manual_review"
                }
            )
            violation_sets[-1] = {
                f"{finding.get('rule_id')}::{finding.get('node')}"
                for finding in findings
                if _finding_kind_bucket(finding) == "violation"
            }
        stable = (
            not had_error
            and not browser_differs
            and all(item == violation_sets[0] for item in violation_sets)
            and all(item == incomplete_sets[0] for item in incomplete_sets)
            and all(item == manual_sets[0] for item in manual_sets)
        )
        if stable:
            repeatable += 1
        else:
            unstable.append(
                {
                    "case_id": case_id,
                    "reason": "scan error in a repeat" if had_error else "different findings across repeats",
                    "violation_sets": [sorted(item) for item in violation_sets],
                    "incomplete_sets": [sorted(item) for item in incomplete_sets],
                }
            )
        case_repeatability.append({"case_id": case_id, "repeatable": stable, "repeats": len(case_runs)})

        rules_in_case = {
            str(check.get("rule_id") or "") for check in case.get("checks") or []
        } | {
            str(finding.get("rule_id") or "")
            for item in case_runs
            for finding in item.get("findings") or []
        }
        for rule_id in rules_in_case:
            per_repeat = [
                {
                    f"{finding.get('rule_id')}::{finding.get('node')}"
                    for finding in item.get("findings") or []
                    if str(finding.get("rule_id") or "") == rule_id
                    and str(finding.get("kind") or "violation") == "violation"
                }
                for item in case_runs
            ]
            rule_case_sets.setdefault(rule_id, {})[case_id] = per_repeat

    per_rule_repeatability: dict[str, Any] = {}
    for rule_id in sorted(rule_case_sets):
        rule_compared = 0
        rule_stable = 0
        for per_repeat in rule_case_sets[rule_id].values():
            rule_compared += 1
            if all(item == per_repeat[0] for item in per_repeat) and not any(
                item.get("error")
                for item in runs_by_case.get(next(
                    (cid for cid, sets in rule_case_sets[rule_id].items() if sets is per_repeat), ""
                ), [])
            ):
                rule_stable += 1
        per_rule_repeatability[rule_id] = {
            "repeatable_cases": rule_stable,
            "compared_cases": rule_compared,
            "rate": (rule_stable / rule_compared) if rule_compared else None,
        }

    overall_metrics = _metrics(**overall_counts)

    # Macro = mean of per-rule metrics, where each rule contributes one value
    # regardless of how many labelled checks it has. Rules without a defined
    # metric for a given measure are excluded from that measure's average.
    # Micro = one confusion matrix over all labelled checks, then one precision,
    # recall and F1 from that single matrix. These are intentionally different
    # calculations and must not be reported as the same number.
    def _per_rule_values(metric_key: str) -> list[float]:
        values: list[float] = []
        for rule_id in sorted(counts):
            m = per_rule[rule_id].get(metric_key)
            if m is not None:
                values.append(float(m))
        return values

    def _mean(values: list[float]) -> float | None:
        if not values:
            return None
        return sum(values) / len(values)

    macro_metrics = {
        "tp": sum(counts[r]["tp"] for r in counts),
        "fp": sum(counts[r]["fp"] for r in counts),
        "fn": sum(counts[r]["fn"] for r in counts),
        "tn": sum(counts[r]["tn"] for r in counts),
        "checks": sum(counts[r]["tp"] + counts[r]["fp"] + counts[r]["fn"] + counts[r]["tn"] for r in counts),
        "precision": _mean(_per_rule_values("precision")),
        "recall": _mean(_per_rule_values("recall")),
        "f1": _mean(_per_rule_values("f1")),
    }
    macro_metrics["macro_precision"] = _mean(_per_rule_values("precision"))
    macro_metrics["macro_recall"] = _mean(_per_rule_values("recall"))
    macro_metrics["macro_f1"] = _mean(_per_rule_values("f1"))

    micro_metrics = overall_metrics
    micro_metrics["micro_precision"] = overall_metrics.get("precision")
    micro_metrics["micro_recall"] = overall_metrics.get("recall")
    micro_metrics["micro_f1"] = overall_metrics.get("f1")

    # Wilson 95% confidence interval helper
    def _wilson(successes, trials, z=1.96):
        if trials == 0:
            return None
        p = successes / trials
        denom = 1 + z * z / trials
        center = (p + z * z / (2 * trials)) / denom
        half = (z / denom) * (p * (1 - p) / trials + z * z / (4 * trials * trials)) ** 0.5
        return {"proportion": p, "lower": max(0.0, center - half), "upper": min(1.0, center + half)}

    per_rule_ci: dict[str, dict[str, Any]] = {}
    for rule_id in sorted(counts):
        rc = counts[rule_id]
        per_rule_ci[rule_id] = {
            "precision_ci": _wilson(rc.get("tp", 0), rc.get("tp", 0) + rc.get("fp", 0)) if (rc.get("tp", 0) + rc.get("fp", 0)) > 0 else None,
            "recall_ci": _wilson(rc.get("tp", 0), rc.get("tp", 0) + rc.get("fn", 0)) if (rc.get("tp", 0) + rc.get("fn", 0)) > 0 else None,
            "tp": rc.get("tp", 0),
            "fp": rc.get("fp", 0),
            "fn": rc.get("fn", 0),
            "tn": rc.get("tn", 0),
        }

    # Complementary deterministic checks: aggregate the live-path payloads.
    det_rules: dict[str, dict[str, Any]] = {}
    det_rule_cases: dict[str, set[str]] = {}

    def _det_entry(rule_id: str) -> dict[str, Any]:
        return det_rules.setdefault(
            rule_id,
            {
                "executed_cases": 0,
                "cases_with_findings": 0,
                "confirmed_findings": 0,
                "manual_review_findings": 0,
                "duplicates_suppressed": 0,
                "confidence_tiers": {},
                "findings": [],
            },
        )

    det_payload_cases = 0
    det_rendered_cases = 0
    det_static_cases = 0
    det_uncertainties: list[str] = []
    det_findings_output: list[dict[str, Any]] = []
    det_suppressed_output: list[dict[str, Any]] = []
    det_axe_duplicates = 0
    det_scored_mappings: dict[str, int] = {}

    def _equivalents(rule_id: str, evidence: dict[str, Any]) -> set[str]:
        if rule_id == "focusable-inside-hidden" and evidence.get("hiding_mechanism") == "aria-hidden-true":
            return {"aria-hidden-focus"}
        if (
            rule_id == "aria-reference-target-exists"
            and evidence.get("missing_target_id")
            and not evidence.get("target_id_is_empty")
        ):
            return {"aria-valid-attr-value"}
        return set()

    for case_id, case in cases.items():
        run = first_by_case.get(case_id)
        if run is None or run.get("error"):
            continue
        det = run.get("deterministic")
        if not isinstance(det, dict):
            continue
        det_payload_cases += 1
        if det.get("rendered_page_used"):
            det_rendered_cases += 1
        else:
            det_static_cases += 1
        for note in det.get("uncertainties") or []:
            text = str(note)
            if text and text not in det_uncertainties:
                det_uncertainties.append(text)

        axe_keys: set[tuple[str, str]] = set()
        for finding in run.get("findings") or []:
            if finding.get("source") == "deterministic-dom":
                continue
            rid = str(finding.get("rule_id") or "")
            node = finding.get("node_id") or finding.get("node")
            if rid and isinstance(node, str) and node:
                axe_keys.add((rid, node))

        det_findings = list(det.get("findings") or [])
        det_suppressed = list(det.get("duplicates_suppressed") or [])
        executed_rules = set((det.get("counts_by_rule") or {}).keys())
        executed_rules |= {
            str(item.get("rule_id") or "")
            for item in det_findings + det_suppressed
            if item.get("rule_id")
        }
        for rule_id in executed_rules:
            _det_entry(rule_id)["executed_cases"] += 1

        for item in det_findings:
            rule_id = str(item.get("rule_id") or "")
            if not rule_id:
                continue
            entry = _det_entry(rule_id)
            det_rule_cases.setdefault(rule_id, set()).add(case_id)
            evidence = item.get("dom_evidence") or {}
            confirmed = bool(item.get("confirmed_failure")) or (
                not item.get("manual_review_required")
                and str(item.get("confidence") or "") == "high"
            )
            manual = bool(item.get("manual_review_required")) or str(
                item.get("kind") or ""
            ) == "manual_review"
            if confirmed:
                entry["confirmed_findings"] += 1
                scored = str(item.get("scored_rule_id") or "")
                if scored:
                    det_scored_mappings[scored] = det_scored_mappings.get(scored, 0) + 1
            if manual:
                entry["manual_review_findings"] += 1
            tier = str(item.get("confidence") or "unknown")
            tiers = entry["confidence_tiers"]
            tiers[tier] = int(tiers.get(tier, 0)) + 1
            output_item = dict(item)
            output_item["case_id"] = case_id
            output_item["kind"] = "manual_review" if manual else "violation"
            entry["findings"].append(output_item)
            det_findings_output.append(output_item)
            target = (
                evidence.get("target_id")
                or evidence.get("referencing_id")
                or item.get("node_key")
                or ""
            )
            if target and any(
                (rule, str(target)) in axe_keys
                for rule in _equivalents(rule_id, evidence)
            ):
                det_axe_duplicates += 1

        for item in det_suppressed:
            rule_id = str(item.get("rule_id") or "")
            if not rule_id:
                continue
            entry = _det_entry(rule_id)
            entry["duplicates_suppressed"] += 1
            output_item = dict(item)
            output_item["case_id"] = case_id
            det_suppressed_output.append(output_item)

    for rule_id, entry in det_rules.items():
        entry["cases_with_findings"] = len(det_rule_cases.get(rule_id, set()))

    deterministic = {
        "active": det_payload_cases > 0,
        "cases_with_payload": det_payload_cases,
        "rendered_page_cases": det_rendered_cases,
        "static_fallback_cases": det_static_cases,
        "uncertainties": det_uncertainties,
        "rules": dict(sorted(det_rules.items())),
        "total_confirmed_findings": sum(
            int(entry["confirmed_findings"]) for entry in det_rules.values()
        ),
        "total_manual_review_findings": sum(
            int(entry["manual_review_findings"]) for entry in det_rules.values()
        ),
        "total_duplicates_suppressed": sum(
            int(entry["duplicates_suppressed"]) for entry in det_rules.values()
        ),
        "axe_duplicate_findings": det_axe_duplicates,
        "scored_rule_mappings": dict(sorted(det_scored_mappings.items())),
        "findings": det_findings_output,
        "duplicates_suppressed": det_suppressed_output,
    }

    # Playwright interaction checks: aggregate live-path payloads separately.
    interaction_rules: dict[str, dict[str, Any]] = {}
    interaction_rule_cases: dict[str, set[str]] = {}
    interaction_checks_status: dict[str, dict[str, int]] = {}

    def _interaction_entry(rule_id: str) -> dict[str, Any]:
        return interaction_rules.setdefault(
            rule_id,
            {
                "executed_cases": 0,
                "cases_with_findings": 0,
                "confirmed_findings": 0,
                "manual_review_findings": 0,
                "duplicates_suppressed": 0,
                "confidence_tiers": {},
                "findings": [],
            },
        )

    interaction_payload_cases = 0
    interaction_page_cases = 0
    interaction_no_page_cases = 0
    interaction_uncertainties: list[str] = []
    interaction_findings_output: list[dict[str, Any]] = []
    interaction_suppressed_output: list[dict[str, Any]] = []
    interaction_axe_duplicates = 0
    interaction_scored_mappings: dict[str, int] = {}

    def _interaction_equivalents(rule_id: str) -> set[str]:
        if rule_id == "interaction-focus-order":
            return {"tabindex"}
        return set()

    for case_id, case in cases.items():
        run = first_by_case.get(case_id)
        if run is None or run.get("error"):
            continue
        interaction_payload = run.get("interaction")
        if not isinstance(interaction_payload, dict):
            continue
        interaction_payload_cases += 1
        if interaction_payload.get("page_used"):
            interaction_page_cases += 1
        else:
            interaction_no_page_cases += 1
        for note in interaction_payload.get("uncertainties") or []:
            text = str(note)
            if text and text not in interaction_uncertainties:
                interaction_uncertainties.append(text)
        for rule_id, check in (interaction_payload.get("checks") or {}).items():
            if not isinstance(check, dict):
                continue
            status = str(check.get("status") or "unknown")
            bucket = interaction_checks_status.setdefault(str(rule_id), {})
            bucket[status] = bucket.get(status, 0) + 1

        axe_keys: set[tuple[str, str]] = set()
        for finding in run.get("findings") or []:
            if finding.get("source") in {"deterministic-dom", "playwright-interaction"}:
                continue
            rid = str(finding.get("rule_id") or "")
            node = finding.get("node_id") or finding.get("node")
            if rid and isinstance(node, str) and node:
                axe_keys.add((rid, node))

        int_findings = list(interaction_payload.get("findings") or [])
        int_suppressed = list(interaction_payload.get("duplicates_suppressed") or [])
        executed_rules = set((interaction_payload.get("counts_by_rule") or {}).keys())
        executed_rules |= {
            str(item.get("rule_id") or "")
            for item in int_findings + int_suppressed
            if item.get("rule_id")
        }
        for rule_id in executed_rules:
            if rule_id:
                _interaction_entry(rule_id)["executed_cases"] += 1

        for item in int_findings:
            rule_id = str(item.get("rule_id") or "")
            if not rule_id:
                continue
            entry = _interaction_entry(rule_id)
            interaction_rule_cases.setdefault(rule_id, set()).add(case_id)
            evidence = item.get("dom_evidence") or {}
            confirmed = bool(item.get("confirmed_failure")) or (
                not item.get("manual_review_required")
                and str(item.get("confidence") or "") == "high"
            )
            manual = bool(item.get("manual_review_required")) or str(
                item.get("kind") or ""
            ) == "manual_review"
            if confirmed:
                entry["confirmed_findings"] += 1
                scored = str(item.get("scored_rule_id") or "")
                if scored:
                    interaction_scored_mappings[scored] = (
                        interaction_scored_mappings.get(scored, 0) + 1
                    )
            if manual:
                entry["manual_review_findings"] += 1
            tier = str(item.get("confidence") or "unknown")
            tiers = entry["confidence_tiers"]
            tiers[tier] = int(tiers.get(tier, 0)) + 1
            output_item = dict(item)
            output_item["case_id"] = case_id
            output_item["kind"] = "manual_review" if manual else "violation"
            entry["findings"].append(output_item)
            interaction_findings_output.append(output_item)
            target = (
                evidence.get("target_id")
                or evidence.get("trigger_id")
                or item.get("node_key")
                or ""
            )
            if target and any(
                (rule, str(target)) in axe_keys
                for rule in _interaction_equivalents(rule_id)
            ):
                interaction_axe_duplicates += 1

        for item in int_suppressed:
            rule_id = str(item.get("rule_id") or "")
            if not rule_id:
                continue
            entry = _interaction_entry(rule_id)
            entry["duplicates_suppressed"] += 1
            output_item = dict(item)
            output_item["case_id"] = case_id
            interaction_suppressed_output.append(output_item)

    for rule_id, entry in interaction_rules.items():
        entry["cases_with_findings"] = len(interaction_rule_cases.get(rule_id, set()))
        entry["check_status_counts"] = dict(
            sorted(interaction_checks_status.get(rule_id, {}).items())
        )

    interaction = {
        "active": interaction_payload_cases > 0,
        "cases_with_payload": interaction_payload_cases,
        "page_used_cases": interaction_page_cases,
        "no_page_cases": interaction_no_page_cases,
        "uncertainties": interaction_uncertainties,
        "checks_status": {
            key: dict(sorted(value.items()))
            for key, value in sorted(interaction_checks_status.items())
        },
        "rules": dict(sorted(interaction_rules.items())),
        "total_confirmed_findings": sum(
            int(entry["confirmed_findings"]) for entry in interaction_rules.values()
        ),
        "total_manual_review_findings": sum(
            int(entry["manual_review_findings"]) for entry in interaction_rules.values()
        ),
        "total_duplicates_suppressed": sum(
            int(entry["duplicates_suppressed"]) for entry in interaction_rules.values()
        ),
        "axe_duplicate_findings": interaction_axe_duplicates,
        "scored_rule_mappings": dict(sorted(interaction_scored_mappings.items())),
        "findings": interaction_findings_output,
        "duplicates_suppressed": interaction_suppressed_output,
    }

    return {
        "overall": overall_metrics,
        "macro": macro_metrics,
        "micro": micro_metrics,
        "per_rule": per_rule,
        "per_rule_ci": per_rule_ci,
        "cases": case_reports,
        "failed_cases": failed_cases,
        "ambiguous_cases": ambiguous_cases,
        "unlabelled_findings": unlabelled_cases,
        "manual_review_findings": manual_review_cases,
        "deterministic": deterministic,
        "interaction": interaction,
        "errors": errors,
        "repeatability": {
            "compared_cases": compared,
            "repeatable_cases": repeatable,
            "rate": (repeatable / compared) if compared else None,
            "unstable": unstable,
            "cases": case_repeatability,
            "per_rule": per_rule_repeatability,
        },
    }


# ---------------------------------------------------------------------------
# Repair scoring
# ---------------------------------------------------------------------------


def _rate(count: int, total: int) -> dict[str, Any]:
    return {"count": count, "total": total, "rate": (count / total) if total else None}


def score_repairs(observations: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate repair observations. Repeat 1 is the reported outcome."""
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    order: list[tuple[str, str, str]] = []
    for item in observations:
        key = (
            str(item.get("case_id") or ""),
            str(item.get("rule_id") or ""),
            str(item.get("node") or ""),
        )
        if key not in grouped:
            grouped[key] = []
            order.append(key)
        grouped[key].append(item)

    cases: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    for key in order:
        items = sorted(grouped[key], key=lambda entry: int(entry.get("repeat") or 1))
        first = items[0]
        case_id, rule_id, node = key
        generated = bool(first.get("patch_generated"))
        resolved = first.get("resolved")
        target_identified = first.get("target_identified")
        preserved = first.get("unrelated_preserved")
        new_violations = first.get("new_violations")
        status = str(first.get("status") or "error")

        repeatable: bool | None = None
        repeat_note: str | None = None
        if len(items) >= 2:
            signatures = [
                (
                    item.get("status"),
                    item.get("patch_hash"),
                    item.get("target_identified"),
                    item.get("resolved"),
                    item.get("new_violations"),
                    item.get("unrelated_preserved"),
                )
                for item in items
            ]
            repeatable = all(signature == signatures[0] for signature in signatures)
            if not repeatable:
                repeat_note = "Repair outcome or patch differed across repeated runs."

        explanation = _repair_explanation(first)
        entry: dict[str, Any] = {
            "case_id": case_id,
            "rule_id": rule_id,
            "node": node,
            "status": status,
            "patch_generated": generated,
            "patch_kind": first.get("patch_kind"),
            "target_identified": target_identified,
            "resolved": resolved,
            "new_violations": new_violations,
            "new_violation_details": list(first.get("new_violation_details") or []),
            "unrelated_preserved": preserved,
            "target_rule_nodes_before": first.get("target_rule_nodes_before"),
            "target_rule_nodes_after": first.get("target_rule_nodes_after"),
            "repeatable": repeatable,
            "repeat_note": repeat_note,
            "repeats": len(items),
            "error": first.get("error"),
            "explanation": explanation,
        }
        cases.append(entry)

        is_failure = (
            status != "ok"
            or not generated
            or resolved is not True
            or target_identified is not True
            or preserved is not True
            or (isinstance(new_violations, int) and new_violations > 0)
            or repeatable is False
        )
        if is_failure:
            failed.append(
                {
                    "case_id": case_id,
                    "rule_id": rule_id,
                    "node": node,
                    "status": status,
                    "patch_generated": generated,
                    "resolved": resolved,
                    "target_identified": target_identified,
                    "unrelated_preserved": preserved,
                    "new_violations": new_violations,
                    "repeatable": repeatable,
                    "explanation": explanation,
                }
            )

    attempted = len(cases)
    generated_cases = [case for case in cases if case["patch_generated"]]
    generated = len(generated_cases)
    resolved_count = sum(1 for case in generated_cases if case["resolved"] is True)
    target_count = sum(1 for case in generated_cases if case["target_identified"] is True)
    preserved_count = sum(1 for case in generated_cases if case["unrelated_preserved"] is True)
    regression_count = sum(
        1 for case in generated_cases if isinstance(case["new_violations"], int) and case["new_violations"] > 0
    )
    repeated = [case for case in cases if case["repeatable"] is not None]
    repeatable_count = sum(1 for case in repeated if case["repeatable"] is True)

    return {
        "summary": {
            "attempted": _rate(attempted, attempted),
            "patch_generation": _rate(generated, attempted),
            "target_identification": _rate(target_count, generated),
            "resolution": _rate(resolved_count, generated),
            "resolution_of_all_cases": _rate(resolved_count, attempted),
            "unrelated_preservation": _rate(preserved_count, generated),
            "regression": _rate(regression_count, generated),
            "repeatability": _rate(repeatable_count, len(repeated)),
            "refused": sum(1 for case in cases if case["status"] == "refused"),
            "invalid": sum(1 for case in cases if case["status"] == "invalid"),
            "not_detected": sum(1 for case in cases if case["status"] == "not_detected"),
            "errors": sum(1 for case in cases if case["status"] == "error"),
            "cases_with_new_violations": [
                {"case_id": case["case_id"], "rule_id": case["rule_id"], "node": case["node"], "count": case["new_violations"]}
                for case in cases
                if isinstance(case["new_violations"], int) and case["new_violations"] > 0
            ],
        },
        "cases": cases,
        "failed_cases": failed,
    }


def _repair_explanation(case: dict[str, Any]) -> str:
    status = str(case.get("status") or "error")
    if status == "not_detected":
        return str(case.get("error") or "The expected violation was not detected, so no repair was attempted.")
    if status == "refused":
        return str(case.get("error") or "The provider refused to generate a patch.")
    if status == "invalid":
        return str(case.get("error") or "The generated patch failed validation.")
    if status == "error":
        return str(case.get("error") or "The repair or sandbox trial failed.")
    parts: list[str] = []
    if case.get("target_identified") is not True:
        parts.append("The patch did not change the expected element (target identification failed).")
    if case.get("resolved") is True:
        parts.append("The expected violation was resolved in the sandbox.")
    else:
        parts.append(
            "The expected violation was still present after the patch "
            f"({case.get('target_rule_nodes_after')} target-rule node(s) remained)."
        )
    if isinstance(case.get("new_violations"), int) and case["new_violations"] > 0:
        parts.append(f"The patch introduced {case['new_violations']} new violation node(s).")
    if case.get("unrelated_preserved") is False:
        parts.append("Unrelated markup changed outside the target element.")
    return " ".join(parts)


# ---------------------------------------------------------------------------
# Baseline comparison
# ---------------------------------------------------------------------------


def extract_baseline(report: dict[str, Any]) -> dict[str, Any]:
    detection = report.get("detection") or {}
    repairs = report.get("repairs") or {}
    return {
        "schema_version": report.get("schema_version", 1),
        "metadata": report.get("metadata") or {},
        "detection": {
            "overall": detection.get("overall") or {},
            "per_rule": detection.get("per_rule") or {},
            "repeatability": {
                "rate": (detection.get("repeatability") or {}).get("rate"),
                "repeatable_cases": (detection.get("repeatability") or {}).get("repeatable_cases"),
                "compared_cases": (detection.get("repeatability") or {}).get("compared_cases"),
            },
        },
        "repairs": {
            "summary": repairs.get("summary") or {},
            "cases": [
                {
                    "case_id": case.get("case_id"),
                    "rule_id": case.get("rule_id"),
                    "node": case.get("node"),
                    "status": case.get("status"),
                    "patch_generated": case.get("patch_generated"),
                    "target_identified": case.get("target_identified"),
                    "resolved": case.get("resolved"),
                    "unrelated_preserved": case.get("unrelated_preserved"),
                    "new_violations": case.get("new_violations"),
                    "repeatable": case.get("repeatable"),
                }
                for case in repairs.get("cases") or []
            ],
        },
    }


def _metric_dropped(current: Any, baseline: Any) -> bool:
    if current is None or baseline is None:
        return False
    return float(current) < float(baseline) - RATE_EPSILON


def compare_baseline(
    baseline: dict[str, Any], current: dict[str, Any]
) -> list[dict[str, Any]]:
    """Return a list of regressions: each item names the metric and both values."""
    regressions: list[dict[str, Any]] = []
    base_detection = baseline.get("detection") or {}
    cur_detection = current.get("detection") or {}

    base_overall = base_detection.get("overall") or {}
    cur_overall = cur_detection.get("overall") or {}
    for key, label in (("precision", "Precision"), ("recall", "Recall"), ("f1", "F1")):
        if _metric_dropped(cur_overall.get(key), base_overall.get(key)):
            regressions.append(
                {
                    "scope": "overall",
                    "metric": key,
                    "message": f"Overall {label} decreased from {base_overall.get(key):.4f} to {cur_overall.get(key):.4f}.",
                    "baseline": base_overall.get(key),
                    "current": cur_overall.get(key),
                }
            )
    for key in ("tp",):
        if int(cur_overall.get(key, 0)) < int(base_overall.get(key, 0)):
            regressions.append(
                {
                    "scope": "overall",
                    "metric": key,
                    "message": f"Overall true positives decreased from {base_overall.get(key)} to {cur_overall.get(key)}.",
                    "baseline": base_overall.get(key),
                    "current": cur_overall.get(key),
                }
            )
    for key in ("fp", "fn"):
        if int(cur_overall.get(key, 0)) > int(base_overall.get(key, 0)):
            regressions.append(
                {
                    "scope": "overall",
                    "metric": key,
                    "message": f"Overall {key.upper()} increased from {base_overall.get(key)} to {cur_overall.get(key)}.",
                    "baseline": base_overall.get(key),
                    "current": cur_overall.get(key),
                }
            )

    base_rules = base_detection.get("per_rule") or {}
    cur_rules = cur_detection.get("per_rule") or {}
    for rule_id, base_rule in base_rules.items():
        cur_rule = cur_rules.get(rule_id)
        if cur_rule is None:
            regressions.append(
                {
                    "scope": f"rule:{rule_id}",
                    "metric": "present",
                    "message": f"Rule '{rule_id}' was in the baseline but is missing from this run.",
                    "baseline": True,
                    "current": False,
                }
            )
            continue
        if int(cur_rule.get("tp", 0)) < int(base_rule.get("tp", 0)):
            regressions.append(
                {
                    "scope": f"rule:{rule_id}",
                    "metric": "tp",
                    "message": f"Rule '{rule_id}' true positives decreased from {base_rule.get('tp')} to {cur_rule.get('tp')}.",
                    "baseline": base_rule.get("tp"),
                    "current": cur_rule.get("tp"),
                }
            )
        for key in ("fp", "fn"):
            if int(cur_rule.get(key, 0)) > int(base_rule.get(key, 0)):
                regressions.append(
                    {
                        "scope": f"rule:{rule_id}",
                        "metric": key,
                        "message": f"Rule '{rule_id}' {key.upper()} increased from {base_rule.get(key)} to {cur_rule.get(key)}.",
                        "baseline": base_rule.get(key),
                        "current": cur_rule.get(key),
                    }
                )
        for key, label in (("precision", "Precision"), ("recall", "Recall"), ("f1", "F1")):
            if _metric_dropped(cur_rule.get(key), base_rule.get(key)):
                regressions.append(
                    {
                        "scope": f"rule:{rule_id}",
                        "metric": key,
                        "message": f"Rule '{rule_id}' {label} decreased from {base_rule.get(key):.4f} to {cur_rule.get(key):.4f}.",
                        "baseline": base_rule.get(key),
                        "current": cur_rule.get(key),
                    }
                )

    base_rep_rate = (base_detection.get("repeatability") or {}).get("rate")
    cur_rep_rate = (cur_detection.get("repeatability") or {}).get("rate")
    if _metric_dropped(cur_rep_rate, base_rep_rate):
        regressions.append(
            {
                "scope": "repeatability",
                "metric": "rate",
                "message": f"Detection repeatability decreased from {base_rep_rate:.4f} to {cur_rep_rate:.4f}.",
                "baseline": base_rep_rate,
                "current": cur_rep_rate,
            }
        )

    base_cases = {
        (str(case.get("case_id")), str(case.get("rule_id")), str(case.get("node"))): case
        for case in (baseline.get("repairs") or {}).get("cases") or []
    }
    cur_cases = {
        (str(case.get("case_id")), str(case.get("rule_id")), str(case.get("node"))): case
        for case in (current.get("repairs") or {}).get("cases") or []
    }
    for key, base_case in base_cases.items():
        scope = f"repair:{key[0]}:{key[1]}:{key[2]}"
        cur_case = cur_cases.get(key)
        if cur_case is None:
            regressions.append(
                {
                    "scope": scope,
                    "metric": "present",
                    "message": f"Repair case {key[0]} ({key[1]} on {key[2]}) is missing from this run.",
                    "baseline": True,
                    "current": False,
                }
            )
            continue
        for field in ("patch_generated", "target_identified", "resolved", "unrelated_preserved", "repeatable"):
            if base_case.get(field) is True and cur_case.get(field) is not True:
                regressions.append(
                    {
                        "scope": scope,
                        "metric": field,
                        "message": f"Repair case {key[0]} ({key[1]} on {key[2]}): {field} went from true to {cur_case.get(field)}.",
                        "baseline": True,
                        "current": cur_case.get(field),
                    }
                )
        base_new = base_case.get("new_violations")
        cur_new = cur_case.get("new_violations")
        if isinstance(base_new, int) and isinstance(cur_new, int) and cur_new > base_new:
            regressions.append(
                {
                    "scope": scope,
                    "metric": "new_violations",
                    "message": f"Repair case {key[0]} ({key[1]} on {key[2]}): new violations increased from {base_new} to {cur_new}.",
                    "baseline": base_new,
                    "current": cur_new,
                }
            )
        if base_case.get("status") == "ok" and cur_case.get("status") != "ok":
            regressions.append(
                {
                    "scope": scope,
                    "metric": "status",
                    "message": f"Repair case {key[0]} ({key[1]} on {key[2]}): status changed from ok to {cur_case.get('status')}.",
                    "baseline": "ok",
                    "current": cur_case.get("status"),
                }
            )

    base_summary = (baseline.get("repairs") or {}).get("summary") or {}
    cur_summary = (current.get("repairs") or {}).get("summary") or {}
    for metric in ("patch_generation", "resolution", "target_identification", "unrelated_preservation"):
        base_rate = (base_summary.get(metric) or {}).get("rate")
        cur_rate = (cur_summary.get(metric) or {}).get("rate")
        if _metric_dropped(cur_rate, base_rate):
            regressions.append(
                {
                    "scope": "repairs",
                    "metric": metric,
                    "message": f"Repair {metric} rate decreased from {base_rate:.4f} to {cur_rate:.4f}.",
                    "baseline": base_rate,
                    "current": cur_rate,
                }
            )
    return regressions


# ---------------------------------------------------------------------------
# Readable report
# ---------------------------------------------------------------------------


def _fmt_rate(value: Any) -> str:
    if value is None:
        return "n/a"
    return f"{float(value) * 100:.1f}%"


def _fmt_num(value: Any) -> str:
    if value is None:
        return "n/a"
    return f"{float(value):.3f}"


def _md_escape(text: Any) -> str:
    return str(text if text is not None else "").replace("|", "\\|").replace("\n", " ")


def render_summary(report: dict[str, Any]) -> str:
    metadata = report.get("metadata") or {}
    composition = (report.get("dataset") or {}).get("composition") or {}
    detection = report.get("detection") or {}
    overall = detection.get("overall") or {}
    repairs = report.get("repairs") or {}
    repair_summary = repairs.get("summary") or {}
    regressions = report.get("regressions") or []

    lines: list[str] = []
    lines.append("# AccessLens independent accuracy benchmark")
    lines.append("")
    lines.append(f"Generated: {metadata.get('generated_at', 'n/a')}")
    lines.append("")
    lines.append(
        f"- Axe version: {metadata.get('axe_version', 'n/a')} (vendored bundle)"
    )
    lines.append(f"- Browser: {metadata.get('browser', 'n/a')}")
    lines.append(
        f"- Detection repeats per case: {metadata.get('repeats', 'n/a')}; "
        f"repair repeats per case: {metadata.get('repair_repeats', 'n/a')}"
    )
    lines.append(
        f"- Offline repair provider: {metadata.get('repair_provider', 'n/a')} "
        f"(mode: {metadata.get('repair_mode', 'n/a')})"
    )
    lines.append(
        f"- Ruleset tags: `{metadata.get('default_ruleset', 'n/a')}`"
    )
    lines.append(
        "- Ground truth source: hand-labelled WCAG 2.1 / HTML / ARIA expectations in "
        "`benchmark/dataset.json`; it is not derived from scanner output."
    )
    lines.append(
        "- Complementary deterministic checks: `focusable-inside-hidden` and "
        "`aria-reference-target-exists` run on the live rendered page path in this run."
    )
    lines.append(
        "- Playwright interaction checks: seven keyboard, focus, dialog, form and "
        "dynamic-update probes run on the live rendered page path in this run."
    )
    lines.append("")

    lines.append("## Dataset composition")
    lines.append("")
    lines.append(f"- Cases: {composition.get('cases', 0)}")
    lines.append(f"- Labelled checks: {composition.get('checks', 0)}")
    lines.append(f"- Repair specifications: {composition.get('repairs', 0)}")
    by_expected = composition.get("by_expected") or {}
    lines.append(
        "- Expected outcomes: "
        + ", ".join(f"{key}={value}" for key, value in by_expected.items())
    )
    lines.append("- Categories: " + ", ".join(
        f"{key}={value}" for key, value in (composition.get("by_category") or {}).items()
    ))
    lines.append("- Case identifiers: " + ", ".join(
        f"`{case_id}`" for case_id in composition.get("case_ids") or []
    ))
    lines.append("")
    lines.append("| Rule | Labelled checks |")
    lines.append("|---|---|")
    for rule_id, count in (composition.get("by_rule") or {}).items():
        lines.append(f"| `{rule_id}` | {count} |")
    lines.append("")

    lines.append("## Detection accuracy")
    lines.append("")
    lines.append(
        "Counts are over labelled (rule, element) pairs. Ambiguous ground-truth cases "
        "are reported separately and excluded from the confusion matrix. Findings on "
        "elements without a label are listed as unlabelled and are not scored."
    )
    lines.append("")
    lines.append("| Scope | TP | FP | FN | TN | Precision | Recall | F1 |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    lines.append(
        f"| **Overall** | {overall.get('tp', 0)} | {overall.get('fp', 0)} | "
        f"{overall.get('fn', 0)} | {overall.get('tn', 0)} | "
        f"{_fmt_num(overall.get('precision'))} | {_fmt_num(overall.get('recall'))} | "
        f"{_fmt_num(overall.get('f1'))} |"
    )
    lines.append(
        f"| **Macro** (mean of per-rule metrics) | {overall.get('tp', 0)} | {overall.get('fp', 0)} | "
        f"{overall.get('fn', 0)} | {overall.get('tn', 0)} | "
        f"{_fmt_num(detection.get('macro', {}).get('macro_precision'))} | "
        f"{_fmt_num(detection.get('macro', {}).get('macro_recall'))} | "
        f"{_fmt_num(detection.get('macro', {}).get('macro_f1'))} |"
    )
    lines.append(
        f"| **Micro** (global confusion matrix) | {overall.get('tp', 0)} | {overall.get('fp', 0)} | "
        f"{overall.get('fn', 0)} | {overall.get('tn', 0)} | "
        f"{_fmt_num(detection.get('micro', {}).get('micro_precision'))} | "
        f"{_fmt_num(detection.get('micro', {}).get('micro_recall'))} | "
        f"{_fmt_num(detection.get('micro', {}).get('micro_f1'))} |"
    )
    for rule_id, metrics in (detection.get("per_rule") or {}).items():
        lines.append(
            f"| `{rule_id}` | {metrics.get('tp', 0)} | {metrics.get('fp', 0)} | "
            f"{metrics.get('fn', 0)} | {metrics.get('tn', 0)} | "
            f"{_fmt_num(metrics.get('precision'))} | {_fmt_num(metrics.get('recall'))} | "
            f"{_fmt_num(metrics.get('f1'))} |"
        )
    lines.append("")

    repeatability = detection.get("repeatability") or {}
    lines.append("### Repeatability")
    lines.append("")
    lines.append(
        f"- Identical findings across repeats: {repeatability.get('repeatable_cases', 0)} of "
        f"{repeatability.get('compared_cases', 0)} cases "
        f"({_fmt_rate(repeatability.get('rate'))})."
    )
    for item in repeatability.get("unstable") or []:
        lines.append(
            f"  - `{item.get('case_id')}`: {item.get('reason')} "
            f"(violations: {item.get('violation_sets')})"
        )
    per_rule_rep = repeatability.get("per_rule") or {}
    if per_rule_rep:
        lines.append("")
        lines.append("| Rule | Repeatable cases | Compared | Rate |")
        lines.append("|---|---:|---:|---:|")
        for rule_id, info in per_rule_rep.items():
            lines.append(
                f"| `{rule_id}` | {info.get('repeatable_cases', 0)} | "
                f"{info.get('compared_cases', 0)} | {_fmt_rate(info.get('rate'))} |"
            )
    lines.append("")

    deterministic = detection.get("deterministic") or {}
    det_rules = deterministic.get("rules") or {}
    lines.append("## Complementary deterministic rules (live scan path)")
    lines.append("")
    lines.append(
        "These rules run on the rendered DOM in both the API scan path and this runner. "
        "Confirmed findings map to their equivalent scored axe rule identity where one "
        "exists (for example `focusable-inside-hidden` -> `aria-hidden-focus` and "
        "`aria-reference-target-exists` -> `aria-valid-attr-value`) and are emitted only "
        "when axe did not already report that rule on the same element. Confirmed findings "
        "with no mapped identity and all manual-review findings stay outside the scored "
        "confusion matrix; manual-review findings are kept separate from confirmed failures."
    )
    lines.append("")
    lines.append(
        f"- Active on this run: {'yes' if deterministic.get('active') else 'no'} "
        f"({deterministic.get('cases_with_payload', 0)} cases with a deterministic payload)."
    )
    lines.append(
        f"- Rendered page path used: {deterministic.get('rendered_page_cases', 0)} cases; "
        f"static fallback: {deterministic.get('static_fallback_cases', 0)} cases."
    )
    lines.append(
        f"- Confirmed deterministic findings: {deterministic.get('total_confirmed_findings', 0)}; "
        f"manual-review findings: {deterministic.get('total_manual_review_findings', 0)}; "
        f"axe duplicates suppressed: {deterministic.get('total_duplicates_suppressed', 0)}; "
        f"axe-duplicate findings emitted: {deterministic.get('axe_duplicate_findings', 0)}."
    )
    mappings = deterministic.get("scored_rule_mappings") or {}
    if mappings:
        lines.append(
            "- Confirmed findings contributed to scored rule identities: "
            + ", ".join(
                f"`{rule_id}`={count}" for rule_id, count in mappings.items()
            )
            + "."
        )
    lines.append("")
    if det_rules:
        lines.append(
            "| Rule | Executed cases | Cases with findings | Confirmed findings | "
            "Manual-review findings | Axe duplicates suppressed | Confidence tiers |"
        )
        lines.append("|---|---:|---:|---:|---:|---:|---|")
        for rule_id, entry in det_rules.items():
            tiers = ", ".join(
                f"{tier}={count}"
                for tier, count in sorted((entry.get("confidence_tiers") or {}).items())
            ) or "none"
            lines.append(
                f"| `{rule_id}` | {entry.get('executed_cases', 0)} | "
                f"{entry.get('cases_with_findings', 0)} | {entry.get('confirmed_findings', 0)} | "
                f"{entry.get('manual_review_findings', 0)} | "
                f"{entry.get('duplicates_suppressed', 0)} | {tiers} |"
            )
        lines.append("")
    for note in deterministic.get("uncertainties") or []:
        lines.append(f"- Uncertainty recorded: {_md_escape(note)}")
    if deterministic.get("uncertainties"):
        lines.append("")
    det_suppressed = deterministic.get("duplicates_suppressed") or []
    if det_suppressed:
        lines.append("### Deterministic findings folded into axe duplicates")
        lines.append("")
        lines.append("| Case | Rule | Element | Duplicate of |")
        lines.append("|---|---|---|---|")
        for item in det_suppressed:
            evidence = item.get("dom_evidence") or {}
            target = evidence.get("target_id") or evidence.get("referencing_id") or item.get("selector")
            lines.append(
                f"| `{item.get('case_id')}` | `{item.get('rule_id')}` | "
                f"`{_md_escape(target)}` | "
                f"{_md_escape(', '.join(item.get('duplicate_of') or []))} |"
            )
        lines.append("")

    interaction = detection.get("interaction") or {}
    interaction_rules = interaction.get("rules") or {}
    lines.append("## Playwright interaction intelligence (live scan path)")
    lines.append("")
    lines.append(
        "These Playwright checks observe keyboard, focus, dialog, form and dynamic-update "
        "behaviour in Chromium. Confirmed findings use high confidence and are kept apart "
        "from manual-review findings. A confirmed `interaction-focus-order` finding maps "
        "to the scored axe identity `tabindex` and is suppressed when axe already reported "
        "`tabindex` on the same element. Manual-review interaction findings are never "
        "counted as confirmed failures. Only one browser (Chromium) was measured; no "
        "cross-browser comparison was made."
    )
    lines.append("")
    lines.append(
        f"- Active on this run: {'yes' if interaction.get('active') else 'no'} "
        f"({interaction.get('cases_with_payload', 0)} cases with an interaction payload)."
    )
    lines.append(
        f"- Browser page used: {interaction.get('page_used_cases', 0)} cases; no page: "
        f"{interaction.get('no_page_cases', 0)} cases."
    )
    lines.append(
        f"- Confirmed interaction findings: {interaction.get('total_confirmed_findings', 0)}; "
        f"manual-review findings: {interaction.get('total_manual_review_findings', 0)}; "
        f"axe duplicates suppressed: {interaction.get('total_duplicates_suppressed', 0)}; "
        f"axe-duplicate findings emitted: {interaction.get('axe_duplicate_findings', 0)}."
    )
    inter_mappings = interaction.get("scored_rule_mappings") or {}
    if inter_mappings:
        lines.append(
            "- Confirmed interaction findings contributed to scored rule identities: "
            + ", ".join(
                f"`{rule_id}`={count}" for rule_id, count in inter_mappings.items()
            )
            + "."
        )
    lines.append("")
    if interaction_rules:
        lines.append(
            "| Rule | Executed cases | Cases with findings | Confirmed findings | "
            "Manual-review findings | Axe duplicates suppressed | Confidence tiers | Check status |"
        )
        lines.append("|---|---:|---:|---:|---:|---:|---|---|")
        for rule_id, entry in interaction_rules.items():
            tiers = ", ".join(
                f"{tier}={count}"
                for tier, count in sorted((entry.get("confidence_tiers") or {}).items())
            ) or "none"
            statuses = ", ".join(
                f"{status}={count}"
                for status, count in sorted(
                    (entry.get("check_status_counts") or {}).items()
                )
            ) or "none"
            lines.append(
                f"| `{rule_id}` | {entry.get('executed_cases', 0)} | "
                f"{entry.get('cases_with_findings', 0)} | "
                f"{entry.get('confirmed_findings', 0)} | "
                f"{entry.get('manual_review_findings', 0)} | "
                f"{entry.get('duplicates_suppressed', 0)} | {tiers} | {statuses} |"
            )
        lines.append("")
    for note in interaction.get("uncertainties") or []:
        lines.append(f"- Uncertainty recorded: {_md_escape(note)}")
    if interaction.get("uncertainties"):
        lines.append("")
    confirmed_interaction = [
        item
        for item in interaction.get("findings") or []
        if not bool(item.get("manual_review_required"))
    ]
    manual_interaction = [
        item
        for item in interaction.get("findings") or []
        if bool(item.get("manual_review_required"))
    ]
    if confirmed_interaction:
        lines.append("### Confirmed interaction findings (not in the labelled axe confusion matrix)")
        lines.append("")
        lines.append("| Case | Rule | Element | Confidence | WCAG | Evidence |")
        lines.append("|---|---|---|---|---|---|")
        for item in confirmed_interaction:
            lines.append(
                f"| `{item.get('case_id')}` | `{item.get('rule_id')}` | "
                f"`{_md_escape(item.get('selector') or item.get('node_key'))}` | "
                f"{item.get('confidence') or 'n/a'} | "
                f"{_md_escape(item.get('wcag_criterion'))} | "
                f"{_md_escape(' '.join(item.get('supporting_observations') or []))} |"
            )
        lines.append("")
    if manual_interaction:
        lines.append("### Manual-review interaction findings (not counted as confirmed failures)")
        lines.append("")
        lines.append("| Case | Rule | Element | Confidence | Uncertainty | Evidence |")
        lines.append("|---|---|---|---|---|---|")
        for item in manual_interaction:
            lines.append(
                f"| `{item.get('case_id')}` | `{item.get('rule_id')}` | "
                f"`{_md_escape(item.get('selector') or item.get('node_key'))}` | "
                f"{item.get('confidence') or 'n/a'} | "
                f"{_md_escape(item.get('uncertainty'))} | "
                f"{_md_escape(' '.join(item.get('supporting_observations') or []))} |"
            )
        lines.append("")
    inter_suppressed = interaction.get("duplicates_suppressed") or []
    if inter_suppressed:
        lines.append("### Interaction findings folded into axe duplicates")
        lines.append("")
        lines.append("| Case | Rule | Element | Duplicate of |")
        lines.append("|---|---|---|---|")
        for item in inter_suppressed:
            lines.append(
                f"| `{item.get('case_id')}` | `{item.get('rule_id')}` | "
                f"`{_md_escape(item.get('selector') or item.get('node_key'))}` | "
                f"{_md_escape(', '.join(item.get('duplicate_of') or []))} |"
            )
        lines.append("")

    fixtures = report.get("deterministic_fixtures") or {}
    fixture_rules = fixtures.get("rules") or {}
    if fixture_rules:
        lines.append("### Synthetic fixture results (separate from v2 ground truth)")
        lines.append("")
        lines.append(
            "| Rule | TP | FP | FN | TN | Precision | Recall | F1 | Manual-review findings |"
        )
        lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
        for rule_id, entry in fixture_rules.items():
            metrics = entry.get("metrics") or {}
            lines.append(
                f"| `{rule_id}` | {metrics.get('tp', 0)} | {metrics.get('fp', 0)} | "
                f"{metrics.get('fn', 0)} | {metrics.get('tn', 0)} | "
                f"{_fmt_num(metrics.get('precision'))} | {_fmt_num(metrics.get('recall'))} | "
                f"{_fmt_num(metrics.get('f1'))} | {entry.get('manual_review_findings', 0)} |"
            )
        lines.append("")
        lines.append(
            "These synthetic fixtures are a deterministic check harness. They are not part of "
            "the frozen v1/v2 dataset and do not change ground truth."
        )
        lines.append("")

    interaction_fixtures = report.get("interaction_fixtures") or {}
    if interaction_fixtures:
        lines.append("## Interaction fixture benchmark (Phase 2B, separate from axe)")
        lines.append("")
        lines.append(
            "These fixtures are independently labelled and are not part of the frozen "
            "v1/v2 dataset. Interaction accuracy is reported per browser and per rule "
            "and is never merged into the axe confusion matrix."
        )
        lines.append("")
        if interaction_fixtures.get("error"):
            lines.append(f"Interaction fixture evaluation failed: {interaction_fixtures.get('error')}")
            lines.append("")
        else:
            fixture_dataset = interaction_fixtures.get("dataset") or {}
            lines.append(
                f"- Interaction fixtures: {fixture_dataset.get('cases', 0)}; labelled checks: "
                f"{fixture_dataset.get('checks', 0)}."
            )
            for browser, meta in (interaction_fixtures.get("browser_run_status") or {}).items():
                lines.append(
                    f"- Browser `{browser}`: status={meta.get('status')}, version={meta.get('version')}, "
                    f"error={meta.get('error')}"
                )
            lines.append("")
            for browser, data in (interaction_fixtures.get("browsers") or {}).items():
                if data.get("status") not in {"ran", None}:
                    continue
                overall = data.get("overall") or data.get("metrics") or {}
                macro = data.get("macro") or {}
                repeat = data.get("repeatability") or {}
                routing = data.get("manual_routing") or {}
                lines.append(f"### Interaction fixtures — {browser}")
                lines.append("")
                lines.append("| Scope | TP | FP | FN | TN | Precision | Recall | F1 |")
                lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
                lines.append(
                    f"| **Overall** | {overall.get('tp', 0)} | {overall.get('fp', 0)} | "
                    f"{overall.get('fn', 0)} | {overall.get('tn', 0)} | "
                    f"{_fmt_num(overall.get('precision'))} | {_fmt_num(overall.get('recall'))} | "
                    f"{_fmt_num(overall.get('f1'))} |"
                )
                lines.append(
                    f"| **Macro** | {overall.get('tp', 0)} | {overall.get('fp', 0)} | "
                    f"{overall.get('fn', 0)} | {overall.get('tn', 0)} | "
                    f"{_fmt_num(macro.get('precision'))} | {_fmt_num(macro.get('recall'))} | "
                    f"{_fmt_num(macro.get('f1'))} |"
                )
                for rule_id, metrics in (data.get("per_rule") or {}).items():
                    lines.append(
                        f"| `{rule_id}` | {metrics.get('tp', 0)} | {metrics.get('fp', 0)} | "
                        f"{metrics.get('fn', 0)} | {metrics.get('tn', 0)} | "
                        f"{_fmt_num(metrics.get('precision'))} | {_fmt_num(metrics.get('recall'))} | "
                        f"{_fmt_num(metrics.get('f1'))} |"
                    )
                lines.append("")
                lines.append(
                    f"- Repeatability: {repeat.get('repeatable_cases', 0)} of "
                    f"{repeat.get('compared_cases', 0)} fixtures ({_fmt_rate(repeat.get('rate'))})."
                )
                lines.append(
                    f"- Manual-review checks expected: {routing.get('expected_manual', 0)}; "
                    f"routed: {routing.get('routed_manual', 0)}; missed: "
                    f"{routing.get('missed_manual', 0)}; unexpected manual-review findings: "
                    f"{routing.get('unexpected_manual', 0)}."
                )
                lines.append("")
            differences = interaction_fixtures.get("browser_differences") or []
            lines.append(
                f"- Browser differences recorded: {len(differences)}."
            )
            lines.append("")
            lines.append(
                "Full per-fixture observed behaviour is in `interaction-summary.md` and "
                "`interaction-report.json`."
            )
            lines.append("")

    failed_cases = detection.get("failed_cases") or []
    lines.append("## Failed detection checks")
    lines.append("")
    if not failed_cases:
        lines.append("None. Every labelled check matched its expected outcome.")
    else:
        for failed in failed_cases:
            lines.append(
                f"### Case `{failed.get('case_id')}` — {failed.get('reason')}"
            )
            lines.append("")
            lines.append(_md_escape(failed.get("explanation")))
            lines.append("")
            if failed.get("checks"):
                lines.append("| Rule | Element | Expected | Actual | Result | Evidence | Explanation |")
                lines.append("|---|---|---|---|---|---|---|")
                for check in failed["checks"]:
                    lines.append(
                        f"| `{check.get('rule_id')}` | `{check.get('node')}` | "
                        f"{check.get('expected')} | {check.get('actual')} | "
                        f"{check.get('result')} | {_md_escape(check.get('evidence'))} | "
                        f"{_md_escape(check.get('explanation'))} |"
                    )
                lines.append("")

    ambiguous = detection.get("ambiguous_cases") or []
    lines.append("## Ambiguous cases (not scored)")
    lines.append("")
    if not ambiguous:
        lines.append("None.")
    else:
        lines.append("| Case | Rule | Element | Scanner outcome | Evidence |")
        lines.append("|---|---|---|---|---|")
        for item in ambiguous:
            lines.append(
                f"| `{item.get('case_id')}` | `{item.get('rule_id')}` | "
                f"`{item.get('node')}` | {item.get('actual')} | "
                f"{_md_escape(item.get('evidence'))} |"
            )
    lines.append("")

    unlabelled = detection.get("unlabelled_findings") or []
    lines.append("## Unlabelled findings (not scored)")
    lines.append("")
    if not unlabelled:
        lines.append("None.")
    else:
        lines.append(
            "These findings are on elements or rules that the dataset did not label. "
            "They are shown so nothing is silently dropped; they are not counted as "
            "confirmed findings or as false positives. Manual-review findings are listed "
            "separately below."
        )
        lines.append("")
        lines.append("| Case | Rule | Element | Kind | Source | Help text |")
        lines.append("|---|---|---|---|---|---|")
        for item in unlabelled:
            for finding in item.get("findings") or []:
                lines.append(
                    f"| `{item.get('case_id')}` | `{finding.get('rule_id')}` | "
                    f"`{finding.get('node')}` | {finding.get('kind')} | "
                    f"{finding.get('source') or 'axe'} | "
                    f"{_md_escape(finding.get('help'))} |"
                )
    lines.append("")

    manual_review = detection.get("manual_review_findings") or []
    lines.append("## Manual-review findings (not counted as confirmed failures)")
    lines.append("")
    if not manual_review:
        lines.append("None.")
    else:
        lines.append(
            "These findings need human judgement. They are kept separate from confirmed "
            "violations and false positives in the confusion matrix."
        )
        lines.append("")
        lines.append("| Case | Rule | Element | Confidence | Uncertainty | Evidence |")
        lines.append("|---|---|---|---|---|---|")
        for item in manual_review:
            for finding in item.get("findings") or []:
                lines.append(
                    f"| `{item.get('case_id')}` | `{finding.get('rule_id')}` | "
                    f"`{finding.get('node')}` | {finding.get('confidence') or 'n/a'} | "
                    f"{_md_escape(finding.get('uncertainty'))} | "
                    f"{_md_escape(finding.get('failure_summary'))} |"
                )
    lines.append("")

    errors = detection.get("errors") or []
    if errors:
        lines.append("## Scan errors")
        lines.append("")
        for item in errors:
            lines.append(f"- `{item.get('case_id')}`: {_md_escape(item.get('error'))}")
        lines.append("")

    lines.append("## Repair accuracy")
    lines.append("")
    lines.append(
        "Patch generation is counted separately from real improvement. Resolution, "
        "target identification and preservation are measured in the same offline "
        "sandbox used by the product (real Chromium + pinned axe), before and after "
        "the patch. New violations are any (rule, element) pair that failed after the "
        "patch and did not fail before."
    )
    lines.append("")
    lines.append("| Metric | Count | Total | Rate |")
    lines.append("|---|---:|---:|---:|")
    metric_labels = [
        ("patch_generation", "Patch generated"),
        ("target_identification", "Correct target identified (of generated)"),
        ("resolution", "Target violation resolved (of generated)"),
        ("resolution_of_all_cases", "Target violation resolved (of all specs)"),
        ("unrelated_preservation", "Unrelated HTML/CSS preserved (of generated)"),
        ("regression", "Patches with new violations (of generated)"),
        ("repeatability", "Repair outcome repeatable"),
    ]
    for key, label in metric_labels:
        entry = repair_summary.get(key) or {}
        lines.append(
            f"| {label} | {entry.get('count', 0)} | {entry.get('total', 0)} | "
            f"{_fmt_rate(entry.get('rate'))} |"
        )
    lines.append("")
    lines.append(
        f"- Refused: {repair_summary.get('refused', 0)}; invalid: "
        f"{repair_summary.get('invalid', 0)}; not detected: "
        f"{repair_summary.get('not_detected', 0)}; errors: "
        f"{repair_summary.get('errors', 0)}."
    )
    lines.append("")
    lines.append(
        "| Case | Rule | Element | Status | Generated | Target | Resolved | New violations | Preserved | Repeatable |"
    )
    lines.append("|---|---|---|---|---|---|---|---:|---|---|")
    for case in repairs.get("cases") or []:
        lines.append(
            f"| `{case.get('case_id')}` | `{case.get('rule_id')}` | `{case.get('node')}` | "
            f"{case.get('status')} | {case.get('patch_generated')} | "
            f"{case.get('target_identified')} | {case.get('resolved')} | "
            f"{case.get('new_violations')} | {case.get('unrelated_preserved')} | "
            f"{case.get('repeatable')} |"
        )
    lines.append("")

    rep_failed = repairs.get("failed_cases") or []
    if rep_failed:
        lines.append("### Repair cases needing attention")
        lines.append("")
        for case in rep_failed:
            lines.append(
                f"- `{case.get('case_id')}` / `{case.get('rule_id')}` / "
                f"`{case.get('node')}`: {_md_escape(case.get('explanation'))}"
            )
        lines.append("")

    lines.append("## Regression check against baseline")
    lines.append("")
    if metadata.get("baseline_compared") is False:
        lines.append("No baseline was available for comparison.")
    elif not regressions:
        lines.append("No regressions against the recorded baseline.")
    else:
        lines.append("| Scope | Metric | Change | Baseline | Current |")
        lines.append("|---|---|---|---|---|")
        for item in regressions:
            lines.append(
                f"| {item.get('scope')} | {item.get('metric')} | "
                f"{_md_escape(item.get('message'))} | {item.get('baseline')} | "
                f"{item.get('current')} |"
            )
    lines.append("")

    lines.append("## Per-case expected and actual outcomes")
    lines.append("")
    for case in detection.get("cases") or []:
        lines.append(
            f"### `{case.get('case_id')}` — {case.get('title')} ({case.get('category')})"
        )
        lines.append("")
        if case.get("error"):
            lines.append(f"Scan error: {_md_escape(case.get('error'))}")
            lines.append("")
            continue
        lines.append("| Rule | Element | Expected | Actual | Result |")
        lines.append("|---|---|---|---|---|")
        for check in case.get("checks") or []:
            lines.append(
                f"| `{check.get('rule_id')}` | `{check.get('node')}` | "
                f"{check.get('expected')} | {check.get('observed')} | "
                f"{check.get('result')} |"
            )
        lines.append("")
        if case.get("unlabelled_findings"):
            lines.append("Unlabelled findings on this case (not scored):")
            lines.append("")
            for finding in case.get("unlabelled_findings") or []:
                lines.append(
                    f"- `{finding.get('rule_id')}` on `{finding.get('node')}` "
                    f"({finding.get('kind')})"
                )
            lines.append("")

    return "\n".join(lines)
