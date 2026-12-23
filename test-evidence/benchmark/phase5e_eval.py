#!/usr/bin/env python3
"""Phase 5E independent accessibility evaluation (detection + repair + refusal).

Evaluates the Phase 5E dataset using the real AccessLens sandbox,
pinned axe-core bundle, NullProvider / RepairStrategyEngine, and installed
Google Chrome (primary) or bundled Chromium.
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

from app.ai.base import RepairContext, RepairNode, RepairRequest  # noqa: E402
from app.ai.errors import AIInvalidOutputError, AIUnavailableError  # noqa: E402
from app.ai.providers.null_provider import NullProvider  # noqa: E402
from app.repair.context import build_enriched_context  # noqa: E402
from app.repair.verification_engine import verify_semantic_repair  # noqa: E402
from app.scanner.axe_runner import AXE_BUNDLE, AXE_VERSION  # noqa: E402
from app.scanner.browser import BrowserManager  # noqa: E402
from app.scanner.network_guard import block_everything  # noqa: E402
from app.scanner.node_context import complete_markup, document_root_tag  # noqa: E402
from app.scanner.page_capture import dismiss_dialogs  # noqa: E402
from app.scanner.sandbox import SandboxPatch, apply_patch_to_document, render_and_scan  # noqa: E402
from benchmark.runner import _preserved_unrelated, _target_resolved  # noqa: E402

DATASET_PATH = PROJECT_ROOT / "benchmark" / "phase5e_eval_dataset.json"
MANIFEST_PATH = PROJECT_ROOT / "benchmark" / "phase5e_eval_manifest.json"
REPORT_JSON_PATH = PROJECT_ROOT / "benchmark" / "reports" / "phase5e-evaluation.json"
REPORT_MD_PATH = PROJECT_ROOT / "benchmark" / "reports" / "phase5e-evaluation.md"
VIEWPORT = {"width": 1280, "height": 800}
REPEATS = 3


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _wilson(successes: int, trials: int, z: float = 1.96) -> dict[str, float] | None:
    if trials == 0:
        return None
    p = successes / trials
    denom = 1 + z * z / trials
    center = (p + z * z / (2 * trials)) / denom
    half = (z / denom) * (p * (1 - p) / trials + z * z / (4 * trials * trials)) ** 0.5
    return {
        "proportion": round(p, 4),
        "lower": round(max(0.0, center - half), 4),
        "upper": round(min(1.0, center + half), 4),
    }


def _node_matches(targets: Any, node: str) -> bool:
    if not isinstance(targets, list):
        return False
    for target in targets:
        if isinstance(target, (list, tuple)):
            if _node_matches(list(target), node):
                return True
            continue
        if isinstance(target, str):
            if target == node or target.strip(".#") == node or target == f"#{node}":
                return True
    return False


def validate_phase5e_dataset() -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    dataset = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    problems: list[str] = []

    if _sha256_file(DATASET_PATH) != manifest.get("dataset_sha256"):
        problems.append("dataset SHA-256 does not match manifest")

    fixture_dir = PROJECT_ROOT / "benchmark" / str(dataset.get("fixtures_dir") or "phase5e_eval_fixtures")
    prior_hashes: set[str] = set()
    prior_names: set[str] = set()
    for folder in ("fixtures", "interaction_fixtures", "phase4_eval_fixtures", "phase5d_eval_fixtures"):
        d = PROJECT_ROOT / "benchmark" / folder
        if d.exists():
            for p in d.glob("*.html"):
                prior_names.add(p.name)
                prior_hashes.add(_sha256_file(p))

    seen: set[str] = set()
    for case in dataset.get("cases", []):
        name = str(case.get("file") or "")
        path = fixture_dir / name
        if not path.is_file():
            problems.append(f"missing fixture {name}")
            continue
        digest = _sha256_file(path)
        if case.get("fixture_sha256") != digest:
            problems.append(f"fixture_sha256 mismatch for {name}")
        if manifest.get("fixture_hashes", {}).get(name) != digest:
            problems.append(f"manifest fixture_hashes mismatch for {name}")
        if digest in prior_hashes or name in prior_names:
            problems.append(f"fixture {name} overlaps prior dataset")
        if digest in seen:
            problems.append(f"duplicate fixture hash for {name}")
        seen.add(digest)

    if len(dataset.get("cases", [])) < 30:
        problems.append("fewer than 30 fixtures")
    return dataset, manifest, problems


def _prf(tp: int, fp: int, fn: int) -> dict[str, Any]:
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "recall_ci_95": _wilson(tp, tp + fn),
    }


async def _locate_node_evidence(
    browser: BrowserManager, html: str, ruleset: str, rule_id: str, node: str
) -> dict[str, Any]:
    ctx = await browser.new_context(viewport=VIEWPORT)
    page = await ctx.new_page()
    try:
        await dismiss_dialogs(page)
        await block_everything(page)
        await page.set_content(html, wait_until="load")
        await page.add_script_tag(path=str(AXE_BUNDLE))
        payload = await page.evaluate(
            """async (options) => {
              const res = await window.axe.run(document, {
                runOnly: { type: 'tag', values: options.tags },
                resultTypes: ['violations', 'incomplete'],
                reporter: 'v2',
              });
              return { violations: res.violations, incomplete: res.incomplete };
            }""",
            {"tags": [t.strip() for t in ruleset.split(",") if t.strip()]},
        )
        for bucket in ("violations", "incomplete"):
            for item in payload.get(bucket, []):
                if item.get("id") != rule_id:
                    continue
                for n in item.get("nodes", []):
                    targets = n.get("target") or []
                    is_html_target = targets == ["html"] and f'id="{node}"' in html
                    if _node_matches(targets, node) or is_html_target:
                        raw_html = n.get("html") or ""
                        return {
                            "target_selector": "html" if is_html_target else f"#{node}",
                            "html_snippet": complete_markup(raw_html) if raw_html else f'<div id="{node}"></div>',
                            "failure_summary": n.get("failureSummary") or item.get("help") or rule_id,
                            "help": item.get("help") or rule_id,
                            "help_url": item.get("helpUrl") or "",
                            "wcag_tags": item.get("tags") or [],
                        }
        outer = await page.locator(f"#{node}").evaluate("el => el.outerHTML")
    finally:
        await ctx.close()

    return {
        "target_selector": f"#{node}",
        "html_snippet": outer or f'<div id="{node}"></div>',
        "failure_summary": rule_id,
        "help": rule_id,
        "help_url": "",
        "wcag_tags": [],
    }


async def evaluate_phase5e(engine: str = "chromium", channel: str | None = "chrome") -> dict[str, Any]:
    dataset, manifest, problems = validate_phase5e_dataset()
    if problems:
        raise RuntimeError(f"Phase 5E dataset validation failed: {problems}")

    fixture_dir = PROJECT_ROOT / "benchmark" / str(dataset.get("fixtures_dir") or "phase5e_eval_fixtures")
    ruleset = str(dataset.get("default_ruleset") or "wcag2a,wcag2aa,wcag21a,wcag21aa,best-practice")

    browser = BrowserManager(headless=True, engine=engine, channel=channel)
    started = await browser.start()
    if not started:
        raise RuntimeError(f"Browser failed to start (engine={engine}, channel={channel}): {browser.last_error}")

    browser_version = browser._browser.version if browser._browser else "unknown"
    provider = NullProvider()

    tp = fp = fn = tn = 0
    ambiguous_checks: list[dict[str, Any]] = []
    incomplete_checks: list[dict[str, Any]] = []
    by_category: dict[str, dict[str, int]] = {}
    by_rule: dict[str, dict[str, int]] = {}
    detection_details: list[dict[str, Any]] = []

    repair_results: list[dict[str, Any]] = []
    correct_repairs = incorrect_repairs = correct_refusals = incorrect_refusals = 0
    total_new_violations = 0
    repeatable_specs = 0

    try:
        for case in dataset["cases"]:
            case_id = case["id"]
            category = case["category"]
            html = (fixture_dir / case["file"]).read_text(encoding="utf-8")
            scan = await render_and_scan(browser, document=html, ruleset=ruleset, viewport=VIEWPORT)

            violated: set[tuple[str, str]] = set()
            inc_set: set[tuple[str, str]] = set()
            for v in scan.violations:
                rid = v.get("id", "")
                for n in v.get("nodes", []):
                    for t in n.get("target", []):
                        if isinstance(t, str):
                            violated.add((rid, t.strip(".#")))
            for inc in scan.incomplete:
                rid = inc.get("id", "")
                for n in inc.get("nodes", []):
                    for t in n.get("target", []):
                        if isinstance(t, str):
                            inc_set.add((rid, t.strip(".#")))

            for chk in case.get("checks", []):
                rid = chk["rule_id"]
                node = chk["node"]
                expected = chk["expected"]
                observed_violation = (rid, node) in violated
                observed_incomplete = (rid, node) in inc_set

                if expected == "ambiguous":
                    ambiguous_checks.append(
                        {"case_id": case_id, "rule_id": rid, "node": node, "observed_violation": observed_violation}
                    )
                    continue
                if expected == "incomplete":
                    incomplete_checks.append(
                        {
                            "case_id": case_id,
                            "rule_id": rid,
                            "node": node,
                            "observed_violation": observed_violation,
                            "observed_incomplete": observed_incomplete,
                        }
                    )
                    continue

                cat_bucket = by_category.setdefault(category, {"tp": 0, "fp": 0, "fn": 0, "tn": 0})
                rule_bucket = by_rule.setdefault(rid, {"tp": 0, "fp": 0, "fn": 0, "tn": 0})

                if expected == "violation" and observed_violation:
                    outcome = "tp"
                    tp += 1
                elif expected == "violation" and not observed_violation:
                    outcome = "fn"
                    fn += 1
                elif expected == "pass" and observed_violation:
                    outcome = "fp"
                    fp += 1
                else:
                    outcome = "tn"
                    tn += 1

                cat_bucket[outcome] += 1
                rule_bucket[outcome] += 1
                detection_details.append(
                    {
                        "case_id": case_id,
                        "category": category,
                        "rule_id": rid,
                        "node": node,
                        "expected": expected,
                        "observed_violation": observed_violation,
                        "outcome": outcome,
                    }
                )

            # Repair & refusal evaluation
            for spec in case.get("repairs", []):
                rid = spec["rule_id"]
                node = spec["node"]
                expected_handling = spec["expected_handling"]
                ev = await _locate_node_evidence(browser, html, ruleset, rid, node)
                req = RepairRequest(
                    rule_id=rid,
                    impact="serious",
                    principle="robust",
                    title=ev["help"],
                    description=ev["failure_summary"],
                    help_url=ev["help_url"],
                    wcag_tags=tuple(ev["wcag_tags"]),
                    node_count=1,
                    nodes=(
                        RepairNode(
                            selectors=(ev["target_selector"],),
                            html_snippet=ev["html_snippet"],
                            failure_summary=ev["failure_summary"],
                        ),
                    ),
                    mode="minimal",
                    document_root_tag=document_root_tag(html),
                )
                repair_ctx = RepairContext(enriched=build_enriched_context(html, ev["html_snippet"]))

                repeat_hashes: list[str] = []
                first_patch = None
                first_refusal: dict[str, Any] | None = None
                for _ in range(REPEATS):
                    try:
                        suggestion = await provider.suggest_repair_with_context(req, repair_ctx)
                        sig = _sha256_text(f"{suggestion.patch_kind}:{suggestion.code_after}")
                        repeat_hashes.append(sig)
                        if first_patch is None:
                            first_patch = suggestion
                    except (AIUnavailableError, AIInvalidOutputError) as exc:
                        sig = _sha256_text(f"REFUSAL:{exc.details.get('rule', rid)}")
                        repeat_hashes.append(sig)
                        if first_refusal is None:
                            first_refusal = {"message": exc.message, "details": exc.details}

                is_repeatable = len(set(repeat_hashes)) == 1
                if is_repeatable:
                    repeatable_specs += 1

                if first_patch is not None:
                    patch = SandboxPatch(
                        kind=first_patch.patch_kind,
                        code=first_patch.code_after,
                        selector=ev["target_selector"],
                    )
                    patched_html = await apply_patch_to_document(browser, document=html, patch=patch)
                    after_scan = await render_and_scan(browser, document=patched_html, ruleset=ruleset, viewport=VIEWPORT)
                    resolved = _target_resolved(scan.violations, after_scan.violations, rid, [ev["target_selector"]])
                    preserved = await _preserved_unrelated(
                        browser, html, patch, first_patch.patch_kind, [ev["target_selector"]]
                    )
                    before_rules = {v.get("id") for v in scan.violations}
                    after_rules = {v.get("id") for v in after_scan.violations}
                    new_viols = sorted(r for r in (after_rules - before_rules) if r)
                    total_new_violations += len(new_viols)

                    semantic = verify_semantic_repair(
                        before_html=html,
                        after_html=patched_html,
                        rule_id=rid,
                        target_selector=ev["target_selector"],
                        patch_kind=first_patch.patch_kind,
                        axe_before_nodes=1,
                        axe_after_nodes=0 if resolved else 1,
                        new_violations=len(new_viols),
                    )
                    # A repair counts as correct only if the shared preservation
                    # oracle confirms unrelated markup survived AND the semantic
                    # engine reached VERIFIED. No rule is exempt from that bar.
                    if expected_handling == "repair" and resolved and bool(preserved) and not new_viols and semantic.outcome == "VERIFIED":
                        correct_repairs += 1
                    elif expected_handling == "repair":
                        incorrect_repairs += 1
                    else:
                        incorrect_refusals += 1

                    repair_results.append(
                        {
                            "case_id": case_id,
                            "category": category,
                            "rule_id": rid,
                            "node": node,
                            "expected_handling": expected_handling,
                            "actual_handling": "repair",
                            "resolved": resolved,
                            "unrelated_preserved": preserved,
                            "semantic_outcome": semantic.outcome,
                            "semantic_preservation_ok": semantic.preservation_ok,
                            "new_violations": new_viols,
                            "repeatable": is_repeatable,
                            "page_errors": list(after_scan.page_errors),
                        }
                    )
                else:
                    guidance = (first_refusal or {}).get("details", {}).get("manual_review")
                    has_guidance = isinstance(guidance, dict) and bool(guidance.get("refusal_reason"))
                    if expected_handling == "refusal" and has_guidance:
                        correct_refusals += 1
                    else:
                        incorrect_refusals += 1

                    repair_results.append(
                        {
                            "case_id": case_id,
                            "category": category,
                            "rule_id": rid,
                            "node": node,
                            "expected_handling": expected_handling,
                            "actual_handling": "refusal",
                            "has_manual_review_guidance": has_guidance,
                            "repeatable": is_repeatable,
                        }
                    )
    finally:
        await browser.stop()

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "axe_version": AXE_VERSION,
        "browser": {"engine": engine, "channel": channel or "bundled", "version": browser_version},
        "dataset": {
            "path": "benchmark/phase5e_eval_dataset.json",
            "dataset_sha256": manifest["dataset_sha256"],
            "fixture_count": manifest["fixture_count"],
            "labelled_check_count": manifest["labelled_check_count"],
            "repair_spec_count": manifest["repair_spec_count"],
        },
        "detection": {
            "scored_checks": tp + fp + fn + tn,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "tn": tn,
            **_prf(tp, fp, fn),
            "ambiguous_bucket_count": len(ambiguous_checks),
            "incomplete_bucket_count": len(incomplete_checks),
            "ambiguous_checks": ambiguous_checks,
            "incomplete_checks": incomplete_checks,
            "by_category": {k: {**v, **_prf(v["tp"], v["fp"], v["fn"])} for k, v in by_category.items()},
            "by_rule": {k: {**v, **_prf(v["tp"], v["fp"], v["fn"])} for k, v in by_rule.items()},
            "details": detection_details,
        },
        "repair_intelligence": {
            "total_specs": len(repair_results),
            "repeats_per_spec": REPEATS,
            "correct_repairs": correct_repairs,
            "incorrect_repairs": incorrect_repairs,
            "correct_refusals": correct_refusals,
            "incorrect_refusals": incorrect_refusals,
            "new_violations_total": total_new_violations,
            "repeatable_specs": repeatable_specs,
            "results": repair_results,
        },
    }
    return report


def _render_markdown(report: dict[str, Any]) -> str:
    det = report["detection"]
    rep = report["repair_intelligence"]
    br = report["browser"]
    lines = [
        "# AccessLens Phase 5E Independent Evaluation Report",
        "",
        f"- **Generated:** {report['generated_at']}",
        f"- **Browser:** engine=`{br['engine']}`, channel=`{br['channel']}`, version=`{br['version']}`",
        f"- **axe-core:** `{report['axe_version']}`",
        f"- **Dataset SHA-256:** `{report['dataset']['dataset_sha256']}` ({report['dataset']['fixture_count']} fixtures, {report['dataset']['labelled_check_count']} checks, {report['dataset']['repair_spec_count']} repair specs)",
        "",
        "## Detection Summary (Confirmed Labels Only)",
        "",
        "| Scored | TP | FP | FN | TN | Precision | Recall | F1 | Recall 95% CI | Ambiguous | Incomplete |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|",
        f"| {det['scored_checks']} | {det['tp']} | {det['fp']} | {det['fn']} | {det['tn']} | {det['precision']} | {det['recall']} | {det['f1']} | {det['recall_ci_95']} | {det['ambiguous_bucket_count']} | {det['incomplete_bucket_count']} |",
        "",
        "## Detection by Category",
        "",
        "| Category | TP | FP | FN | TN | Precision | Recall | F1 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for cat, m in det["by_category"].items():
        lines.append(f"| {cat} | {m['tp']} | {m['fp']} | {m['fn']} | {m['tn']} | {m['precision']} | {m['recall']} | {m['f1']} |")

    lines.extend(
        [
            "",
            "## Repair & Refusal Summary",
            "",
            f"- **Total specs:** {rep['total_specs']} ({rep['repeats_per_spec']} repeats each)",
            f"- **Correct repairs:** {rep['correct_repairs']}",
            f"- **Incorrect repairs:** {rep['incorrect_repairs']}",
            f"- **Correct refusals (with manual-review guidance):** {rep['correct_refusals']}",
            f"- **Incorrect refusals / misclassifications:** {rep['incorrect_refusals']}",
            f"- **New violations introduced:** {rep['new_violations_total']}",
            f"- **Repeatable specs:** {rep['repeatable_specs']}/{rep['total_specs']}",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Phase 5E independent evaluation.")
    parser.add_argument("--engine", default="chromium", choices=["chromium", "firefox"])
    parser.add_argument("--channel", default="chrome", help="Playwright channel (e.g. chrome, or 'none' for bundled)")
    args = parser.parse_args()
    channel = None if args.channel.lower() == "none" else args.channel

    report = asyncio.run(evaluate_phase5e(engine=args.engine, channel=channel))
    REPORT_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    REPORT_MD_PATH.write_text(_render_markdown(report), encoding="utf-8")
    print(json.dumps({"detection": {k: report["detection"][k] for k in ("scored_checks", "tp", "fp", "fn", "tn", "precision", "recall", "f1")}, "repair_intelligence": {k: report["repair_intelligence"][k] for k in ("total_specs", "correct_repairs", "incorrect_repairs", "correct_refusals", "incorrect_refusals", "new_violations_total", "repeatable_specs")}}, indent=2))


if __name__ == "__main__":
    main()
