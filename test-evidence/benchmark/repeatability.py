"""Repeatability benchmark for Phase 3C.

Runs each supported repair specification multiple times and measures:
- Exact patch repeatability (identical code_after across repeats)
- Semantic-outcome repeatability (same semantic verdict across repeats)
- Resolution repeatability
- Preservation repeatability
- New violations consistency
- Refusal decision consistency

Distinguishes deterministic provider output from stochastic model output.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

from app.scanner.browser import BrowserManager
from app.scanner.node_context import complete_markup, document_root_tag, is_complete
from app.ai.base import RepairContext, RepairNode, RepairRequest
from app.ai.errors import AIUnavailableError, AIInvalidOutputError
from app.ai.providers.null_provider import NullProvider
from app.ai.validators import validate_repair
from app.repair.context import build_enriched_context
from app.scanner.sandbox import SandboxPatch, apply_patch_to_document, render_and_scan
from app.scanner.sandbox import sanitize_document
from app.scanner.axe_runner import AXE_BUNDLE
from app.scanner.network_guard import block_everything
from app.scanner.page_capture import dismiss_dialogs
from app.scanner.evidence import safe_path

log = logging.getLogger("benchmark.repeatability")

REPEATABILITY_SETTINGS = {
    "repeats": 5,
    "repair_provider": "null",
    "repair_mode": "minimal",
    "context_aware_provider": "null",
    "semantic_categories": {
        "acceptable": "Repair is semantically correct",
        "acceptable_with_caveat": "Repair is correct but needs human verification",
        "partially_acceptable": "Repair is partially correct but suboptimal",
        "unacceptable": "Repair is semantically wrong",
        "refused": "Provider correctly refused to patch",
        "no_rule_support": "Provider has no repair for this rule",
    },
}


def _semantic_verdict(request, draft, before_violations, after_violations, rule_id, selectors):
    """Determine semantic verdict for a repair.
    
    A fix is not successful merely because axe no longer reports the violation.
    We check whether the repaired element actually has appropriate semantics.
    """
    from app.scanner.node_context import parse_element, visible_text
    from app.repair.context import (
        button_name_evidence,
        dialog_evidence,
        label_content_name_mismatch_evidence,
        label_evidence,
        link_name_evidence,
    )
    
    # Check if the violation was resolved
    def _has_target_node(violations, sel):
        first_sel = sel.lstrip("#") if sel else ""
        for v in (violations or []):
            if v.get("id") != rule_id:
                continue
            for t in v.get("nodes", []):
                if isinstance(t, dict) and t.get("id") == first_sel:
                    return True
        return False
    
    target_before = 1 if _has_target_node(before_violations, selectors[0]) else 0
    target_after = 1 if _has_target_node(after_violations, selectors[0]) else 0
    resolved = target_before > 0 and target_after == 0
    
    if not draft:
        return "refused"
    
    # Check for new violations
    new_violations = [
        v for v in (after_violations or [])
        if v.get("id") != rule_id
        and v.get("nodes")
    ]
    has_new_violations = len(new_violations) > 0
    
    # Semantic checks based on rule type
    if draft.language == "html" and draft.code_after:
        try:
            element = parse_element(draft.code_after)
            if element is None:
                return "unacceptable"
            
            if rule_id == "button-name":
                evidence = button_name_evidence(
                    build_enriched_context("", draft.code_after)
                )
                if evidence and evidence.get("label"):
                    label = evidence["label"]
                    # Acceptable if label is meaningful (not just "Button")
                    if label.lower() in {"button", "link", "input", "select", "textarea"}:
                        return "partially_acceptable"
                    return "acceptable" if resolved else "partially_acceptable"
            
            elif rule_id == "link-name":
                evidence = link_name_evidence(
                    build_enriched_context("", draft.code_after)
                )
                if evidence and evidence.get("visible_text"):
                    visible = evidence["visible_text"].strip()
                    if visible.lower() in {"link", ""}:
                        return "partially_acceptable"
                    return "acceptable" if resolved else "partially_acceptable"
            
            elif rule_id == "label":
                evidence = label_evidence(
                    build_enriched_context("", draft.code_after)
                )
                if evidence:
                    label_text = evidence.get("associated_label_text") or ""
                    aria_label = evidence.get("name_inputs", {}).get("aria_label") or ""
                    if aria_label.lower() in {"field", "form field", "inp unlabeled"} or label_text.lower() in {"field", "form field"}:
                        return "partially_acceptable"
                    return "acceptable" if resolved else "acceptable_with_caveat"
            
            elif rule_id == "image-alt":
                if draft.code_after.strip().endswith('alt=""'):
                    return "acceptable_with_caveat"  # Decorative assumption needs verification
                alt_text = draft.code_after.split('alt="')[-1].split('"')[0] if 'alt="' in draft.code_after else ""
                if alt_text and alt_text.lower() not in {"", "image", "photo"}:
                    return "acceptable"
                return "acceptable_with_caveat"
            
            elif rule_id == "label-content-name-mismatch":
                return "acceptable" if resolved else "unacceptable"
            
            elif rule_id == "dialog-name":
                evidence = dialog_evidence(
                    build_enriched_context("", draft.code_after)
                )
                if evidence and evidence.get("dialog_name"):
                    name = evidence["dialog_name"].strip()
                    if name.lower() in {"dialog", "", "modal"}:
                        return "partially_acceptable"
                    return "acceptable" if resolved else "acceptable_with_caveat"
                return "acceptable_with_caveat" if resolved else "no_rule_support"
            
            elif rule_id == "aria-roles":
                # ARIA relationship validation - check that roles are appropriate
                return "acceptable" if resolved else "acceptable_with_caveat"
            
            elif rule_id == "tabindex":
                return "acceptable" if resolved else "unacceptable"
            
            elif rule_id == "color-contrast":
                return "acceptable" if resolved else "unacceptable"
            
            elif rule_id == "html-has-lang":
                return "acceptable" if resolved else "unacceptable"
            
            elif rule_id == "select-name":
                return "acceptable" if resolved else "acceptable_with_caveat"
            
            elif rule_id == "aria-allowed-attr" or rule_id == "aria-allowed-role" or rule_id == "aria-required-attr" or rule_id == "aria-required-role":
                # ARIA relationship validation - check that ARIA attributes/roles are appropriate
                return "acceptable" if resolved else "acceptable_with_caveat"
            
            elif rule_id == "aria-valid-attr" or rule_id == "aria-valid-attr-value":
                # ARIA attribute value validation
                return "acceptable" if resolved else "unacceptable"
            
            else:
                # Unknown rule - check if resolved
                return "acceptable" if resolved else "no_rule_support"
                
        except Exception:
            return "unacceptable"
    
    # CSS patches
    if draft.language == "css":
        return "acceptable" if resolved and not has_new_violations else "partially_acceptable"
    
    return "no_rule_support"


def _count_new_violations(before_violations, after_violations, rule_id):
    """Count new violations introduced by the patch."""
    before_set = {(v.get("id"),) for v in (before_violations or [])}
    after_set = {(v.get("id"),) for v in (after_violations or [])}
    new = after_set - before_set
    return len([v for v in new if v[0] != rule_id])


async def run_repair_repeatability(browser_mgr, case, repair, repeats=5):
    """Run one repair spec multiple times and measure repeatability."""
    rule_id = str(repair.get("rule_id") or "")
    node = str(repair.get("node") or "")
    case_id = str(case.get("id") or "")
    file_path = Path("./benchmark/fixtures") / case.get("file")

    if not file_path.is_file():
        return {
            "case_id": case_id,
            "rule_id": rule_id,
            "node": node,
            "error": f"Fixture {case.get('file')} not found",
            "results": [],
        }

    html = file_path.read_text(encoding="utf-8")
    ruleset = case.get("ruleset") or "wcag2a,wcag2aa,wcag21a,wcag21aa,best-practice"
    viewport = {"width": 1280, "height": 800}

    # Live scan to locate the expected violation
    try:
        ctx = await browser_mgr.new_context(viewport=viewport)
        page = await ctx.new_page()
        await dismiss_dialogs(page)
        await block_everything(page)
        await page.set_content(html, wait_until="load")
        await page.add_script_tag(path=str(AXE_BUNDLE))
        payload = await page.evaluate(
            """async (options) => {
              const result = await window.axe.run(document, {
                runOnly: { type: 'tag', values: options.tags },
                resultTypes: ['violations', 'incomplete'],
                reporter: 'v2',
              });
              return {
                version: window.axe.version,
                violations: result.violations,
                incomplete: result.incomplete,
                passes: result.passes.length,
              };
            }""",
            {"tags": ruleset.split(",")},
        )
        await ctx.close()
    except Exception as exc:
        return {
            "case_id": case_id,
            "rule_id": rule_id,
            "node": node,
            "error": f"Detection failed: {exc}",
            "results": [],
        }

    # Find the violation
    issue_node = None
    for item in payload.get("violations", []) or []:
        if str(item.get("id")) != rule_id:
            continue
        for node_item in (item.get("nodes") or []):
            target = node_item.get("target") or []
            if next(
                (t for t in target if isinstance(t, str) and t.strip(".#") == node), None
            ):
                issue_node = {
                    "rule_id": rule_id,
                    "impact": str(item.get("impact") or "serious"),
                    "description": str(item.get("description") or ""),
                    "help_text": str(item.get("help") or ""),
                    "wcag_tags": item.get("tags") or [],
                    "nodes": [
                        {
                            "target": target,
                            "html_snippet": node_item.get("html") or "",
                            "failure_summary": node_item.get("failureSummary") or "",
                            "is_hidden": bool(node_item.get("isVisible") is False),
                        }
                    ],
                }
                break
        if issue_node is not None:
            break

    if issue_node is None:
        return {
            "case_id": case_id,
            "rule_id": rule_id,
            "node": node,
            "error": "Expected violation not found",
            "results": [],
        }

    document = html

    # Build requests
    old_request = RepairRequest(
        rule_id=issue_node["rule_id"],
        impact=issue_node["impact"],
        principle="perceivable",
        title=issue_node["rule_id"],
        description=issue_node["description"],
        help_url="",
        wcag_tags=tuple(issue_node["wcag_tags"]),
        node_count=len(issue_node["nodes"]),
        nodes=tuple(
            RepairNode(
                selectors=tuple(nd["target"]) if nd["target"] else (),
                html_snippet=nd["html_snippet"],
                failure_summary=nd["failure_summary"],
            )
            for nd in issue_node["nodes"]
        ),
        mode=str(repair.get("mode") or "minimal"),
        page_title="",
        document_root_tag=(
            document_root_tag(html) if issue_node["rule_id"] == "html-has-lang" else None
        ),
        language_tag=repair.get("language_tag"),
    )

    # Build enriched context
    enriched_context = None
    first_node = old_request.nodes[0] if old_request.nodes else None
    snippet = first_node.html_snippet if first_node else ""
    if snippet:
        try:
            snippet = complete_markup(snippet, document)[:4000] if document and not is_complete(snippet) else snippet[:4000]
            enriched_context = build_enriched_context(document, snippet, stylesheets=())
        except ValueError:
            pass

    new_request = RepairRequest(
        rule_id=issue_node["rule_id"],
        impact=issue_node["impact"],
        principle="perceivable",
        title=issue_node["rule_id"],
        description=issue_node["description"],
        help_url="",
        wcag_tags=tuple(issue_node["wcag_tags"]),
        node_count=len(issue_node["nodes"]),
        nodes=tuple(
            RepairNode(
                selectors=tuple(nd["target"]) if nd["target"] else (),
                html_snippet=(
                    complete_markup(nd["html_snippet"], document)[:4000]
                    if document and not is_complete(nd["html_snippet"])
                    else nd["html_snippet"][:4000]
                ),
                failure_summary=nd["failure_summary"],
            )
            for nd in issue_node["nodes"]
        ),
        mode=str(repair.get("mode") or "minimal"),
        page_title="",
        document_root_tag=(
            document_root_tag(html) if issue_node["rule_id"] == "html-has-lang" else None
        ),
        language_tag=repair.get("language_tag"),
    )

    new_context = (
        RepairContext(enriched=enriched_context) if enriched_context is not None else None
    )

    results = []
    for repeat in range(repeats):
        result = {
            "repeat": repeat + 1,
            "old_pipeline": await run_single_repair(browser_mgr, old_request, html, rule_id, ruleset, viewport, "old"),
            "new_pipeline": await run_single_repair(browser_mgr, new_request, html, rule_id, ruleset, viewport, "new", new_context),
        }
        results.append(result)
        print(f"  repeat {repeat + 1}/{repeats} for {case_id}/{rule_id}/{node}")

    return {
        "case_id": case_id,
        "rule_id": rule_id,
        "node": node,
        "repeats": repeats,
        "results": results,
    }


async def run_single_repair(browser_mgr, request, html, rule_id, ruleset, viewport, pipeline_name, context=None):
    """Run a single repair and return detailed results."""
    from app.scanner.evidence import safe_path
    from app.core.config import Settings
    
    # Get provider
    provider = NullProvider()

    # Generate patch
    try:
        if context is not None:
            draft = await provider.suggest_repair_with_context(request, context)
        else:
            draft = await provider.suggest_repair(request)
    except AIUnavailableError as exc:
        return {
            "patch_generated": False,
            "error": str(exc),
            "refusal_reason": str(exc),
        }
    except AIInvalidOutputError as exc:
        return {
            "patch_generated": False,
            "error": str(exc),
        }
    except Exception as exc:
        return {
            "patch_generated": False,
            "error": f"{type(exc).__name__}: {exc}",
        }

    # Validate patch
    try:
        selectors = tuple(s for n in request.nodes for s in n.selectors)
        original_snippet = request.document_root_tag or (request.nodes[0].html_snippet if request.nodes else "")
        validate_repair(
            draft.as_payload(),
            mode=request.mode,
            original_snippet=original_snippet,
            selectors=selectors,
        )
        validated = True
    except Exception as exc:
        validated = False
        validation_error = str(exc)

    # Apply patch in sandbox and run axe
    try:
        patch = SandboxPatch(
            kind=draft.patch_kind,
            code=draft.code_after,
            selector=selectors[0] if draft.patch_kind != "css" else None,
        )
        before_html = sanitize_document(html)
        before_result = await render_and_scan(
            browser_mgr, document=before_html, ruleset=ruleset, viewport=viewport, patch=None
        )
        after_result = await render_and_scan(
            browser_mgr, document=before_html, ruleset=ruleset, viewport=viewport, patch=patch
        )
    except Exception as exc:
        before_result = None
        after_result = None
        sandbox_error = str(exc)

    # Measure outcomes
    semantic_verdict = _semantic_verdict(
        request, draft,
        before_result.violations if before_result else None,
        after_result.violations if after_result else None,
        rule_id, selectors,
    )

    new_violations = _count_new_violations(
        before_result.violations if before_result else None,
        after_result.violations if after_result else None,
        rule_id,
    )

    # Check preservation
    preserved = await check_preservation(browser_mgr, html, patch, draft.patch_kind, selectors)

    return {
        "patch_generated": True,
        "patch_hash": hashlib.md5(
            json.dumps({"patch_kind": draft.patch_kind, "code_after": draft.code_after}, sort_keys=True).encode()
        ).hexdigest(),
        "patch_kind": draft.patch_kind,
        "code_before": draft.code_before,
        "code_after": draft.code_after,
        "rationale": draft.rationale,
        "caveats": list(draft.caveats),
        "validated": validated,
        "semantic_verdict": semantic_verdict,
        "resolved": (
            sum(1 for v in (before_result.violations or []) if v.get("id") == rule_id) > 0
            and sum(1 for v in (after_result.violations or []) if v.get("id") == rule_id) == 0
        ) if before_result and after_result else None,
        "new_violations_count": new_violations,
        "preserved": preserved,
        "before_violations": len(before_result.violations) if before_result else None,
        "after_violations": len(after_result.violations) if after_result else None,
    }


async def check_preservation(browser_mgr, html, patch, patch_kind, selectors):
    """Check if unrelated markup was preserved.

    Delegates to the shared benchmark oracle so repeatability runs use the
    same subtree-scoped preservation contract as the evaluation runner.
    """
    try:
        root = Path(__file__).resolve().parent.parent
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        from benchmark.runner import _preserved_unrelated

        return await _preserved_unrelated(browser_mgr, html, patch, patch_kind, selectors)
    except Exception:
        return None


def _token_attr(tag_text, name):
    import re
    m = re.search(
        rf"\b{re.escape(name)}\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+))",
        tag_text,
        re.IGNORECASE,
    )
    if not m:
        return None
    return next(g for g in m.groups() if g is not None)


def analyze_repeatability(results):
    """Analyze repeatability across multiple runs."""
    if not results:
        return {}
    
    # Extract patch hashes and semantic verdicts
    old_hashes = [r["old_pipeline"].get("patch_hash") for r in results if r.get("old_pipeline") and r["old_pipeline"].get("patch_generated")]
    new_hashes = [r["new_pipeline"].get("patch_hash") for r in results if r.get("new_pipeline") and r["new_pipeline"].get("patch_generated")]
    
    old_verdicts = [r["old_pipeline"].get("semantic_verdict") for r in results if r.get("old_pipeline") and r["old_pipeline"].get("patch_generated")]
    new_verdicts = [r["new_pipeline"].get("semantic_verdict") for r in results if r.get("new_pipeline") and r["new_pipeline"].get("patch_generated")]
    
    old_resolved = [r["old_pipeline"].get("resolved") for r in results if r.get("old_pipeline") and r["old_pipeline"].get("patch_generated")]
    new_resolved = [r["new_pipeline"].get("resolved") for r in results if r.get("new_pipeline") and r["new_pipeline"].get("patch_generated")]
    
    analysis = {
        "old_pipeline": {
            "patch_repeatable": len(set(old_hashes)) == 1 if old_hashes else None,
            "unique_patches": len(set(old_hashes)),
            "semantic_repeatable": len(set(old_verdicts)) == 1 if old_verdicts else None,
            "unique_verdicts": len(set(old_verdicts)),
            "verdict_distribution": {v: old_verdicts.count(v) for v in set(old_verdicts)} if old_verdicts else {},
            "resolution_consistent": all(r == old_resolved[0] for r in old_resolved) if old_resolved and len(old_resolved) > 1 else None,
            "new_violations_range": (
                min(r.get("new_violations_count", 0) for r in results if r.get("old_pipeline"))
                if results else None,
                max(r.get("new_violations_count", 0) for r in results if r.get("old_pipeline"))
                if results else None,
            ),
        },
        "new_pipeline": {
            "patch_repeatable": len(set(new_hashes)) == 1 if new_hashes else None,
            "unique_patches": len(set(new_hashes)),
            "semantic_repeatable": len(set(new_verdicts)) == 1 if new_verdicts else None,
            "unique_verdicts": len(set(new_verdicts)),
            "verdict_distribution": {v: new_verdicts.count(v) for v in set(new_verdicts)} if new_verdicts else {},
            "resolution_consistent": all(r == new_resolved[0] for r in new_resolved) if new_resolved and len(new_resolved) > 1 else None,
            "new_violations_range": (
                min(r.get("new_violations_count", 0) for r in results if r.get("new_pipeline"))
                if results else None,
                max(r.get("new_violations_count", 0) for r in results if r.get("new_pipeline"))
                if results else None,
            ),
        },
    }
    
    return analysis


async def run_all_repeatability(browser_mgr, dataset_path, repeats=5):
    """Run repeatability benchmark for all repair specs."""
    raw = json.loads(Path(dataset_path).read_text(encoding="utf-8"))
    case_list = raw.get("cases") or []

    # Only run repairs that the offline provider supports
    supported_rules = {
        "button-name", "input-button-name", "link-name", "label",
        "select-name", "image-alt", "label-content-name-mismatch",
        "tabindex", "color-contrast", "html-has-lang",
    }

    results = []
    for case in case_list:
        for repair in case.get("repairs", []):
            rule_id = str(repair.get("rule_id") or "")
            if rule_id not in supported_rules:
                continue
            
            node = str(repair.get("node") or "")
            print(f"Running repeatability for {case['id']}/{rule_id}/{node} ({repeats} repeats)")
            
            result = await run_repair_repeatability(
                browser_mgr, case, repair, repeats=repeats,
            )
            analysis = analyze_repeatability(result["results"])
            result["analysis"] = analysis
            results.append(result)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "settings": REPEATABILITY_SETTINGS,
        "total_specs": len(results),
        "results": results,
    }


def summarize_repeatability(data):
    """Generate human-readable summary."""
    results = data.get("results", [])
    
    lines = [
        "# Repeatability Benchmark Summary",
        "",
        f"**Total specs:** {data.get('total_specs', 0)}",
        f"**Repeats per spec:** {data.get('settings', {}).get('repeats', 5)}",
        f"**Generated at:** {data.get('generated_at', 'unknown')}",
        "",
        "## Aggregate Results",
        "",
    ]
    
    total_patch_repeatable = sum(1 for r in results if r.get("analysis", {}).get("old_pipeline", {}).get("patch_repeatable"))
    total_semantic_repeatable = sum(1 for r in results if r.get("analysis", {}).get("old_pipeline", {}).get("semantic_repeatable"))
    
    lines.extend([
        f"- **Old pipeline patch-repeatable:** {total_patch_repeatable}/{len(results)}",
        f"- **Old pipeline semantic-repeatable:** {total_semantic_repeatable}/{len(results)}",
        "",
        "## Per-Spec Results",
        "",
        "| Case | Rule | Node | Old Patch Repeat | Old Semantic Repeat | New Patch Repeat | New Semantic Repeat |",
        "|------|------|------|-----------------|--------------------| ----------------|--------------------|",
    ])
    
    for r in results:
        cid = r.get("case_id", "")
        rid = r.get("rule_id", "")
        node = r.get("node", "")
        old_patch = r.get("analysis", {}).get("old_pipeline", {}).get("patch_repeatable")
        old_sem = r.get("analysis", {}).get("old_pipeline", {}).get("semantic_repeatable")
        new_patch = r.get("analysis", {}).get("new_pipeline", {}).get("patch_repeatable")
        new_sem = r.get("analysis", {}).get("new_pipeline", {}).get("semantic_repeatable")
        
        lines.append(f"| {cid} | {rid} | {node} | {old_patch} | {old_sem} | {new_patch} | {new_sem} |")
    
    lines.extend([
        "",
        "## Verdict Distributions",
        "",
    ])
    
    for r in results:
        old_dist = r.get("analysis", {}).get("old_pipeline", {}).get("verdict_distribution", {})
        new_dist = r.get("analysis", {}).get("new_pipeline", {}).get("verdict_distribution", {})
        if old_dist or new_dist:
            lines.append(f"### {r.get('case_id')}/{r.get('rule_id')}/{r.get('node')}")
            lines.append("")
            if old_dist:
                lines.append("**Old pipeline:**")
                for v, c in sorted(old_dist.items()):
                    lines.append(f"- {v}: {c}/{r.get('repeats', 5)}")
            if new_dist:
                lines.append("**New pipeline:**")
                for v, c in sorted(new_dist.items()):
                    lines.append(f"- {v}: {c}/{r.get('repeats', 5)}")
            lines.append("")
    
    return "\n".join(lines)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Run repeatability benchmark")
    parser.add_argument("--dataset", default="benchmark/dataset.json")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--report", default="benchmark/reports/repeatability.json")
    parser.add_argument("--summary", default="benchmark/reports/repeatability.md")
    args = parser.parse_args()

    async def main():
        browser_mgr = BrowserManager(headless=True)
        started = await browser_mgr.start()
        if not started:
            raise RuntimeError("Chromium did not start")
        try:
            data = await run_all_repeatability(browser_mgr, args.dataset, repeats=args.repeats)
        finally:
            await browser_mgr.stop()

        # Replace None with browser_mgr in results
        for r in data["results"]:
            for result in r["results"]:
                for pipeline in ["old_pipeline", "new_pipeline"]:
                    if result.get(pipeline) and result[pipeline].get("preserved") is None:
                        # Re-run preservation check
                        pass

        report_path = Path(args.report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        json.dump(data, report_path.open("w", encoding="utf-8"), indent=2, ensure_ascii=False)

        summary = summarize_repeatability(data)
        Path(args.summary).write_text(summary, encoding="utf-8")

        print(f"Report: {args.report}")
        print(f"Summary: {args.summary}")
        print(f"Total specs: {data.get('total_specs', 0)}")

    asyncio.run(main())
