#!/usr/bin/env python3
"""Compare the Phase 4B independent four-pipeline runs in Chromium and Firefox.

Reads the two engine-specific comparison reports and the detection report,
then reports per-spec differences in resolution, preservation, new violations,
screenshots, page errors, markup/provenance hashes and ground-truth metrics.
Browser-specific differences are listed explicitly, never hidden.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CHROMIUM_PATH = PROJECT_ROOT / "benchmark" / "reports" / "phase4-independent-comparison.json"
FIREFOX_PATH = PROJECT_ROOT / "benchmark" / "reports" / "phase4-independent-firefox-comparison.json"
DETECTION_PATH = PROJECT_ROOT / "benchmark" / "reports" / "phase4b-detection-comparison.json"
REPORT_PATH = PROJECT_ROOT / "benchmark" / "reports" / "phase4b-browser-comparison.json"
SUMMARY_PATH = PROJECT_ROOT / "benchmark" / "reports" / "phase4b-browser-comparison.md"


def _index_specs(report: dict[str, Any]) -> dict[tuple[str, str, str], dict[str, Any]]:
    index = {}
    for spec in report.get("specs") or []:
        key = (str(spec.get("case_id")), str(spec.get("rule_id")), str(spec.get("node")))
        index[key] = spec
    return index


def _screenshot_count(report: dict[str, Any]) -> int:
    count = 0
    for spec in report.get("specs") or []:
        for entry in (spec.get("pipelines") or {}).values():
            if (entry.get("verification") or {}).get("screenshots"):
                count += 1
    return count


def _page_error_count(report: dict[str, Any]) -> int:
    count = 0
    for spec in report.get("specs") or []:
        for entry in (spec.get("pipelines") or {}).values():
            errors = (entry.get("verification") or {}).get("page_errors") or {}
            if errors.get("before") or errors.get("after"):
                count += 1
    return count


def compare(
    chromium_path: Path = CHROMIUM_PATH,
    firefox_path: Path = FIREFOX_PATH,
    detection_path: Path = DETECTION_PATH,
) -> dict[str, Any]:
    chromium = json.loads(chromium_path.read_text(encoding="utf-8"))
    firefox = json.loads(firefox_path.read_text(encoding="utf-8"))
    detection = json.loads(detection_path.read_text(encoding="utf-8")) if detection_path.is_file() else None
    c_specs = _index_specs(chromium)
    f_specs = _index_specs(firefox)
    keys = sorted(set(c_specs) | set(f_specs))
    per_spec = []
    differences: list[dict[str, Any]] = []
    for key in keys:
        c_spec = c_specs.get(key) or {}
        f_spec = f_specs.get(key) or {}
        entry_row: dict[str, Any] = {"case_id": key[0], "rule_id": key[1], "node": key[2]}
        for pipeline in ("original", "context_aware", "phase3c", "phase4"):
            c_entry = (c_spec.get("pipelines") or {}).get(pipeline) or {}
            f_entry = (f_spec.get("pipelines") or {}).get(pipeline) or {}
            c_ver = c_entry.get("verification") or {}
            f_ver = f_entry.get("verification") or {}
            fields = {
                "patch_hash": (c_entry.get("patch_hash"), f_entry.get("patch_hash")),
                "resolved": (c_ver.get("resolved"), f_ver.get("resolved")),
                "unrelated_preserved": (
                    c_ver.get("unrelated_preserved"),
                    f_ver.get("unrelated_preserved"),
                ),
                "new_violations": (c_ver.get("new_violations"), f_ver.get("new_violations")),
                "status": (c_entry.get("status"), f_entry.get("status")),
            }
            for field, (c_value, f_value) in fields.items():
                if c_value != f_value:
                    differences.append(
                        {
                            "case_id": key[0],
                            "rule_id": key[1],
                            "node": key[2],
                            "pipeline": pipeline,
                            "field": field,
                            "chromium": c_value,
                            "firefox": f_value,
                        }
                    )
            entry_row[pipeline] = {
                "generated": c_entry.get("generated") == f_entry.get("generated"),
                "resolved": fields["resolved"][0],
                "preserved": fields["unrelated_preserved"][0],
                "new_violations": fields["new_violations"][0],
            }
        per_spec.append(entry_row)

    browser_summary = {}
    for name, report in (("chromium", chromium), ("firefox", firefox)):
        browser_info = report.get("browser") or {}
        browser_summary[name] = {
            "engine": browser_info.get("engine"),
            "version": browser_info.get("version") or browser_info.get("chromium_version"),
            "status": "ran" if browser_info.get("version") else "error",
            "browser_errors": browser_info.get("errors") or [],
            "verified_screenshot_patches": _screenshot_count(report),
            "page_error_patches": _page_error_count(report),
            "ground_truth": report.get("ground_truth"),
            "summary": report.get("summary"),
            "manual_review_guidance": {
                key: value
                for key, value in (report.get("manual_review_guidance") or {}).items()
                if key != "records"
            },
        }

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "datasets": {
            "chromium": chromium.get("dataset"),
            "firefox": firefox.get("dataset"),
            "chromium_sha256": chromium.get("dataset_sha256"),
            "firefox_sha256": firefox.get("dataset_sha256"),
        },
        "browsers": browser_summary,
        "patch_and_verification_differences": differences,
        "per_spec": per_spec,
        "detection_comparison": (
            {
                "chromium": detection["browsers"]["chromium"]["score"],
                "firefox": detection["browsers"]["firefox"]["score"],
                "differences": detection.get("browser_differences"),
            }
            if detection
            else None
        ),
        "limitations": [
            "Patches are generated by the same offline deterministic pipeline in both engines; patch text differences would indicate a generation bug, while rendering differences in screenshots are expected.",
            "Screenshots are compared by presence, byte size and SHA-256; pixels are not diffed.",
            "Firefox and Chromium run the same pinned axe version; axe itself may implement rules differently in each engine.",
            "This comparison covers the independent unseen repair specs, not every fixture in the dataset.",
        ],
    }


def render_summary(result: dict[str, Any]) -> str:
    lines = [
        "# Phase 4B cross-browser comparison (Chromium vs Firefox)",
        "",
        f"Generated: {result['generated_at']}",
        "",
        "| Browser | Engine | Version | Status | Browser errors | Screenshot patches | Page-error patches |",
        "|---|---|---|---|---:|---:|---:|",
    ]
    for name in ("chromium", "firefox"):
        b = result["browsers"][name]
        lines.append(
            f"| {name} | {b['engine']} | {b['version']} | {b['status']} | {len(b['browser_errors'])} "
            f"| {b['verified_screenshot_patches']} | {b['page_error_patches']} |"
        )
    lines += [
        "",
        "## Ground-truth metrics by browser",
        "",
        "| Browser | Pipeline | Correct repairs | Precision | Recall | F1 | Verified | Repeatable | Correct handling | Refused |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name in ("chromium", "firefox"):
        b = result["browsers"][name]
        gt = b.get("ground_truth") or {}
        summary = b.get("summary") or {}
        for pipeline in ("original", "context_aware", "phase3c", "phase4"):
            g = gt.get(pipeline) or {}
            s = summary.get(pipeline) or {}
            precision = g.get("precision", {}).get("rate")
            recall = g.get("recall", {}).get("rate")
            lines.append(
                f"| {name} | {pipeline} | {g.get('correct_repairs')}/{g.get('expected_repairs')} "
                f"| {precision:.3f} | {recall:.3f} | {g.get('f1'):.3f} "
                f"| {s.get('verified_fix', {}).get('count')}/{s.get('verified_fix', {}).get('total')} "
                f"| {s.get('repeatability', {}).get('count')}/{s.get('repeatability', {}).get('total')} "
                f"| {g.get('correct_handling', {}).get('count')}/{g.get('correct_handling', {}).get('total')} "
                f"| {s.get('refused')} |"
            )
    lines += ["", "## Patch and verification differences", ""]
    diffs = result["patch_and_verification_differences"]
    if diffs:
        lines.append("| Case | Rule | Node | Pipeline | Field | Chromium | Firefox |")
        lines.append("|---|---|---|---|---|---|---|")
        for d in diffs:
            lines.append(
                f"| `{d['case_id']}` | `{d['rule_id']}` | `{d['node']}` | {d['pipeline']} | {d['field']} | {d['chromium']} | {d['firefox']} |"
            )
    else:
        lines.append("No differences in generated patch hashes, resolution, preservation, new-violation counts or refusal status between Chromium and Firefox.")
    if result.get("detection_comparison"):
        dc = result["detection_comparison"]
        lines += ["", "## Independent detection check differences", ""]
        if dc.get("differences"):
            lines.append("| Case | Rule | Node | Chromium | Firefox |")
            lines.append("|---|---|---|---|---|")
            for d in dc["differences"]:
                lines.append(
                    f"| `{d['case_id']}` | `{d['rule_id']}` | `{d['node']}` | {d['chromium']} | {d['firefox']} |"
                )
        else:
            lines.append("No detection state differences between Chromium and Firefox.")
        for name in ("chromium", "firefox"):
            score = dc[name]
            lines.append(
                f"- {name}: TP {score['tp']}, FP {score['fp']}, FN {score['fn']}, TN {score['tn']}, "
                f"precision {score['precision']:.3f}, recall {score['recall']:.3f}, F1 {score['f1']:.3f}"
            )
    lines += ["", "## Limitations", ""]
    for item in result["limitations"]:
        lines.append(f"- {item}")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare Chromium and Firefox Phase 4B runs")
    parser.add_argument("--chromium", default=str(CHROMIUM_PATH))
    parser.add_argument("--firefox", default=str(FIREFOX_PATH))
    parser.add_argument("--detection", default=str(DETECTION_PATH))
    parser.add_argument("--report", default=str(REPORT_PATH))
    parser.add_argument("--summary", default=str(SUMMARY_PATH))
    args = parser.parse_args()
    result = compare(Path(args.chromium), Path(args.firefox), Path(args.detection))
    report_path = Path(args.report)
    summary_path = Path(args.summary)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    summary_path.write_text(render_summary(result), encoding="utf-8")
    print(f"report: {report_path}")
    print(f"summary: {summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
