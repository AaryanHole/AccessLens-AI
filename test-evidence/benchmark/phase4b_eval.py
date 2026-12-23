#!/usr/bin/env python3
"""Phase 4B independent detection validation in Chromium and Firefox.

Reads the expanded Phase 4B independent dataset, verifies its provenance and
SHA-256 manifest, checks fixture independence from frozen v1 and interaction
fixtures, then runs the pinned axe bundle on every fixture in Chromium and
Firefox separately. Labelled violation/pass checks form a confusion matrix.
Ambiguous and incomplete labels stay in separate buckets and are never counted
as confirmed failures or confirmed passes.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(PROJECT_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.repair.act_rules import audit_act_registry  # noqa: E402
from app.scanner.axe_runner import AXE_VERSION  # noqa: E402
from app.scanner.browser import BrowserManager  # noqa: E402
from app.scanner.sandbox import render_and_scan  # noqa: E402

DATASET_PATH = PROJECT_ROOT / "benchmark" / "phase4_eval_dataset.json"
MANIFEST_PATH = PROJECT_ROOT / "benchmark" / "phase4b_eval_manifest.json"
REPORT_PATH = PROJECT_ROOT / "benchmark" / "reports" / "phase4b-detection-comparison.json"
SUMMARY_PATH = PROJECT_ROOT / "benchmark" / "reports" / "phase4b-detection-comparison.md"
VIEWPORT = {"width": 1280, "height": 800}


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _wilson(successes: int, trials: int, z: float = 1.96) -> dict[str, float] | None:
    if trials == 0:
        return None
    p = successes / trials
    denom = 1 + z * z / trials
    center = (p + z * z / (2 * trials)) / denom
    half = (z / denom) * (p * (1 - p) / trials + z * z / (4 * trials * trials)) ** 0.5
    return {
        "proportion": p,
        "lower": max(0.0, center - half),
        "upper": min(1.0, center + half),
    }


def _node_matches(targets: Any, node: str) -> bool:
    if not isinstance(targets, list):
        return False
    for target in targets:
        if isinstance(target, (list, tuple)):
            if _node_matches(list(target), node):
                return True
            continue
        if not isinstance(target, str):
            continue
        if target == node or target.strip(".#") == node or target == f"#{node}":
            return True
    return False


def _validate_dataset() -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    dataset = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    problems: list[str] = []
    if _sha256_file(DATASET_PATH) != manifest.get("dataset_sha256"):
        problems.append("dataset file SHA-256 does not match the manifest")
    fixture_dir = PROJECT_ROOT / "benchmark" / str(dataset.get("fixtures_dir") or "phase4_eval_fixtures")
    frozen_hashes = {_sha256_file(p) for p in (PROJECT_ROOT / "benchmark" / "fixtures").glob("*.html")}
    interaction_hashes = {
        _sha256_file(p) for p in (PROJECT_ROOT / "benchmark" / "interaction_fixtures").glob("*.html")
    }
    frozen_names = {p.name for p in (PROJECT_ROOT / "benchmark" / "fixtures").glob("*.html")}
    interaction_names = {p.name for p in (PROJECT_ROOT / "benchmark" / "interaction_fixtures").glob("*.html")}
    seen_hashes: set[str] = set()
    for case in dataset.get("cases", []):
        name = str(case.get("file") or "")
        path = fixture_dir / name
        if not path.is_file():
            problems.append(f"missing fixture {name}")
            continue
        digest = _sha256_file(path)
        if case.get("fixture_sha256") and case["fixture_sha256"] != digest:
            problems.append(f"fixture SHA-256 mismatch for {name}")
        if dataset.get("fixture_hashes", {}).get(name) and dataset["fixture_hashes"][name] != digest:
            problems.append(f"dataset fixture_hashes mismatch for {name}")
        if digest in frozen_hashes or digest in interaction_hashes:
            problems.append(f"fixture {name} duplicates a frozen or interaction fixture")
        if name in frozen_names or name in interaction_names:
            problems.append(f"fixture {name} reuses a frozen or interaction fixture name")
        if digest in seen_hashes:
            problems.append(f"fixture {name} duplicates another independent fixture")
        seen_hashes.add(digest)
    provenance = dataset.get("provenance") or {}
    for key in ("authored_date", "method", "independent_of", "label_derivation"):
        if not provenance.get(key):
            problems.append(f"missing provenance field {key}")
    if "axe" not in str(provenance.get("independent_of", "")).lower():
        problems.append("provenance does not record independence from axe")
    check_count = sum(len(case.get("checks") or []) for case in dataset.get("cases", []))
    if check_count < 60:
        problems.append(f"dataset has {check_count} checks; at least 60 are required")
    if int(manifest.get("labelled_check_count") or 0) != check_count:
        problems.append("manifest check count does not match the dataset")
    return dataset, manifest, problems


async def _evaluate_browser(engine: str, dataset: dict[str, Any]) -> dict[str, Any]:
    fixture_dir = PROJECT_ROOT / "benchmark" / str(dataset.get("fixtures_dir") or "phase4_eval_fixtures")
    ruleset = str(dataset.get("default_ruleset") or "wcag2a,wcag2aa,wcag21a,wcag21aa,best-practice")
    browser = BrowserManager(headless=True, engine=engine)
    started = await browser.start()
    errors: list[str] = []
    version = "unknown"
    results: list[dict[str, Any]] = []
    if not started:
        return {
            "engine": engine,
            "status": "error",
            "version": None,
            "errors": [browser.last_error or f"{engine} did not start"],
            "results": [],
        }
    version = str(getattr(browser._browser, "version", "unknown"))
    try:
        for case in dataset.get("cases", []):
            html = (fixture_dir / str(case["file"])).read_text(encoding="utf-8")
            try:
                scan = await render_and_scan(
                    browser,
                    document=html,
                    ruleset=ruleset,
                    viewport=VIEWPORT,
                )
            except Exception as exc:  # noqa: BLE001 - recorded, not hidden
                errors.append(f"{case['id']}: {type(exc).__name__}: {exc}")
                for check in case.get("checks") or []:
                    results.append(
                        {
                            "case_id": case["id"],
                            "category": case.get("category"),
                            "rule_id": check["rule_id"],
                            "node": check["node"],
                            "expected": check["expected"],
                            "actual": "error",
                            "error": f"{type(exc).__name__}: {exc}",
                        }
                    )
                continue
            violation_targets: dict[str, list[Any]] = {}
            incomplete_targets: dict[str, list[Any]] = {}
            for violation in scan.violations:
                rid = str(violation.get("id") or "")
                for item in violation.get("nodes") or []:
                    violation_targets.setdefault(rid, []).append(item.get("target"))
            for incomplete in scan.incomplete:
                rid = str(incomplete.get("id") or "")
                for item in incomplete.get("nodes") or []:
                    incomplete_targets.setdefault(rid, []).append(item.get("target"))
            for check in case.get("checks") or []:
                rule_id = str(check["rule_id"])
                node = str(check["node"])
                if _node_matches(violation_targets.get(rule_id), node):
                    actual = "violation"
                elif _node_matches(incomplete_targets.get(rule_id), node):
                    actual = "incomplete"
                else:
                    actual = "not_reported"
                results.append(
                    {
                        "case_id": case["id"],
                        "category": case.get("category"),
                        "rule_id": rule_id,
                        "node": node,
                        "expected": check["expected"],
                        "actual": actual,
                        "evidence": check.get("evidence"),
                    }
                )
    finally:
        await browser.stop()
    return {"engine": engine, "status": "ran", "version": version, "errors": errors, "results": results}


def _score(results: list[dict[str, Any]]) -> dict[str, Any]:
    tp = fp = fn = tn = 0
    incomplete_excluded = 0
    ambiguous_total = ambiguous_incomplete = ambiguous_violation = ambiguous_not_reported = 0
    false_negatives: list[dict[str, Any]] = []
    false_positives: list[dict[str, Any]] = []
    errors = sum(1 for item in results if item.get("actual") == "error")
    by_category: dict[str, dict[str, int]] = {}
    for item in results:
        category = str(item.get("category") or "unknown")
        cat = by_category.setdefault(category, {"checks": 0, "tp": 0, "fp": 0, "fn": 0, "tn": 0})
        cat["checks"] += 1
        expected = item["expected"]
        actual = item["actual"]
        if expected == "violation":
            if actual == "violation":
                tp += 1
                cat["tp"] += 1
            else:
                fn += 1
                cat["fn"] += 1
                if actual == "incomplete":
                    incomplete_excluded += 1
                false_negatives.append(item)
        elif expected == "pass":
            if actual == "violation":
                fp += 1
                cat["fp"] += 1
                false_positives.append(item)
            elif actual == "incomplete" or actual == "error":
                incomplete_excluded += 1
            else:
                tn += 1
                cat["tn"] += 1
        elif expected in {"ambiguous", "incomplete"}:
            ambiguous_total += 1
            if actual == "incomplete":
                ambiguous_incomplete += 1
            elif actual == "violation":
                ambiguous_violation += 1
            else:
                ambiguous_not_reported += 1
    precision = tp / (tp + fp) if (tp + fp) else None
    recall = tp / (tp + fn) if (tp + fn) else None
    f1 = None
    if precision is not None and recall is not None and (precision + recall) > 0:
        f1 = 2 * precision * recall / (precision + recall)
    return {
        "scored_checks": tp + fp + fn + tn,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "precision_ci95": _wilson(tp, tp + fp),
        "recall_ci95": _wilson(tp, tp + fn),
        "incomplete_excluded": incomplete_excluded,
        "errors": errors,
        "ambiguous_or_incomplete_checks": {
            "total": ambiguous_total,
            "reported_incomplete": ambiguous_incomplete,
            "reported_violation": ambiguous_violation,
            "not_reported": ambiguous_not_reported,
        },
        "false_negatives": false_negatives,
        "false_positives": false_positives,
        "by_category": dict(sorted(by_category.items())),
    }


def render_summary(result: dict[str, Any]) -> str:
    lines = [
        "# Phase 4B independent detection validation",
        "",
        f"Generated: {result['generated_at']}",
        "",
        f"- Dataset: `{result['dataset']}` (`{result['dataset_sha256']}`)",
        f"- Manifest: `{result['manifest']}` — valid: {result['manifest_valid']}",
        f"- Labelled checks: {result['counts']['checks']} across {result['counts']['cases']} fixtures",
        f"- Categories: {', '.join(result['counts']['categories'])}",
        f"- Expected outcomes: {result['counts']['expected']}",
        f"- Fixtures unseen against frozen v1 and interaction sets: {result['fixture_independence']['independent_unseen']}",
    ]
    if result["problems"]:
        lines.append("- Manifest/provenance problems: " + "; ".join(result["problems"]))
    lines += ["", "## Detection accuracy by browser", ""]
    lines.append("| Browser | Version | Scored checks | TP | FP | FN | TN | Precision | Recall | F1 | Recall 95% CI | Incomplete excluded | Errors |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|")
    for engine in ("chromium", "firefox"):
        browser_result = result["browsers"][engine]
        score = browser_result["score"]
        ci = score["recall_ci95"]
        ci_text = f"{ci['lower']:.3f}–{ci['upper']:.3f}" if ci else "n/a"
        precision_text = f"{score['precision']:.3f}" if score["precision"] is not None else "n/a"
        recall_text = f"{score['recall']:.3f}" if score["recall"] is not None else "n/a"
        f1_text = f"{score['f1']:.3f}" if score["f1"] is not None else "n/a"
        lines.append(
            f"| {engine} | {browser_result['browser']['version']} | {score['scored_checks']} | {score['tp']} | {score['fp']} "
            f"| {score['fn']} | {score['tn']} | {precision_text} | {recall_text} "
            f"| {f1_text} | {ci_text} | {score['incomplete_excluded']} | {score['errors']} |"
        )
    lines += [
        "",
        "Ambiguous and incomplete labels are kept in a separate bucket and are not counted as confirmed passes or violations.",
        "",
        "## Ambiguous / incomplete labelled checks",
        "",
        "| Browser | Total | Report incomplete | Report violation | Not reported |",
        "|---|---:|---:|---:|---:|",
    ]
    for engine in ("chromium", "firefox"):
        bucket = result["browsers"][engine]["score"]["ambiguous_or_incomplete_checks"]
        lines.append(
            f"| {engine} | {bucket['total']} | {bucket['reported_incomplete']} | {bucket['reported_violation']} | {bucket['not_reported']} |"
        )
    lines += ["", "## Browser differences", ""]
    if result["browser_differences"]:
        lines.append("| Case | Rule | Node | Chromium | Firefox |")
        lines.append("|---|---|---|---|---|")
        for diff in result["browser_differences"]:
            lines.append(
                f"| `{diff['case_id']}` | `{diff['rule_id']}` | `{diff['node']}` | {diff['chromium']} | {diff['firefox']} |"
            )
    else:
        lines.append("No differences in detected states between Chromium and Firefox.")
    lines += ["", "## False negatives (Chromium)", ""]
    chromium_fn = result["browsers"]["chromium"]["score"]["false_negatives"]
    if chromium_fn:
        lines.append("| Case | Rule | Node | Expected | Actual | Evidence |")
        lines.append("|---|---|---|---|---|---|")
        for item in chromium_fn:
            lines.append(
                f"| `{item['case_id']}` | `{item['rule_id']}` | `{item['node']}` | {item['expected']} | {item['actual']} | {item.get('evidence') or ''} |"
            )
    else:
        lines.append("None.")
    lines += ["", "## ACT registry audit", ""]
    audit = result["act_registry"]
    lines.append(f"- Total rules: {audit['total_rules']}; missing metadata: {audit['missing_metadata'] or 'none'}")
    lines.append(f"- Official W3C ACT rules: {', '.join(audit['official_w3c_rules']) or 'none'}")
    lines.append(f"- Proposed W3C ACT rules: {', '.join(audit['proposed_w3c_rules']) or 'none'}")
    lines.append(f"- Internal AccessLens checks: {', '.join(audit['internal_accesslens_rules']) or 'none'}")
    lines += ["", "## Limitations", ""]
    for item in result["limitations"]:
        lines.append(f"- {item}")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Phase 4B independent detection validation")
    parser.add_argument("--report", default=str(REPORT_PATH))
    parser.add_argument("--summary", default=str(SUMMARY_PATH))
    args = parser.parse_args()

    dataset, manifest, problems = _validate_dataset()
    case_files = [str(case["file"]) for case in dataset["cases"]]
    fixture_dir = PROJECT_ROOT / "benchmark" / str(dataset.get("fixtures_dir"))
    current_hashes = {name: _sha256_file(fixture_dir / name) for name in case_files}
    frozen_hashes = {_sha256_file(p) for p in (PROJECT_ROOT / "benchmark" / "fixtures").glob("*.html")}
    interaction_hashes = {
        _sha256_file(p) for p in (PROJECT_ROOT / "benchmark" / "interaction_fixtures").glob("*.html")
    }

    async def _run() -> dict[str, dict[str, Any]]:
        out = {}
        for engine in ("chromium", "firefox"):
            browser_result = await _evaluate_browser(engine, dataset)
            out[engine] = {
                "browser": {
                    "engine": engine,
                    "status": browser_result["status"],
                    "version": browser_result["version"],
                    "errors": browser_result["errors"],
                },
                "score": _score(browser_result["results"]),
                "results": browser_result["results"],
            }
        return out

    browsers = asyncio.run(_run())
    chromium_by_key = {
        (item["case_id"], item["rule_id"], item["node"]): item["actual"]
        for item in browsers["chromium"]["results"]
    }
    differences = []
    for item in browsers["firefox"]["results"]:
        key = (item["case_id"], item["rule_id"], item["node"])
        if chromium_by_key.get(key) != item["actual"]:
            differences.append(
                {
                    "case_id": item["case_id"],
                    "rule_id": item["rule_id"],
                    "node": item["node"],
                    "expected": item["expected"],
                    "chromium": chromium_by_key.get(key),
                    "firefox": item["actual"],
                }
            )

    expected_counts: dict[str, int] = {}
    categories: set[str] = set()
    for case in dataset["cases"]:
        categories.add(str(case.get("category")))
        for check in case.get("checks") or []:
            expected_counts[check["expected"]] = expected_counts.get(check["expected"], 0) + 1
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": "benchmark/phase4_eval_dataset.json",
        "dataset_sha256": _sha256_file(DATASET_PATH),
        "manifest": "benchmark/phase4b_eval_manifest.json",
        "manifest_valid": not problems,
        "problems": problems,
        "provenance": dataset.get("provenance"),
        "counts": {
            "cases": len(dataset["cases"]),
            "checks": sum(len(case.get("checks") or []) for case in dataset["cases"]),
            "repair_specs": sum(len(case.get("repairs") or []) for case in dataset["cases"]),
            "categories": sorted(categories),
            "expected": dict(sorted(expected_counts.items())),
        },
        "fixture_independence": {
            "fixtures_dir": str(dataset.get("fixtures_dir")),
            "fixture_count": len(current_hashes),
            "independent_unseen": not (
                set(current_hashes.values()) & (frozen_hashes | interaction_hashes)
            )
            and not (
                set(current_hashes) & {p.name for p in (PROJECT_ROOT / "benchmark" / "fixtures").glob("*.html")}
            ),
        },
        "axe_version": AXE_VERSION,
        "browsers": browsers,
        "browser_differences": differences,
        "act_registry": audit_act_registry(),
        "limitations": [
            "This validation runs the pinned axe bundle used by AccessLens on labelled checks; it does not run the full API scan pipeline or the Playwright interaction probes on every fixture.",
            "Ground truth is hand-authored from WCAG/ARIA expectations, not from an external human evaluation.",
            "The dataset is small (64 checks, 15 fixtures); confidence intervals are wide.",
            "Ambiguous and incomplete labels are reported separately and excluded from the confusion matrix.",
            "Firefox and Chromium use the same pinned axe version; browser differences in rendered output are reported, not hidden.",
        ],
    }
    report_path = Path(args.report)
    summary_path = Path(args.summary)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    summary_path.write_text(render_summary(result), encoding="utf-8")
    for engine in ("chromium", "firefox"):
        score = browsers[engine]["score"]
        print(
            f"{engine}: {score['tp']}/{score['tp'] + score['fn']} violations detected, "
            f"precision={score['precision']:.3f} recall={score['recall']:.3f} f1={score['f1']:.3f}, "
            f"issues={len(problems)}",
            flush=True,
        )
    print(f"report: {report_path}")
    print(f"summary: {summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
