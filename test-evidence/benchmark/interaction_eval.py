"""Independent evaluation of the Phase 2B interaction fixtures.

This module is separate from the frozen v1/v2 axe benchmark. It runs the
labelled interaction fixtures through the real ``collect_interaction_scan``
pipeline in Chromium and Firefox, records per-check observed behaviour, and
scores confirmed-failure detection and manual-review routing per rule.

Results are always reported per source rule and per browser. Interaction results
are never merged into the axe confusion matrix.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_BACKEND = _PROJECT_ROOT / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from app.scanner.interaction import INTERACTION_RULES, VISUAL_FOCUS_RULES  # noqa: E402
from app.scanner.interaction_pipeline import collect_interaction_scan  # noqa: E402
from app.scanner.network_guard import block_everything  # noqa: E402

DATASET_PATH = _PROJECT_ROOT / "benchmark" / "interaction_dataset.json"
FIXTURE_DIR = _PROJECT_ROOT / "benchmark" / "interaction_fixtures"
REPORT_PATH = _PROJECT_ROOT / "benchmark" / "reports" / "interaction-report.json"
SUMMARY_PATH = _PROJECT_ROOT / "benchmark" / "reports" / "interaction-summary.md"
BROWSERS = ("chromium", "firefox")
ALL_RULES = INTERACTION_RULES + VISUAL_FOCUS_RULES


def load_interaction_dataset(path: Path | None = None) -> dict[str, Any]:
    target = path or DATASET_PATH
    return json.loads(Path(target).read_text(encoding="utf-8"))


def _is_manual(finding: dict[str, Any]) -> bool:
    return bool(finding.get("manual_review_required")) or str(
        finding.get("kind") or ""
    ) == "manual_review"


def _is_confirmed(finding: dict[str, Any]) -> bool:
    if _is_manual(finding):
        return False
    return bool(finding.get("confirmed_failure")) or str(
        finding.get("confidence") or ""
    ) == "high"


def _matches_node(finding: dict[str, Any], node: str) -> bool:
    if not node:
        return True
    evidence = finding.get("dom_evidence") or {}
    selector = str(finding.get("selector") or evidence.get("selector") or "").strip()
    target_id = str(evidence.get("target_id") or "").strip()
    trigger_id = str(evidence.get("trigger_id") or "").strip()
    node_key = str(finding.get("node_key") or "").strip()
    return (
        selector in {f"#{node}", node}
        or target_id == node
        or trigger_id == node
        or node_key == node
    )


def _flatten_payload(payload: dict[str, Any]) -> list[dict[str, Any]]:
    flat: list[dict[str, Any]] = []
    for finding in payload.get("findings") or []:
        if isinstance(finding, dict):
            flat.append({**finding, "category": "interaction"})
    visual = payload.get("visual_focus") or {}
    for finding in visual.get("findings") or []:
        if isinstance(finding, dict):
            flat.append({**finding, "category": "visual-focus"})
    return flat


def _metrics(tp: int, fp: int, fn: int, tn: int) -> dict[str, Any]:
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
        "checks": tp + fp + fn + tn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
    }


def _summarize_actual_status(findings: list[dict[str, Any]]) -> str:
    if any(_is_confirmed(item) for item in findings):
        return "confirmed"
    if any(_is_manual(item) for item in findings):
        return "manual_review"
    return "none"


def _finding_signature(findings: list[dict[str, Any]]) -> list[str]:
    return sorted(
        f"{item.get('rule_id')}::"
        f"{item.get('selector') or (item.get('dom_evidence') or {}).get('selector') or item.get('node_key')}::"
        f"{'manual' if _is_manual(item) else 'confirmed'}"
        for item in findings
    )


def score_interaction_runs(
    dataset: dict[str, Any], runs: list[dict[str, Any]]
) -> dict[str, Any]:
    """Score labelled interaction checks from recorded runs."""
    cases = {str(case.get("id")): case for case in dataset.get("cases") or []}
    browsers = sorted({str(run.get("browser") or "unknown") for run in runs})
    first_run: dict[tuple[str, str], dict[str, Any]] = {}
    runs_by_key: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for run in runs:
        case_id = str(run.get("case_id") or "")
        browser = str(run.get("browser") or "unknown")
        runs_by_key.setdefault((case_id, browser, ""), []).append(run)
        if int(run.get("repeat") or 1) == 1:
            first_run[(case_id, browser)] = run

    browser_reports: dict[str, Any] = {}
    for browser in browsers:
        counts: dict[str, dict[str, int]] = {}
        manual_routing = {
            "expected_manual": 0,
            "routed_manual": 0,
            "missed_manual": 0,
            "unexpected_manual": 0,
        }
        case_reports: list[dict[str, Any]] = []
        errors: list[dict[str, Any]] = []
        uncertainties: list[str] = []
        checks_status: dict[str, dict[str, int]] = {}

        def _bucket(rule_id: str) -> dict[str, int]:
            return counts.setdefault(rule_id, {"tp": 0, "fp": 0, "fn": 0, "tn": 0})

        for case_id, case in cases.items():
            run = first_run.get((case_id, browser))
            if run is None:
                errors.append({"case_id": case_id, "error": "No run was recorded."})
                continue
            if run.get("error"):
                errors.append({"case_id": case_id, "error": str(run["error"])})
                continue
            findings = list(run.get("findings") or [])
            for note in run.get("uncertainties") or []:
                if note not in uncertainties:
                    uncertainties.append(str(note))
            for rule_id, check in (run.get("checks_status") or {}).items():
                status = str((check or {}).get("status") or "unknown")
                bucket = checks_status.setdefault(str(rule_id), {})
                bucket[status] = bucket.get(status, 0) + 1

            check_reports: list[dict[str, Any]] = []
            for check in case.get("checks") or []:
                rule_id = str(check.get("rule_id") or "")
                node = str(check.get("node") or "")
                expected = str(check.get("expected") or "pass")
                matched = [
                    item
                    for item in findings
                    if str(item.get("rule_id") or "") == rule_id
                    and _matches_node(item, node)
                ]
                actual = _summarize_actual_status(matched)
                if expected == "confirmed":
                    if actual == "confirmed":
                        result = "tp"
                    else:
                        result = "fn"
                elif expected == "pass":
                    result = "fp" if actual == "confirmed" else "tn"
                    if actual == "manual_review" and result == "tn":
                        manual_routing["unexpected_manual"] += 1
                else:  # expected == "manual_review"
                    manual_routing["expected_manual"] += 1
                    if actual == "confirmed":
                        result = "fp"
                    else:
                        result = "tn"
                        if actual == "manual_review":
                            manual_routing["routed_manual"] += 1
                        else:
                            manual_routing["missed_manual"] += 1
                _bucket(rule_id)[result] += 1
                check_reports.append(
                    {
                        "rule_id": rule_id,
                        "node": node,
                        "expected": expected,
                        "actual": actual,
                        "result": result,
                        "expected_behavior": check.get("expected_behavior"),
                        "actual_observed_behavior": (
                            "; ".join(
                                " ".join(item.get("supporting_observations") or [])
                                or str(item.get("failure_summary") or "")
                                or str(item.get("rule_id"))
                                for item in matched
                            )
                            or "No finding observed for this rule and element."
                        ),
                        "dom_evidence": check.get("dom_evidence"),
                        "wcag_criterion": check.get("wcag_criterion"),
                        "review_status": check.get("review_status"),
                        "matched_findings": [
                            {
                                "rule_id": item.get("rule_id"),
                                "selector": item.get("selector")
                                or (item.get("dom_evidence") or {}).get("selector"),
                                "confidence": item.get("confidence"),
                                "manual_review_required": _is_manual(item),
                                "wcag_criterion": item.get("wcag_criterion"),
                                "supporting_observations": item.get(
                                    "supporting_observations"
                                ),
                            }
                            for item in matched
                        ],
                    }
                )
            case_reports.append(
                {
                    "case_id": case_id,
                    "title": case.get("title"),
                    "category": case.get("category"),
                    "expected_behavior": case.get("expected_behavior"),
                    "expected_status": case.get("expected_status"),
                    "dom_evidence": case.get("dom_evidence"),
                    "wcag_criterion": case.get("wcag_criterion"),
                    "review_status": case.get("review_status"),
                    "checks": check_reports,
                    "findings_count": len(findings),
                    "finding_signature": _finding_signature(findings),
                }
            )

        per_rule: dict[str, Any] = {}
        overall = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
        for rule_id in ALL_RULES:
            rule_counts = counts.get(rule_id)
            if rule_counts:
                per_rule[rule_id] = _metrics(**rule_counts)
                for key in overall:
                    overall[key] += rule_counts[key]
        for rule_id, rule_counts in counts.items():
            if rule_id not in per_rule:
                per_rule[rule_id] = _metrics(**rule_counts)
                for key in overall:
                    overall[key] += rule_counts[key]
        per_rule_values = [
            value
            for value in (
                per_rule[rule_id].get(metric)
                for metric in ("precision", "recall", "f1")
                for rule_id in per_rule
            )
            if value is not None
        ]

        def _mean_pair(metric: str) -> float | None:
            vals = [
                float(per_rule[r][metric])
                for r in per_rule
                if per_rule[r].get(metric) is not None
            ]
            return sum(vals) / len(vals) if vals else None

        # Repeatability across identical repeats for this browser.
        compared = 0
        repeatable = 0
        unstable: list[dict[str, Any]] = []
        for case_id in cases:
            case_runs = sorted(
                runs_by_key.get((case_id, browser, ""), []),
                key=lambda item: int(item.get("repeat") or 1),
            )
            if len(case_runs) < 2:
                continue
            compared += 1
            signatures = [
                _finding_signature(item.get("findings") or []) for item in case_runs
            ]
            had_error = any(item.get("error") for item in case_runs)
            if not had_error and all(sig == signatures[0] for sig in signatures):
                repeatable += 1
            else:
                unstable.append(
                    {
                        "case_id": case_id,
                        "reason": "scan error in a repeat" if had_error else "different findings across repeats",
                        "signatures": signatures,
                    }
                )

        browser_reports[browser] = {
            "metrics": overall,
            "overall": {
                **overall,
                "precision": _metrics(**overall).get("precision"),
                "recall": _metrics(**overall).get("recall"),
                "f1": _metrics(**overall).get("f1"),
            },
            "macro": {
                "precision": _mean_pair("precision"),
                "recall": _mean_pair("recall"),
                "f1": _mean_pair("f1"),
            },
            "per_rule": per_rule,
            "manual_routing": manual_routing,
            "checks_status": checks_status,
            "repeatability": {
                "compared_cases": compared,
                "repeatable_cases": repeatable,
                "rate": (repeatable / compared) if compared else None,
                "unstable": unstable,
            },
            "cases": case_reports,
            "errors": errors,
            "uncertainties": uncertainties,
        }

    # Browser consistency: compare first-run check statuses and finding sets.
    browser_differences: list[dict[str, Any]] = []
    if len(browsers) >= 2:
        left, right = browsers[0], browsers[1]
        for case_id, case in cases.items():
            left_run = first_run.get((case_id, left))
            right_run = first_run.get((case_id, right))
            if left_run is None or right_run is None:
                continue
            left_findings = left_run.get("findings") or []
            right_findings = right_run.get("findings") or []
            left_sig = _finding_signature(left_findings)
            right_sig = _finding_signature(right_findings)
            if left_sig != right_sig:
                browser_differences.append(
                    {
                        "case_id": case_id,
                        "kind": "finding_difference",
                        "left": left_sig,
                        "right": right_sig,
                    }
                )
            for check in case.get("checks") or []:
                rule_id = str(check.get("rule_id") or "")
                node = str(check.get("node") or "")
                left_actual = _summarize_actual_status(
                    [
                        item
                        for item in left_findings
                        if str(item.get("rule_id") or "") == rule_id
                        and _matches_node(item, node)
                    ]
                )
                right_actual = _summarize_actual_status(
                    [
                        item
                        for item in right_findings
                        if str(item.get("rule_id") or "") == rule_id
                        and _matches_node(item, node)
                    ]
                )
                if left_actual != right_actual:
                    browser_differences.append(
                        {
                            "case_id": case_id,
                            "rule_id": rule_id,
                            "node": node,
                            "kind": "check_status_difference",
                            "left": left_actual,
                            "right": right_actual,
                        }
                    )

    return {
        "dataset": {
            "cases": len(cases),
            "checks": sum(len(case.get("checks") or []) for case in cases.values()),
            "rules": sorted(
                {
                    str(check.get("rule_id") or "")
                    for case in cases.values()
                    for check in case.get("checks") or []
                }
            ),
        },
        "browsers": browser_reports,
        "browser_differences": browser_differences,
    }


async def _run_browser(
    browser_name: str,
    dataset: dict[str, Any],
    *,
    repeats: int = 2,
    fixture_dir: Path | None = None,
) -> dict[str, Any]:
    from playwright.async_api import async_playwright

    base = fixture_dir or FIXTURE_DIR
    pw = await async_playwright().start()
    try:
        launcher = getattr(pw, browser_name)
        browser = await launcher.launch(headless=True)
        version = browser.version
        runs: list[dict[str, Any]] = []
        try:
            for case in dataset.get("cases") or []:
                case_id = str(case.get("id") or "")
                html = (base / str(case.get("file") or "")).read_text(encoding="utf-8")
                for repeat in range(1, repeats + 1):
                    context = await browser.new_context(
                        viewport={"width": 1280, "height": 800}
                    )
                    page = await context.new_page()
                    try:
                        await block_everything(page)
                        await page.set_content(html, wait_until="load")
                        result = await collect_interaction_scan(page, html, axe_findings=[])
                        payload = result.to_run_payload()
                        runs.append(
                            {
                                "case_id": case_id,
                                "browser": browser_name,
                                "repeat": repeat,
                                "findings": _flatten_payload(payload),
                                "checks_status": payload.get("checks") or {},
                                "visual_checks_status": {
                                    key: value
                                    for key, value in (
                                        (payload.get("visual_focus") or {}).get("checks")
                                        or {}
                                    ).items()
                                },
                                "uncertainties": list(payload.get("uncertainties") or [])
                                + list(
                                    (payload.get("visual_focus") or {}).get(
                                        "uncertainties"
                                    )
                                    or []
                                ),
                                "error": None,
                            }
                        )
                    except Exception as exc:  # noqa: BLE001 - record and continue
                        runs.append(
                            {
                                "case_id": case_id,
                                "browser": browser_name,
                                "repeat": repeat,
                                "findings": [],
                                "checks_status": {},
                                "uncertainties": [],
                                "error": f"{type(exc).__name__}: {exc}",
                            }
                        )
                    finally:
                        await context.close()
        finally:
            await browser.close()
        return {
            "browser": browser_name,
            "status": "ran",
            "version": version,
            "runs": runs,
        }
    except Exception as exc:  # noqa: BLE001 - unsupported browser is recorded
        return {
            "browser": browser_name,
            "status": "unsupported",
            "version": None,
            "error": f"{type(exc).__name__}: {exc}",
            "runs": [],
        }
    finally:
        await pw.stop()


async def evaluate_interaction_fixtures(
    *,
    dataset_path: Path | None = None,
    browsers: tuple[str, ...] = BROWSERS,
    repeats: int = 2,
) -> dict[str, Any]:
    dataset = load_interaction_dataset(dataset_path)
    browser_results: list[dict[str, Any]] = []
    all_runs: list[dict[str, Any]] = []
    for browser_name in browsers:
        result = await _run_browser(browser_name, dataset, repeats=repeats)
        browser_results.append(result)
        all_runs.extend(result.get("runs") or [])
    scored = score_interaction_runs(dataset, all_runs)
    browser_meta = {
        item["browser"]: {
            "status": item["status"],
            "version": item.get("version"),
            "error": item.get("error"),
            "runs": len(item.get("runs") or []),
        }
        for item in browser_results
    }
    for browser_name, meta in browser_meta.items():
        if browser_name in scored["browsers"]:
            scored["browsers"][browser_name]["status"] = meta["status"]
            scored["browsers"][browser_name]["version"] = meta["version"]
            scored["browsers"][browser_name]["error"] = meta["error"]
        else:
            scored["browsers"][browser_name] = {
                "status": meta["status"],
                "version": meta["version"],
                "error": meta["error"],
                "metrics": {},
                "per_rule": {},
                "cases": [],
                "errors": [{"case_id": "*", "error": meta.get("error") or "unsupported"}],
                "uncertainties": [],
                "repeatability": {"compared_cases": 0, "repeatable_cases": 0, "rate": None, "unstable": []},
                "checks_status": {},
                "manual_routing": {"expected_manual": 0, "routed_manual": 0, "missed_manual": 0, "unexpected_manual": 0},
            }
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": scored["dataset"],
        "browsers": scored["browsers"],
        "browser_run_status": browser_meta,
        "browser_differences": scored["browser_differences"],
        "note": (
            "Interaction fixtures are independent of the frozen v1/v2 axe dataset. "
            "Confirmed-failure detection and manual-review routing are reported "
            "separately per browser and rule; interaction results are not merged "
            "with axe metrics."
        ),
    }


def _fmt(value: Any) -> str:
    if value is None:
        return "n/a"
    return f"{float(value):.3f}"


def _pct(value: Any) -> str:
    if value is None:
        return "n/a"
    return f"{float(value) * 100:.1f}%"


def render_interaction_summary(report: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append("# AccessLens Phase 2B interaction fixture report")
    lines.append("")
    lines.append(f"Generated: {report.get('generated_at', 'n/a')}")
    lines.append("")
    lines.append(
        f"- Fixtures: {(report.get('dataset') or {}).get('cases', 0)}; labelled checks: "
        f"{(report.get('dataset') or {}).get('checks', 0)}."
    )
    lines.append(
        "- Labels are independent of scanner output and separate from the frozen "
        "v1/v2 axe benchmark."
    )
    for browser, meta in (report.get("browser_run_status") or {}).items():
        lines.append(
            f"- Browser `{browser}`: status={meta.get('status')}, version={meta.get('version')}, "
            f"error={meta.get('error')}"
        )
    lines.append("")
    for browser, data in (report.get("browsers") or {}).items():
        lines.append(f"## Browser: {browser}")
        lines.append("")
        if data.get("status") not in {"ran", None}:
            lines.append(f"Browser did not run: {data.get('error')}")
            lines.append("")
            continue
        overall = data.get("overall") or data.get("metrics") or {}
        macro = data.get("macro") or {}
        lines.append(
            "Interaction-specific confirmed-failure scoring. Manual-review expectations "
            "count as non-confirmed negatives for precision/recall; routing is shown separately."
        )
        lines.append("")
        lines.append("| Scope | TP | FP | FN | TN | Precision | Recall | F1 |")
        lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
        lines.append(
            f"| **Overall** | {overall.get('tp', 0)} | {overall.get('fp', 0)} | "
            f"{overall.get('fn', 0)} | {overall.get('tn', 0)} | "
            f"{_fmt(overall.get('precision'))} | {_fmt(overall.get('recall'))} | "
            f"{_fmt(overall.get('f1'))} |"
        )
        lines.append(
            f"| **Macro** | {overall.get('tp', 0)} | {overall.get('fp', 0)} | "
            f"{overall.get('fn', 0)} | {overall.get('tn', 0)} | "
            f"{_fmt(macro.get('precision'))} | {_fmt(macro.get('recall'))} | "
            f"{_fmt(macro.get('f1'))} |"
        )
        for rule_id, metrics in (data.get("per_rule") or {}).items():
            lines.append(
                f"| `{rule_id}` | {metrics.get('tp', 0)} | {metrics.get('fp', 0)} | "
                f"{metrics.get('fn', 0)} | {metrics.get('tn', 0)} | "
                f"{_fmt(metrics.get('precision'))} | {_fmt(metrics.get('recall'))} | "
                f"{_fmt(metrics.get('f1'))} |"
            )
        lines.append("")
        routing = data.get("manual_routing") or {}
        repeat = data.get("repeatability") or {}
        lines.append(
            f"- Manual-review checks expected: {routing.get('expected_manual', 0)}; "
            f"routed to manual review: {routing.get('routed_manual', 0)}; "
            f"missed: {routing.get('missed_manual', 0)}; "
            f"unexpected manual-review findings on pass checks: {routing.get('unexpected_manual', 0)}."
        )
        lines.append(
            f"- Repeatability: {repeat.get('repeatable_cases', 0)} of "
            f"{repeat.get('compared_cases', 0)} fixtures produced identical findings "
            f"({_pct(repeat.get('rate'))})."
        )
        lines.append("")
        lines.append("### Check statuses")
        lines.append("")
        lines.append("| Rule | Status counts |")
        lines.append("|---|---|")
        for rule_id, statuses in (data.get("checks_status") or {}).items():
            lines.append(
                f"| `{rule_id}` | "
                + ", ".join(f"{key}={value}" for key, value in sorted(statuses.items()))
                + " |"
            )
        lines.append("")
        if data.get("uncertainties"):
            lines.append("### Uncertainties recorded")
            lines.append("")
            for note in data.get("uncertainties") or []:
                lines.append(f"- {note}")
            lines.append("")
        if data.get("errors"):
            lines.append("### Errors")
            lines.append("")
            for item in data.get("errors") or []:
                lines.append(f"- `{item.get('case_id')}`: {item.get('error')}")
            lines.append("")
        lines.append("### Per-fixture expected and observed")
        lines.append("")
        lines.append("| Fixture | Rule | Element | Expected | Actual | Result | Expected behaviour | Actual observed behaviour | Review |")
        lines.append("|---|---|---|---|---|---|---|---|---|")
        for case in data.get("cases") or []:
            for check in case.get("checks") or []:
                lines.append(
                    f"| `{case.get('case_id')}` | `{check.get('rule_id')}` | "
                    f"`{check.get('node')}` | {check.get('expected')} | {check.get('actual')} | "
                    f"{check.get('result')} | {str(check.get('expected_behavior') or '').replace('|', '\\\\|')} | "
                    f"{str(check.get('actual_observed_behavior') or '').replace('|', '\\\\|')[:240]} | "
                    f"{check.get('review_status')} |"
                )
        lines.append("")

    differences = report.get("browser_differences") or []
    lines.append("## Browser differences")
    lines.append("")
    if not differences:
        lines.append("No differences in findings or check outcomes between browsers.")
    else:
        lines.append("| Fixture | Rule | Element | Kind | Chromium | Firefox |")
        lines.append("|---|---|---|---|---|---|")
        for item in differences:
            lines.append(
                f"| `{item.get('case_id')}` | `{item.get('rule_id') or ''}` | "
                f"`{item.get('node') or ''}` | {item.get('kind')} | "
                f"{str(item.get('left')).replace('|', '\\\\|')} | "
                f"{str(item.get('right')).replace('|', '\\\\|')} |"
            )
    lines.append("")
    lines.append("## Limitations")
    lines.append("")
    lines.append(
        "- Visual focus indicator checks read computed styles only. Pseudo-element and "
        "background-image indicators, indicator thickness and adjacent-colour rules "
        "stay manual review."
    )
    lines.append(
        "- Form validation observation is DOM-only after a prevented submit; native, "
        "server-side and network-driven validation are recorded as uncertainty."
    )
    lines.append(
        "- Probes are bounded: up to 60 Tab presses, 3 dialog triggers, 3 forms, "
        "3 safe controls and 25 visual-focus stops."
    )
    lines.append(
        "- Browser version differences can change native dialog focus and Escape "
        "behaviour; differences are reported per fixture, not assumed."
    )
    lines.append("")
    return "\n".join(lines)


async def _main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", default=str(DATASET_PATH))
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--browsers", default="chromium,firefox")
    parser.add_argument("--report", default=str(REPORT_PATH))
    parser.add_argument("--summary", default=str(SUMMARY_PATH))
    args = parser.parse_args()
    browsers = tuple(item.strip() for item in args.browsers.split(",") if item.strip())
    report = await evaluate_interaction_fixtures(
        dataset_path=Path(args.dataset), browsers=browsers, repeats=args.repeats
    )
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    summary = render_interaction_summary(report)
    Path(args.summary).write_text(summary, encoding="utf-8")
    for browser, data in report["browsers"].items():
        overall = data.get("overall") or {}
        print(
            browser,
            "status=", data.get("status"),
            "TP/FP/FN/TN=",
            overall.get("tp"), overall.get("fp"), overall.get("fn"), overall.get("tn"),
            "repeatability=", (data.get("repeatability") or {}).get("rate"),
        )
    print("report:", report_path, "summary:", args.summary)


if __name__ == "__main__":
    asyncio.run(_main())
