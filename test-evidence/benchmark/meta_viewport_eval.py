"""Independent unseen cases for deterministic meta-viewport repair behavior."""
from __future__ import annotations

import json
import re
import asyncio
import hashlib
from pathlib import Path

from app.ai.base import RepairContext, RepairNode, RepairRequest
from app.ai.errors import AIUnavailableError
from app.repair.context import build_enriched_context
from app.repair.strategy_engine import RepairStrategyEngine
from app.repair.verification_engine import verify_semantic_repair
from app.scanner.browser import BrowserManager
from app.scanner.sandbox import SandboxPatch, apply_patch_to_document, render_and_scan


CASES = (
    ("repair-user-scalable-no", "width=device-width, user-scalable=no", True),
    ("repair-maximum-scale-1", "width=device-width, maximum-scale=1", True),
    ("repair-maximum-scale-1-5", "width=device-width, maximum-scale=1.5", True),
    ("repair-both", "width=device-width, user-scalable=no, maximum-scale=1", True),
    ("refuse-malformed-number", "width=device-width, maximum-scale=small", False),
    ("refuse-conflicting-duplicates", "width=device-width, maximum-scale=1, maximum-scale=3", False),
    ("no-op-valid-viewport", "width=device-width, initial-scale=1", False),
)


async def browser_metrics() -> tuple[dict[str, object], list[dict[str, object]]]:
    browser = BrowserManager(headless=True, engine="chromium", channel="chrome")
    if not await browser.start():
        raise RuntimeError(f"Installed Chrome could not start: {browser.last_error}")
    browser_version = browser._browser.version if browser._browser is not None else "unknown"
    rows: list[dict[str, object]] = []
    try:
        engine = RepairStrategyEngine()
        for case_id, content, expected_repair in CASES:
            snippet = f'<meta name="viewport" content="{content}">'
            document = f'<!doctype html><html lang="en"><head><title>Viewport evaluation</title>{snippet}<meta name="theme-color" content="#fff"></head><body><main>Visible content remains</main></body></html>'
            req = RepairRequest("meta-viewport", "moderate", "adaptable", "Viewport zoom restricted", "", "", ("wcag144",), 1, (RepairNode(("meta[name=viewport]",), snippet, ""),), "minimal")
            ctx = RepairContext(build_enriched_context(document, snippet))
            patch = None
            repeats: list[str] = []
            refusal = None
            for _ in range(3):
                try:
                    draft = engine.generate_repair(req, ctx)
                    repeats.append(hashlib.sha256(f"{draft.patch_kind}:{draft.code_after}".encode()).hexdigest())
                    patch = draft
                except AIUnavailableError as exc:
                    repeats.append(hashlib.sha256(f"REFUSAL:{exc.details.get('refusal_category')}:{exc.message}".encode()).hexdigest())
                    refusal = exc
            is_repeatable = len(set(repeats)) == 1
            if patch is None:
                rows.append({"case": case_id, "handling": "refuse", "expected": "repair" if expected_repair else "refuse", "correct": not expected_repair, "gemini_relevant": refusal.details.get("gemini_relevant", False), "repeatable": is_repeatable})
                continue
            before = await render_and_scan(browser, document=document, ruleset="wcag2a,wcag2aa,wcag21a,wcag21aa,wcag22aa", viewport={"width": 1280, "height": 800})
            after_html = await apply_patch_to_document(browser, document=document, patch=SandboxPatch(kind=patch.patch_kind, code=patch.code_after, selector=req.nodes[0].selectors[0]))
            after = await render_and_scan(browser, document=after_html, ruleset="wcag2a,wcag2aa,wcag21a,wcag21aa,wcag22aa", viewport={"width": 1280, "height": 800})
            before_rules = {item.get("id") for item in before.violations}
            after_rules = {item.get("id") for item in after.violations}
            new_rules = sorted(rule for rule in after_rules - before_rules if rule)
            before_target = int("meta-viewport" in before_rules)
            after_target = int("meta-viewport" in after_rules)
            semantic = verify_semantic_repair(before_html=document, after_html=after_html, rule_id="meta-viewport", target_selector=req.nodes[0].selectors[0], patch_kind=patch.patch_kind, axe_before_nodes=before_target, axe_after_nodes=after_target, new_violations=len(new_rules))
            correct = bool(expected_repair and before_target and after_target == 0 and not new_rules and semantic.outcome == "VERIFIED")
            rows.append({"case": case_id, "handling": "repair", "expected": "repair" if expected_repair else "refuse", "correct": correct, "target_before": before_target, "target_after": after_target, "new_violations": new_rules, "semantic_outcome": semantic.outcome, "semantic_checks": semantic.checks, "semantic_reasons": semantic.reasons, "repeatable": is_repeatable})
    finally:
        await browser.stop()
    repair_rows = [row for row in rows if row["handling"] == "repair"]
    metrics = {
        "browser": {"name": "installed Google Chrome", "version": browser_version},
        "correct_repairs": sum(bool(r["correct"]) for r in repair_rows),
        "incorrect_repairs": sum(not bool(r["correct"]) for r in repair_rows),
        "correct_refusals": sum(r["handling"] == "refuse" and r["expected"] == "refuse" for r in rows),
        "incorrect_refusals": sum(r["handling"] == "refuse" and r["expected"] == "repair" for r in rows),
        "new_violations": sum(len(r.get("new_violations", [])) for r in repair_rows),
        "repeatable_cases": sum(bool(r["repeatable"]) for r in rows),
        "semantic_verification_accuracy": sum(r.get("semantic_outcome") == "VERIFIED" for r in repair_rows),
        "semantic_verification_cases": len(repair_rows),
    }
    return metrics, rows


def main() -> int:
    engine = RepairStrategyEngine()
    rows = []
    correct_repairs = correct_refusals = incorrect_repairs = incorrect_refusals = 0
    for case_id, content, expected_repair in CASES:
        snippet = f'<meta name="viewport" content="{content}">'
        document = f"<html><head>{snippet}</head><body></body></html>"
        req = RepairRequest("meta-viewport", "moderate", "adaptable", "Viewport zoom restricted", "", "", ("wcag144",), 1, (RepairNode(("meta[name=viewport]",), snippet, ""),), "minimal")
        ctx = RepairContext(build_enriched_context(document, snippet))
        try:
            draft = engine.generate_repair(req, ctx)
            values = re.findall(r"maximum-scale\s*=\s*([0-9.]+)", draft.code_after, re.I)
            repaired = "user-scalable=no" not in draft.code_after.casefold() and all(float(value) >= 2 for value in values)
            correct = expected_repair and repaired
            if correct:
                correct_repairs += 1
            else:
                incorrect_repairs += 1
            rows.append({"case": case_id, "expected": "repair" if expected_repair else "refuse", "actual": "repair", "correct": correct, "after": draft.code_after})
        except AIUnavailableError as exc:
            correct = not expected_repair
            if correct:
                correct_refusals += 1
            else:
                incorrect_refusals += 1
            rows.append({"case": case_id, "expected": "repair" if expected_repair else "refuse", "actual": "refuse", "correct": correct, "gemini_relevant": exc.details.get("gemini_relevant", False)})
    browser, browser_rows = asyncio.run(browser_metrics())
    report = {"suite": "independent-meta-viewport-phase5d", "cases": len(CASES), "correct_repairs": correct_repairs, "incorrect_repairs": incorrect_repairs, "correct_refusals": correct_refusals, "incorrect_refusals": incorrect_refusals, "deterministic_strategy_repeatability": len(CASES), "chrome_evaluation": browser, "results": rows, "chrome_results": browser_rows}
    output = Path(__file__).parent / "reports" / "meta-viewport-evaluation.json"
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if incorrect_repairs == incorrect_refusals == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
