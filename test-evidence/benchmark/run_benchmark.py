"""Benchmark CLI: run detection + repair observations, write the report and
the readable summary, compare to the recorded baseline.

Detection: repeats per case as configured.
Repair: each spec is run ``repair_repeats`` times so patch-generation, target
identification, resolution and preservation can be checked for repeatability.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import benchmark.evaluator as evaluator

_project_root = str(Path(__file__).parent.parent)
sys.path.insert(0, _project_root)
sys.path.insert(0, str(Path(_project_root) / "backend"))

from benchmark.runner import run_detection_case, run_repair_case
from benchmark.deterministic_eval import evaluate_deterministic_fixtures
from benchmark.interaction_eval import evaluate_interaction_fixtures, render_interaction_summary
from app.scanner.browser import BrowserManager

SETTINGS = {
    "default_ruleset": "wcag2a,wcag2aa,wcag21a,wcag21aa,best-practice",
    "repeats": 2,
    "repair_repeats": 1,
    "browser": "headless Chromium via Playwright",
    "repair_provider": "null",
    "repair_mode": "minimal",
    "compare_pipelines": False,
    "context_aware_provider": "null",
}

BROWSER_INFO = {
    "driver": "Playwright Python",
    "driver_version": "1.65.3",
    "chromium_version": "159.0.8154.6",
    "headless": True,
    "note": "Single browser in this baseline. No browser-specific comparison yet.",
}

logging.basicConfig(level=logging.INFO, format="%(message)s")


def _main(paths):
    raw = json.loads(Path(paths.dataset).read_text(encoding="utf-8"))
    case_list = raw.get("cases") or []
    dataset = {
        "version": raw.get("version", 1),
        "cases": case_list,
        "default_ruleset": SETTINGS["default_ruleset"],
    }
    composition = evaluator.dataset_composition(dataset)

    # Allow CLI overrides
    repeats = paths.repeats or SETTINGS["repeats"]
    repair_repeats = paths.repair_repeats if paths.repair_repeats is not None else SETTINGS["repair_repeats"]

    async def _run_all():
        browser_mgr = BrowserManager(headless=True)
        started = await browser_mgr.start()
        if not started:
            raise RuntimeError("Chromium did not start; cannot run the benchmark.")
        try:
            runs = []
            for case in case_list:
                cid = str(case["id"])
                for repeat in range(1, repeats + 1):
                    passed = await run_detection_case(browser_mgr, cid, case, repeat=repeat)
                    passed["browser"] = BROWSER_INFO
                    runs.append(passed)
                    print("scan", cid, repeat, "ok" if passed["error"] is None else passed["error"])
            detection_result = evaluator.score_detection(dataset, runs)

            repair_observations = []
            for case in case_list:
                for repair in case.get("repairs", []):
                    for repeat in range(1, repair_repeats + 1):
                        obs = await run_repair_case(browser_mgr, case, repair)
                        obs["repeat"] = repeat
                        obs["browser"] = BROWSER_INFO
                        repair_observations.append(obs)
                    cid = str(case["id"])
                    rid = str(repair.get("rule_id") or "")
                    node = str(repair.get("node") or "")
                    print("repair", cid, rid, node, "specs:", repair_repeats)
            repair_result = evaluator.score_repairs(repair_observations)
            return detection_result, repair_result
        finally:
            await browser_mgr.stop()

    detection_result, repair_result = asyncio.run(_run_all())

    interaction_fixtures = None
    if not getattr(paths, "skip_interaction", False):
        browsers = tuple(
            item.strip()
            for item in str(getattr(paths, "interaction_browsers", "chromium,firefox")).split(",")
            if item.strip()
        )
        try:
            interaction_fixtures = asyncio.run(
                evaluate_interaction_fixtures(
                    browsers=browsers, repeats=max(1, min(int(repeats), 2))
                )
            )
        except Exception as exc:  # noqa: BLE001 - keep the frozen benchmark alive
            interaction_fixtures = {
                "error": f"{type(exc).__name__}: {exc}",
                "browsers": {},
                "dataset": {"cases": 0, "checks": 0, "rules": []},
            }

    report = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "metadata": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "axe_version": "4.14.1",
            "browser": f"{BROWSER_INFO['driver']} {BROWSER_INFO['driver_version']} "
            f"(Chromium {BROWSER_INFO['chromium_version']}, "
            f"headless={BROWSER_INFO['headless']})",
            "browser_detail": BROWSER_INFO,
            "repeats": repeats,
            "repair_repeats": repair_repeats,
            "default_ruleset": SETTINGS["default_ruleset"],
            "repair_provider": SETTINGS["repair_provider"],
            "repair_mode": SETTINGS["repair_mode"],
            "baseline_compared": False,
        },
        "dataset": {
            "composition": composition,
            "version": raw.get("version", 1),
        },
        "detection": detection_result,
        "repairs": repair_result,
        "deterministic_fixtures": evaluate_deterministic_fixtures(),
        "interaction_fixtures": interaction_fixtures,
        "regressions": [],
    }

    baseline_path = Path(paths.baseline)
    if baseline_path.exists():
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        baseline_extracted = evaluator.extract_baseline(report)
        baseline_comp = evaluator.compare_baseline(baseline_extracted, report)
        report["regressions"] = baseline_comp
        report["metadata"]["baseline_compared"] = True
        print("regressions:", len(baseline_comp))
        for r in baseline_comp:
            print("  ", r.get("scope"), r.get("metric"), r.get("message"))
    else:
        print("baseline missing:", paths.baseline)

    report_path = Path(paths.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    json.dump(report, report_path.open("w", encoding="utf-8"), indent=2, ensure_ascii=False)
    deterministic_path = report_path.parent / "deterministic-fixtures.json"
    deterministic_path.write_text(
        json.dumps(report["deterministic_fixtures"], indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    if interaction_fixtures and "error" not in interaction_fixtures:
        (report_path.parent / "interaction-report.json").write_text(
            json.dumps(interaction_fixtures, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        (report_path.parent / "interaction-summary.md").write_text(
            render_interaction_summary(interaction_fixtures), encoding="utf-8"
        )
    summary = evaluator.render_summary(report)
    Path(paths.summary).write_text(summary, encoding="utf-8")
    print("report:", report_path, "summary:", paths.summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", default="benchmark/dataset.json")
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--repair-repeats", type=int, default=3)
    parser.add_argument("--baseline", default="benchmark/baseline.frozen.v1.json")
    parser.add_argument("--report", default="benchmark/reports/benchmark-report.json")
    parser.add_argument("--summary", default="benchmark/reports/summary.md")
    parser.add_argument("--interaction-browsers", default="chromium,firefox")
    parser.add_argument("--skip-interaction", action="store_true")
    args = parser.parse_args()
    _main(args)
