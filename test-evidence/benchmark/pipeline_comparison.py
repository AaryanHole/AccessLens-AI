"""Pipeline comparison: run old and new repair pipelines against the same fixtures.

This module compares the original repair pipeline (without enriched context) and
the context-aware pipeline (with enriched context) using identical browser
versions, axe versions, configurations and repeat counts.

The original baseline is never modified.
"""

from __future__ import annotations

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

from benchmark.runner import run_repair_case
from app.scanner.browser import BrowserManager
from app.scanner.node_context import complete_markup, document_root_tag, is_complete
from app.ai.base import RepairContext, RepairNode, RepairRequest
from app.ai.errors import AIUnavailableError, AIInvalidOutputError
from app.ai.providers.null_provider import NullProvider
from app.ai.validators import validate_repair
from app.repair.context import build_enriched_context

log = logging.getLogger("benchmark.pipeline_comparison")

# Pipeline comparison settings
COMPARISON_SETTINGS = {
    "repair_repeats": 3,
    "repair_provider": "null",
    "repair_mode": "minimal",
    "context_aware_provider": "null",
}


def _build_request_without_context(issue_node, repair, html):
    """Build a repair request without enriched context (original pipeline)."""
    nodes: list[RepairNode] = []
    for nd in issue_node["nodes"]:
        selectors = tuple(nd["target"]) if nd["target"] else ()
        nodes.append(
            RepairNode(
                selectors=selectors,
                html_snippet=nd["html_snippet"],
                failure_summary=nd["failure_summary"],
            )
        )
    return RepairRequest(
        rule_id=issue_node["rule_id"],
        impact=issue_node["impact"],
        principle="perceivable",
        title=issue_node["rule_id"],
        description=issue_node["description"],
        help_url="",
        wcag_tags=tuple(issue_node["wcag_tags"]),
        node_count=len(issue_node["nodes"]),
        nodes=tuple(nodes),
        mode=str(repair.get("mode") or "minimal"),
        page_title="",
        document_root_tag=(
            document_root_tag(html) if issue_node["rule_id"] == "html-has-lang" else None
        ),
        language_tag=repair.get("language_tag"),
    )


def _build_request_with_context(issue_node, repair, html, document):
    """Build a repair request with enriched context (new pipeline)."""
    nodes: list[RepairNode] = []
    for nd in issue_node["nodes"]:
        selectors = tuple(nd["target"]) if nd["target"] else ()
        snippet = nd["html_snippet"][:4000]
        if document and not is_complete(snippet):
            snippet = complete_markup(snippet, document)[:4000]
        nodes.append(
            RepairNode(
                selectors=selectors,
                html_snippet=snippet,
                failure_summary=nd["failure_summary"],
            )
        )
    return RepairRequest(
        rule_id=issue_node["rule_id"],
        impact=issue_node["impact"],
        principle="perceivable",
        title=issue_node["rule_id"],
        description=issue_node["description"],
        help_url="",
        wcag_tags=tuple(issue_node["wcag_tags"]),
        node_count=len(issue_node["nodes"]),
        nodes=tuple(nodes),
        mode=str(repair.get("mode") or "minimal"),
        page_title="",
        document_root_tag=(
            document_root_tag(html) if issue_node["rule_id"] == "html-has-lang" else None
        ),
        language_tag=repair.get("language_tag"),
    )


def _wcag_refs(tags):
    out: list[str] = []
    for tag in tags:
        if not (tag.startswith("wcag") and len(tag) == 7):
            continue
        digits = tag[4:]
        if digits[0].isdigit() and digits[1].isdigit() and digits[2].isdigit():
            out.append(f"{digits[0]}.{digits[1]}.{digits[2]}")
    return tuple(dict.fromkeys(out))


def _get_provider(provider_name: str):
    """Get a provider instance by name."""
    if provider_name == "null":
        return NullProvider()
    raise ValueError(f"Unknown provider: {provider_name}")


async def run_pipeline_comparison(
    browser_mgr: BrowserManager,
    case: dict,
    repair: dict,
    repeats: int = 3,
) -> dict:
    """Run both pipelines for one repair spec and compare results.

    Returns a comparison record with both pipeline results and a comparison summary.
    """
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
            "old_pipeline": None,
            "new_pipeline": None,
            "comparison": None,
        }

    html = file_path.read_text(encoding="utf-8")
    ruleset = case.get("ruleset") or "wcag2a,wcag2aa,wcag21a,wcag21aa,best-practice"
    viewport = {"width": 1280, "height": 800}

    # Live scan to locate the expected violation.
    try:
        ctx = await browser_mgr.new_context(viewport=viewport)
        page = await ctx.new_page()
        from app.scanner.page_capture import dismiss_dialogs
        from app.scanner.network_guard import block_everything
        from app.scanner.axe_runner import AXE_BUNDLE

        await dismiss_dialogs(page)
        try:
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
        finally:
            await ctx.close()
    except Exception as exc:
        return {
            "case_id": case_id,
            "rule_id": rule_id,
            "node": node,
            "error": f"Detection failed: {exc}",
            "old_pipeline": None,
            "new_pipeline": None,
            "comparison": None,
        }

    # Find the violation with our rule_id and node target.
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
            "error": "Expected violation not found in axe output",
            "old_pipeline": None,
            "new_pipeline": None,
            "comparison": None,
        }

    # Build requests for both pipelines
    document = None
    if case.get("file"):
        doc_path = Path("./benchmark/fixtures") / case.get("file")
        if doc_path.is_file():
            document = html

    old_request = _build_request_without_context(issue_node, repair, html)
    new_request = _build_request_with_context(issue_node, repair, html, document)

    # Build enriched context for the new pipeline
    enriched_context = None
    if document:
        first_node = new_request.nodes[0] if new_request.nodes else None
        snippet = first_node.html_snippet if first_node else ""
        if snippet:
            try:
                enriched_context = build_enriched_context(document, snippet, stylesheets=())
            except ValueError:
                enriched_context = None

    new_context = (
        RepairContext(enriched=enriched_context) if enriched_context is not None else None
    )

    # Run old pipeline (without context) - repeats times
    old_results = []
    for repeat in range(repeats):
        try:
            old_provider = _get_provider(COMPARISON_SETTINGS["repair_provider"])
            old_draft = await old_provider.suggest_repair(old_request)
            selectors = tuple(
                selector for n in old_request.nodes for selector in n.selectors
            )
            original_snippet = (
                old_request.document_root_tag
                or (old_request.nodes[0].html_snippet if old_request.nodes else "")
            )
            validate_repair(
                old_draft.as_payload(),
                mode=old_request.mode,
                original_snippet=original_snippet,
                selectors=selectors,
                wcag_refs=_wcag_refs(list(old_request.wcag_tags)),
            )
            old_results.append({
                "repeat": repeat + 1,
                "draft": old_draft,
                "success": True,
            })
        except AIUnavailableError as exc:
            old_results.append({
                "repeat": repeat + 1,
                "error": str(exc),
                "success": False,
            })
        except AIInvalidOutputError as exc:
            old_results.append({
                "repeat": repeat + 1,
                "error": str(exc),
                "success": False,
            })
        except Exception as exc:
            old_results.append({
                "repeat": repeat + 1,
                "error": f"{type(exc).__name__}: {exc}",
                "success": False,
            })

    # Run new pipeline (with context) - repeats times
    new_results = []
    for repeat in range(repeats):
        try:
            new_provider = _get_provider(COMPARISON_SETTINGS["context_aware_provider"])
            if new_context is not None:
                new_draft = await new_provider.suggest_repair_with_context(
                    new_request, new_context
                )
            else:
                new_draft = await new_provider.suggest_repair(new_request)
            selectors = tuple(
                selector for n in new_request.nodes for selector in n.selectors
            )
            original_snippet = (
                new_request.document_root_tag
                or (new_request.nodes[0].html_snippet if new_request.nodes else "")
            )
            validate_repair(
                new_draft.as_payload(),
                mode=new_request.mode,
                original_snippet=original_snippet,
                selectors=selectors,
                wcag_refs=_wcag_refs(list(new_request.wcag_tags)),
            )
            new_results.append({
                "repeat": repeat + 1,
                "draft": new_draft,
                "success": True,
            })
        except AIUnavailableError as exc:
            new_results.append({
                "repeat": repeat + 1,
                "error": str(exc),
                "success": False,
            })
        except AIInvalidOutputError as exc:
            new_results.append({
                "repeat": repeat + 1,
                "error": str(exc),
                "success": False,
            })
        except Exception as exc:
            new_results.append({
                "repeat": repeat + 1,
                "error": f"{type(exc).__name__}: {exc}",
                "success": False,
            })

    # Compare patch generation
    old_patch_generated = any(r.get("success") for r in old_results)
    new_patch_generated = any(r.get("success") for r in new_results)

    # Compare patch content (for successful runs)
    old_patches = [r["draft"].code_after for r in old_results if r.get("success")]
    new_patches = [r["draft"].code_after for r in new_results if r.get("success")]

    old_patch_hash = (
        hashlib.md5(
            json.dumps(
                {"patch_kind": old_results[0]["draft"].patch_kind, "code_after": old_patches[0]},
                sort_keys=True,
            ).encode()
        ).hexdigest()
        if old_patches
        else None
    )
    new_patch_hash = (
        hashlib.md5(
            json.dumps(
                {"patch_kind": new_results[0]["draft"].patch_kind, "code_after": new_patches[0]},
                sort_keys=True,
            ).encode()
        ).hexdigest()
        if new_patches
        else None
    )

    # Convert drafts to serializable dicts for JSON output
    def _draft_to_dict(draft):
        return {
            "code_before": draft.code_before,
            "code_after": draft.code_after,
            "language": draft.language,
            "patch_kind": draft.patch_kind,
            "rationale": draft.rationale,
            "caveats": list(draft.caveats),
            "wcag_refs": list(draft.wcag_refs),
        }

    # Determine if patches are equivalent
    patches_equivalent = old_patches and new_patches and old_patches[0] == new_patches[0]

    # Compare repeatability
    old_repeatable = _check_repeatability(old_results)
    new_repeatable = _check_repeatability(new_results)

    return {
        "case_id": case_id,
        "rule_id": rule_id,
        "node": node,
        "old_pipeline": {
            "patch_generated": old_patch_generated,
            "patch_hash": old_patch_hash,
            "patch_kind": old_results[0]["draft"].patch_kind if old_results and old_results[0].get("success") else None,
            "repeats": repeats,
            "results": [{"repeat": r.get("repeat"), "success": r.get("success"), "error": r.get("error"), "draft": _draft_to_dict(r["draft"]) if r.get("success") else None} for r in old_results],
            "repeatable": old_repeatable,
            "results_serializable": [
                {"repeat": r["repeat"], "success": r.get("success"), "error": r.get("error"), "draft": _draft_to_dict(r["draft"]) if r.get("success") else None}
                for r in old_results
            ],
        },
        "new_pipeline": {
            "patch_generated": new_patch_generated,
            "patch_hash": new_patch_hash,
            "patch_kind": new_results[0]["draft"].patch_kind if new_results and new_results[0].get("success") else None,
            "repeats": repeats,
            "repeatable": new_repeatable,
            "results_serializable": [
                {"repeat": r["repeat"], "success": r.get("success"), "error": r.get("error"), "draft": _draft_to_dict(r["draft"]) if r.get("success") else None}
                for r in new_results
            ],
        },
        "comparison": {
            "patches_equivalent": patches_equivalent,
            "old_patch_generated": old_patch_generated,
            "new_patch_generated": new_patch_generated,
            "old_repeatable": old_repeatable,
            "new_repeatable": new_repeatable,
            "old_successful_repeats": sum(1 for r in old_results if r.get("success")),
            "new_successful_repeats": sum(1 for r in new_results if r.get("success")),
        },
    }


def _check_repeatability(results: list[dict]) -> bool:
    """Check if the pipeline produced consistent results across repeats."""
    successful = [r for r in results if r.get("success")]
    if len(successful) < 2:
        return False
    patches = [r["draft"].code_after for r in successful]
    return all(p == patches[0] for p in patches)


async def run_all_pipeline_comparisons(
    browser_mgr: BrowserManager,
    dataset_path: str | Path,
    repeats: int = 3,
) -> dict:
    """Run pipeline comparisons for all repair specs in the dataset."""
    raw = json.loads(Path(dataset_path).read_text(encoding="utf-8"))
    case_list = raw.get("cases") or []

    comparisons = []
    for case in case_list:
        for repair in case.get("repairs", []):
            for repeat in range(1, repeats + 1):
                result = await run_pipeline_comparison(browser_mgr, case, repair, repeats=1)
                result["repeat"] = repeat
                comparisons.append(result)
                cid = str(case["id"])
                rid = str(repair.get("rule_id") or "")
                node = str(repair.get("node") or "")
                print(
                    "compare",
                    cid,
                    rid,
                    node,
                    "old:",
                    "ok" if result["old_pipeline"] and result["old_pipeline"].get("patch_generated") else "fail",
                    "new:",
                    "ok" if result["new_pipeline"] and result["new_pipeline"].get("patch_generated") else "fail",
                )

    return {
        "comparisons": comparisons,
        "total_comparisons": len(comparisons),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "settings": COMPARISON_SETTINGS,
    }


def summarize_comparison(comparison_results: dict) -> str:
    """Generate a human-readable summary of pipeline comparison results."""
    comparisons = comparison_results.get("comparisons", [])
    if not comparisons:
        return "No comparisons were run."

    lines = [
        "# Pipeline Comparison Summary",
        "",
        f"**Total comparisons:** {comparison_results.get('total_comparisons', 0)}",
        f"**Generated at:** {comparison_results.get('generated_at', 'unknown')}",
        "",
        "## Settings",
        "",
    ]
    for key, value in comparison_results.get("settings", {}).items():
        lines.append(f"- **{key}:** {value}")
    lines.append("")

    # Aggregate statistics
    old_patch_count = sum(
        1 for c in comparisons
        if c.get("old_pipeline") and c["old_pipeline"].get("patch_generated")
    )
    new_patch_count = sum(
        1 for c in comparisons
        if c.get("new_pipeline") and c["new_pipeline"].get("patch_generated")
    )
    equivalent_count = sum(
        1 for c in comparisons
        if c.get("comparison") and c["comparison"].get("patches_equivalent")
    )
    old_repeatable = sum(
        1 for c in comparisons
        if c.get("old_pipeline") and c["old_pipeline"].get("repeatable")
    )
    new_repeatable = sum(
        1 for c in comparisons
        if c.get("new_pipeline") and c["new_pipeline"].get("repeatable")
    )

    lines.extend([
        "## Aggregate Results",
        "",
        f"- **Old pipeline patched:** {old_patch_count}/{len(comparisons)}",
        f"- **New pipeline patched:** {new_patch_count}/{len(comparisons)}",
        f"- **Patches equivalent:** {equivalent_count}/{len(comparisons)}",
        f"- **Old pipeline repeatable:** {old_repeatable}/{len(comparisons)}",
        f"- **New pipeline repeatable:** {new_repeatable}/{len(comparisons)}",
        "",
    ])

    # Per-case breakdown
    lines.append("## Per-Case Breakdown")
    lines.append("")
    lines.append("| Case ID | Rule ID | Node | Old | New | Equivalent |")
    lines.append("|---------|---------|------|-----|-----|------------|")

    for c in comparisons:
        cid = c.get("case_id", "")
        rid = c.get("rule_id", "")
        node = c.get("node", "")
        old_status = "yes" if c.get("old_pipeline") and c["old_pipeline"].get("patch_generated") else "no"
        new_status = "yes" if c.get("new_pipeline") and c["new_pipeline"].get("patch_generated") else "no"
        equiv = "yes" if c.get("comparison") and c["comparison"].get("patches_equivalent") else "no"
        lines.append(f"| {cid} | {rid} | {node} | {old_status} | {new_status} | {equiv} |")

    lines.append("")

    # Detailed comparison for non-equivalent cases
    non_equivalent = [c for c in comparisons if not (c.get("comparison") and c["comparison"].get("patches_equivalent"))]
    if non_equivalent:
        lines.append("## Non-Equivalent Cases")
        lines.append("")
        for c in non_equivalent:
            lines.append(f"### {c.get('case_id')} - {c.get('rule_id')} ({c.get('node')})")
            lines.append("")
            old = c.get("old_pipeline") or {}
            new = c.get("new_pipeline") or {}
            comp = c.get("comparison") or {}

            lines.append("**Old pipeline:**")
            if old.get("patch_generated"):
                lines.append(f"- Patch generated: yes")
                lines.append(f"- Patch kind: {old.get('patch_kind')}")
                lines.append(f"- Repeatable: {old.get('repeatable')}")
                if old.get("results"):
                    for r in old["results"]:
                        if r.get("success"):
                                                    lines.append(f"  - Repeat {r['repeat']}: {r['draft']['code_after'][:200]}...")
                        else:
                            lines.append(f"  - Repeat {r['repeat']}: ERROR: {r.get('error')}")
            else:
                lines.append("- Patch generated: no")
                if old.get("results"):
                    for r in old["results"]:
                        lines.append(f"  - Repeat {r['repeat']}: ERROR: {r.get('error')}")
            
            lines.append("")
            lines.append("**New pipeline:**")
            if new.get("patch_generated"):
                lines.append(f"- Patch generated: yes")
                lines.append(f"- Patch kind: {new.get('patch_kind')}")
                lines.append(f"- Repeatable: {new.get('repeatable')}")
                if new.get("results"):
                    for r in new["results"]:
                        if r.get("success"):
                            lines.append(f"  - Repeat {r['repeat']}: {r['draft']['code_after'][:200]}...")
                        else:
                            lines.append(f"  - Repeat {r['repeat']}: ERROR: {r.get('error')}")
            else:
                lines.append("- Patch generated: no")
                if new.get("results"):
                    for r in new["results"]:
                        lines.append(f"  - Repeat {r['repeat']}: ERROR: {r.get('error')}")

            lines.append("")
            lines.append("---")
            lines.append("")

    return "\n".join(lines)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Run pipeline comparison")
    parser.add_argument("--dataset", default="benchmark/dataset.json")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--report", default="benchmark/reports/pipeline-comparison.json")
    parser.add_argument("--summary", default="benchmark/reports/pipeline-comparison.md")
    args = parser.parse_args()

    async def main():
        browser_mgr = BrowserManager(headless=True)
        started = await browser_mgr.start()
        if not started:
            raise RuntimeError("Chromium did not start; cannot run the comparison.")
        try:
            results = await run_all_pipeline_comparisons(
                browser_mgr,
                args.dataset,
                repeats=args.repeats,
            )
        finally:
            await browser_mgr.stop()

        report_path = Path(args.report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        json.dump(results, report_path.open("w", encoding="utf-8"), indent=2, ensure_ascii=False)

        summary = summarize_comparison(results)
        Path(args.summary).write_text(summary, encoding="utf-8")

        print(f"Report: {args.report}")
        print(f"Summary: {args.summary}")
        print(f"Total comparisons: {results.get('total_comparisons', 0)}")

    asyncio.run(main())
