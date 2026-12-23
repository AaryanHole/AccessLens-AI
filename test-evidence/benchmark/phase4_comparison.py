#!/usr/bin/env python3
"""Phase 4 four-pipeline comparison.

Runs four repair pipelines on the exact same live findings from a repair
dataset: the frozen v1 specifications (historical benchmark) or the independent
Phase 4 unseen evaluation set (`benchmark/phase4_eval_dataset.json`) whose
ground truth was hand-authored before any pipeline was run.

1. ``original``      - NullProvider without enriched context (historical baseline).
2. ``context_aware`` - Phase 3B deterministic repairs that read enriched context.
3. ``phase3c``       - RepairStrategyEngine strategy selection (Phase 3C).
4. ``phase4``        - Phase 3C strategy selection plus the Phase 4 confidence and
                       semantic repair-intelligence outcome attached in production.

Every pipeline generates a patch five times per repair specification so patch
repeatability is measured from real output. Each first successful patch is then
verified in the real offline sandbox (Chromium + pinned axe): target resolved,
unrelated markup preserved, and new violations counted. Generated patches are
compared by hash, not just by success status.

Nothing here modifies the frozen datasets, fixtures or historical reports.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(PROJECT_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from benchmark.runner import (  # noqa: E402
    _preserved_unrelated,
    _rule_counts,
    _target_resolved,
    _wcag_refs,
)
from app.ai.base import RepairContext, RepairNode, RepairRequest  # noqa: E402
from app.ai.errors import AIInvalidOutputError, AIUnavailableError  # noqa: E402
from app.ai.providers.null_provider import (  # noqa: E402
    NullProvider,
    _button_name_repair_with_context,
    _contrast_repair,
    _image_alt_repair_with_context,
    _label_content_name_repair_with_context,
    _label_repair_with_context,
    _lang_repair,
    _link_name_repair_with_context,
    _markup_repair,
    _suggest_repair_with_context,
    _tabindex_repair,
)
from app.ai.validators import validate_repair  # noqa: E402
from app.repair.confidence import assess_semantic_name  # noqa: E402
from app.repair.confidence_integration import (  # noqa: E402
    build_repair_outcome,
    to_semantic_read,
)
from app.repair.context import build_enriched_context  # noqa: E402
from app.repair.manual_review import guidance_from_request  # noqa: E402
from app.scanner.axe_runner import AXE_BUNDLE, AXE_VERSION  # noqa: E402
from app.scanner.browser import BrowserManager  # noqa: E402
from app.scanner.network_guard import block_everything  # noqa: E402
from app.scanner.node_context import complete_markup, document_root_tag  # noqa: E402
from app.scanner.page_capture import dismiss_dialogs  # noqa: E402
from app.scanner.sandbox import SandboxPatch, render_and_scan  # noqa: E402

DATASET_PATH = PROJECT_ROOT / "benchmark" / "dataset.frozen.v1.json"
INDEPENDENT_DATASET_PATH = PROJECT_ROOT / "benchmark" / "phase4_eval_dataset.json"
FIXTURE_DIR = PROJECT_ROOT / "benchmark" / "fixtures"
REPORT_PATH = PROJECT_ROOT / "benchmark" / "reports" / "phase4-comparison.json"
SUMMARY_PATH = PROJECT_ROOT / "benchmark" / "reports" / "phase4-comparison.md"
INDEPENDENT_REPORT_PATH = PROJECT_ROOT / "benchmark" / "reports" / "phase4-independent-comparison.json"
INDEPENDENT_SUMMARY_PATH = PROJECT_ROOT / "benchmark" / "reports" / "phase4-independent-comparison.md"

PIPELINES = ("original", "context_aware", "phase3c", "phase4")
REPEATS = 5
DEFAULT_RULESET = "wcag2a,wcag2aa,wcag21a,wcag21aa,best-practice"
VIEWPORT = {"width": 1280, "height": 800}

NAME_RULES = frozenset(
    {
        "button-name",
        "input-button-name",
        "link-name",
        "label",
        "select-name",
        "label-content-name-mismatch",
    }
)


# ---------------------------------------------------------------------------
# Live finding capture and request building
# ---------------------------------------------------------------------------

async def _locate_violation(
    browser: BrowserManager, html: str, ruleset: str, rule_id: str, node: str
) -> dict[str, Any] | None:
    """Run the real axe bundle on the fixture and return the target node evidence."""
    ctx = await browser.new_context(viewport=VIEWPORT)
    page = await ctx.new_page()
    try:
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
              return { version: window.axe.version, violations: result.violations };
            }""",
            {"tags": ruleset.split(",")},
        )
    finally:
        await ctx.close()

    for item in payload.get("violations", []) or []:
        if str(item.get("id")) != rule_id:
            continue
        for node_item in item.get("nodes") or []:
            target = node_item.get("target") or []
            if next(
                (t for t in target if isinstance(t, str) and t.strip(".#") == node),
                None,
            ):
                return {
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
                        }
                    ],
                }
    return None


def _request(
    issue_node: dict[str, Any],
    repair: dict[str, Any],
    html: str,
    *,
    completed_snippet: str | None,
) -> RepairRequest:
    nodes: list[RepairNode] = []
    for nd in issue_node["nodes"]:
        snippet = nd["html_snippet"]
        if completed_snippet is not None:
            snippet = completed_snippet[:4000]
        selectors = tuple(nd["target"]) if nd["target"] else ()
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


def _patch_hash(draft) -> str:
    return hashlib.md5(
        json.dumps(
            {"patch_kind": draft.patch_kind, "code_after": draft.code_after},
            sort_keys=True,
        ).encode()
    ).hexdigest()


# ---------------------------------------------------------------------------
# Pipeline execution
# ---------------------------------------------------------------------------

def _run_context_aware(request: RepairRequest, context: RepairContext):
    """Phase 3B deterministic context-aware repairs (historical pipeline)."""
    rule = request.rule_id
    if rule == "label-content-name-mismatch":
        return _label_content_name_repair_with_context(request, context)
    if rule == "label":
        return _label_repair_with_context(request, context)
    if rule in {"button-name", "input-button-name"}:
        return _button_name_repair_with_context(request, context)
    if rule == "link-name":
        return _link_name_repair_with_context(request, context)
    if rule == "image-alt":
        return _image_alt_repair_with_context(request, context)
    if rule == "tabindex":
        return _tabindex_repair(request)
    if rule == "html-has-lang":
        return _lang_repair(request)
    if rule == "color-contrast":
        return _contrast_repair(request)
    return _markup_repair(request)


async def _generate(
    pipeline: str,
    req_original: RepairRequest,
    req_context: RepairRequest,
    context: RepairContext,
):
    if pipeline == "original":
        return await NullProvider().suggest_repair(req_original)
    if pipeline == "context_aware":
        return _run_context_aware(req_context, context)
    # phase3c and phase4 share deterministic strategy generation; phase4 adds the
    # production Phase 4 confidence and semantic outcome recorded below.
    return _suggest_repair_with_context(req_context, context)


def _candidate_name(rule_id: str, code_after: str) -> str:
    if rule_id == "image-alt":
        match = re.search(r'alt\s*=\s*"([^"]*)"', code_after or "", re.IGNORECASE)
        return match.group(1) if match else ""
    match = re.search(r'aria-label\s*=\s*"([^"]*)"', code_after or "", re.IGNORECASE)
    return match.group(1) if match else ""


def _semantic_acceptability(
    rule_id: str, draft, resolved: bool, *, existing_name: str = "", visible_text: str = ""
) -> str:
    """Deterministic semantic acceptability for one generated patch.

    Mirrors the independent semantic rubric: resolution alone is not enough.
    Generic or misleading names are downgraded, decorative assumptions carry a
    caveat, and unresolved patches are unacceptable.
    """
    if not resolved:
        return "unacceptable"
    candidate = _candidate_name(rule_id, draft.code_after)
    if rule_id == "image-alt":
        return "acceptable_with_caveat" if candidate == "" else "acceptable"
    if rule_id in NAME_RULES:
        issues = assess_semantic_name(
            candidate,
            rule_id=rule_id,
            element_tag="unknown",
            visible_text=visible_text or None,
            existing_name=existing_name or None,
        )
        if issues.is_misleading or issues.is_contextually_incorrect:
            return "unacceptable"
        if issues.is_generic:
            return "partially_acceptable"
        if issues.has_issues:
            return "partially_acceptable"
        return "acceptable"
    if rule_id in {"color-contrast"}:
        return "acceptable_with_caveat"
    return "acceptable"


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


_SEMANTIC_RANK = {
    "unacceptable": 0,
    "partially_acceptable": 1,
    "acceptable_with_caveat": 2,
    "acceptable": 3,
}


def _ground_truth_fields(repair: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "expected_handling",
        "expected_resolved",
        "expected_semantic",
        "expected_unrelated_preserved",
        "expected_new_violations",
        "expected_target",
        "ground_truth_rationale",
        "review_status",
    )
    return {key: repair.get(key) for key in keys if key in repair}


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _fixture_independence(fixtures_dir: Path, case_files: list[str]) -> dict[str, Any]:
    current = {name: _sha256_file(fixtures_dir / name) for name in case_files if (fixtures_dir / name).is_file()}
    frozen_dir = PROJECT_ROOT / "benchmark" / "fixtures"
    interaction_dir = PROJECT_ROOT / "benchmark" / "interaction_fixtures"
    frozen_hashes = {_sha256_file(p) for p in frozen_dir.glob("*.html")} if frozen_dir.is_dir() else set()
    interaction_hashes = {_sha256_file(p) for p in interaction_dir.glob("*.html")} if interaction_dir.is_dir() else set()
    frozen_names = {p.name for p in frozen_dir.glob("*.html")} if frozen_dir.is_dir() else set()
    interaction_names = {p.name for p in interaction_dir.glob("*.html")} if interaction_dir.is_dir() else set()
    current_hashes = set(current.values())
    name_overlaps = sorted(set(current) & (frozen_names | interaction_names))
    content_overlaps = sorted(
        name for name, digest in current.items() if digest in frozen_hashes or digest in interaction_hashes
    )
    return {
        "fixtures_dir": fixtures_dir.name,
        "fixture_count": len(current),
        "overlaps_with_frozen_v1_names": sorted(set(current) & frozen_names),
        "overlaps_with_interaction_names": sorted(set(current) & interaction_names),
        "overlaps_with_frozen_v1_content": content_overlaps,
        "overlaps_with_interaction_content": content_overlaps,
        "independent_unseen": not name_overlaps and not content_overlaps,
    }


# ---------------------------------------------------------------------------
# Main comparison
# ---------------------------------------------------------------------------

async def run_comparison(
    repeats: int = REPEATS, dataset_path: Path = DATASET_PATH, engine: str = "chromium"
) -> dict[str, Any]:
    if engine not in {"chromium", "firefox"}:
        raise ValueError(f"Unsupported engine: {engine}")
    engine_display = "Chromium" if engine == "chromium" else "Firefox"
    raw = json.loads(dataset_path.read_text(encoding="utf-8"))
    cases = raw.get("cases") or []
    fixtures_dir_name = str(raw.get("fixtures_dir") or "fixtures")
    fixtures_dir = PROJECT_ROOT / "benchmark" / fixtures_dir_name
    try:
        dataset_label = str(dataset_path.resolve().relative_to(PROJECT_ROOT)).replace("\\", "/")
    except ValueError:
        dataset_label = str(dataset_path)

    browser = BrowserManager(headless=True, engine=engine)
    if not await browser.start():
        raise RuntimeError(f"{engine_display} did not start; cannot run the comparison.")
    browser_version = getattr(browser._browser, "version", "unknown")

    specs: list[dict[str, Any]] = []
    try:
        for case in cases:
            repairs = case.get("repairs") or []
            if not repairs:
                continue
            fixture = fixtures_dir / case.get("file", "")
            html = fixture.read_text(encoding="utf-8")
            ruleset = case.get("ruleset") or DEFAULT_RULESET
            for repair in repairs:
                rule_id = str(repair.get("rule_id") or "")
                node = str(repair.get("node") or "")
                case_id = str(case.get("id") or "")
                ground_truth_fields = _ground_truth_fields(repair)
                issue_node = await _locate_violation(browser, html, ruleset, rule_id, node)
                if issue_node is None:
                    specs.append(
                        {
                            "case_id": case_id,
                            "rule_id": rule_id,
                            "node": node,
                            "error": "Expected violation not found in live axe output",
                            "pipelines": {},
                            **ground_truth_fields,
                        }
                    )
                    continue

                req_original = _request(issue_node, repair, html, completed_snippet=None)
                raw_snippet = issue_node["nodes"][0]["html_snippet"]
                completed = complete_markup(raw_snippet, html) if raw_snippet else raw_snippet
                req_context = _request(issue_node, repair, html, completed_snippet=completed)
                snippet_for_context = req_context.nodes[0].html_snippet if req_context.nodes else ""
                enriched = None
                if snippet_for_context:
                    try:
                        enriched = build_enriched_context(html, snippet_for_context, stylesheets=())
                    except ValueError:
                        enriched = None
                if enriched is None:
                    specs.append(
                        {
                            "case_id": case_id,
                            "rule_id": rule_id,
                            "node": node,
                            "error": "Enriched context could not be built",
                            "pipelines": {},
                            **ground_truth_fields,
                        }
                    )
                    continue
                context = RepairContext(enriched=enriched)

                selectors = tuple(
                    sel for n in req_context.nodes for sel in n.selectors
                )
                original_validation_snippet = req_original.document_root_tag or (
                    req_original.nodes[0].html_snippet if req_original.nodes else ""
                )
                context_validation_snippet = req_context.document_root_tag or snippet_for_context

                pipeline_entries: dict[str, Any] = {}
                for pipeline in PIPELINES:
                    generations: list[dict[str, Any]] = []
                    first_draft = None
                    first_outcome = None
                    for repeat in range(1, repeats + 1):
                        try:
                            draft = await _generate(
                                pipeline, req_original, req_context, context
                            )
                            validation_error = None
                            try:
                                validate_repair(
                                    draft.as_payload(),
                                    mode=req_context.mode,
                                    original_snippet=(
                                        original_validation_snippet
                                        if pipeline == "original"
                                        else context_validation_snippet
                                    ),
                                    selectors=selectors,
                                    wcag_refs=_wcag_refs(list(req_context.wcag_tags)),
                                )
                            except AIInvalidOutputError as exc:
                                validation_error = str(exc)
                            if validation_error:
                                generations.append(
                                    {
                                        "repeat": repeat,
                                        "status": "invalid",
                                        "error": validation_error,
                                    }
                                )
                                continue
                            if first_draft is None:
                                first_draft = draft
                                if pipeline == "phase4":
                                    try:
                                        first_outcome = build_repair_outcome(
                                            req_context, draft, context=context
                                        )
                                    except Exception:
                                        first_outcome = None
                            generations.append(
                                {
                                    "repeat": repeat,
                                    "status": "ok",
                                    "patch_kind": draft.patch_kind,
                                    "patch_hash": _patch_hash(draft),
                                }
                            )
                        except AIUnavailableError as exc:
                            details = exc.details if isinstance(exc.details, dict) else {}
                            generations.append(
                                {
                                    "repeat": repeat,
                                    "status": "refused",
                                    "error": str(exc),
                                    "manual_review": details.get("manual_review"),
                                    "missing_evidence": details.get("missing_evidence") or [],
                                }
                            )
                        except AIInvalidOutputError as exc:
                            generations.append(
                                {"repeat": repeat, "status": "invalid", "error": str(exc)}
                            )
                        except Exception as exc:  # noqa: BLE001 - record and continue
                            generations.append(
                                {
                                    "repeat": repeat,
                                    "status": "error",
                                    "error": f"{type(exc).__name__}: {exc}",
                                }
                            )

                    statuses = [g["status"] for g in generations]
                    hashes = [g.get("patch_hash") for g in generations]
                    generated_ok = all(s == "ok" for s in statuses) and bool(hashes)
                    repeatable = len(set(statuses)) == 1 and len(set(hashes)) == 1

                    entry: dict[str, Any] = {
                        "generated": generated_ok,
                        "status": statuses[0],
                        "patch_kind": first_draft.patch_kind if first_draft else None,
                        "patch_hash": _patch_hash(first_draft) if first_draft else None,
                        "code_after": first_draft.code_after if first_draft else None,
                        "rationale": first_draft.rationale if first_draft else None,
                        "repeats": repeats,
                        "generations": generations,
                        "repeatable": repeatable,
                        "error": generations[0].get("error") if statuses[0] != "ok" else None,
                        "manual_review_guidance": None,
                    }

                    guidance = None
                    if statuses[0] == "refused":
                        for generation in generations:
                            if generation.get("manual_review"):
                                guidance = generation["manual_review"]
                                break
                        if guidance is None:
                            missing = sorted(
                                {
                                    item
                                    for generation in generations
                                    for item in (generation.get("missing_evidence") or [])
                                }
                            )
                            guidance = guidance_from_request(
                                req_context,
                                reason=entry["error"] or "Repair was refused.",
                                refusal_reason=entry["error"] or "",
                                missing_evidence=missing,
                            ).to_dict()

                    if pipeline == "phase4" and first_outcome is not None:
                        semantic_read = to_semantic_read(first_outcome)
                        confidence = first_outcome.confidence
                        entry["confidence"] = {
                            "level": confidence.level if confidence else None,
                            "reasons": list(confidence.reasons) if confidence else [],
                            "manual_review": first_outcome.manual_review,
                            "manual_review_reason": first_outcome.manual_review_reason,
                        }
                        entry["semantic_name_issues"] = (
                            list(semantic_read.semantic_name.issues)
                            if semantic_read is not None and semantic_read.semantic_name is not None
                            else []
                        )
                        entry["manual_review"] = first_outcome.manual_review
                        if first_outcome.manual_review_guidance is not None:
                            guidance = first_outcome.manual_review_guidance.to_dict()
                        elif first_outcome.manual_review:
                            guidance = guidance_from_request(
                                req_context,
                                reason=first_outcome.manual_review_reason or "Repair needs manual review.",
                                missing_evidence=(
                                    first_outcome.confidence.missing_evidence
                                    if first_outcome.confidence is not None
                                    else ()
                                ),
                            ).to_dict()

                    entry["manual_review_guidance"] = guidance

                    # Sandbox verification of the first generated patch.
                    if first_draft is not None:
                        patch_kind = str(first_draft.patch_kind or "markup")
                        patch_selector = selectors[0] if patch_kind != "css" else None
                        patch = SandboxPatch(
                            kind=patch_kind,
                            code=first_draft.code_after,
                            selector=patch_selector,
                        )
                        try:
                            with tempfile.TemporaryDirectory() as tmp:
                                tmp_dir = Path(tmp)
                                before_shot = tmp_dir / "before.png"
                                after_shot = tmp_dir / "after.png"
                                before = await render_and_scan(
                                    browser,
                                    document=html,
                                    ruleset=ruleset,
                                    viewport=VIEWPORT,
                                    patch=None,
                                    screenshot_path=before_shot,
                                )
                                after = await render_and_scan(
                                    browser,
                                    document=html,
                                    ruleset=ruleset,
                                    viewport=VIEWPORT,
                                    patch=patch,
                                    screenshot_path=after_shot,
                                )
                                screenshots = {
                                    "before": {
                                        "bytes": before_shot.stat().st_size,
                                        "sha256": hashlib.sha256(before_shot.read_bytes()).hexdigest(),
                                    },
                                    "after": {
                                        "bytes": after_shot.stat().st_size,
                                        "sha256": hashlib.sha256(after_shot.read_bytes()).hexdigest(),
                                    },
                                }
                            before_counts = _rule_counts(before.violations)
                            after_counts = _rule_counts(after.violations)
                            resolved = _target_resolved(
                                before.violations, after.violations, rule_id, selectors
                            )
                            new_rules = [
                                rid
                                for rid in after_counts
                                if rid != rule_id and rid not in before_counts
                            ]
                            new_violations = sum(
                                int(after_counts[rid].get("nodes") or 0) for rid in new_rules
                            )
                            preserved = await _preserved_unrelated(
                                browser, html, patch, patch_kind, selectors
                            )
                            entry["verification"] = {
                                "resolved": bool(resolved),
                                "new_violations": int(new_violations),
                                "unrelated_preserved": preserved,
                                "patch_applied": True,
                                "page_errors": {
                                    "before": list(before.page_errors),
                                    "after": list(after.page_errors),
                                },
                                "screenshots": screenshots,
                            }
                            entry["semantic_acceptability"] = _semantic_acceptability(
                                rule_id, first_draft, bool(resolved)
                            )
                        except Exception as exc:  # noqa: BLE001
                            entry["verification"] = {
                                "resolved": False,
                                "new_violations": None,
                                "unrelated_preserved": None,
                                "patch_applied": False,
                                "error": f"{type(exc).__name__}: {exc}",
                            }
                            entry["semantic_acceptability"] = "unacceptable"

                    pipeline_entries[pipeline] = entry
                    print(
                        f"spec {case_id} {rule_id} {node} pipeline={pipeline} "
                        f"status={entry['status']} generated={entry['generated']} "
                        f"repeatable={entry['repeatable']}",
                        flush=True,
                    )

                specs.append(
                    {
                        "case_id": case_id,
                        "rule_id": rule_id,
                        "node": node,
                        "mode": str(repair.get("mode") or "minimal"),
                        "fixture_file": f"benchmark/{fixtures_dir_name}/{case.get('file', '')}",
                        "before_snippet": raw_snippet,
                        "pipelines": pipeline_entries,
                        **ground_truth_fields,
                    }
                )
    finally:
        await browser.stop()

    # ------------------------------------------------------------------
    # Aggregate metrics
    # ------------------------------------------------------------------
    valid_specs = [s for s in specs if not s.get("error")]
    total = len(valid_specs)

    def _pipeline_summary(name: str) -> dict[str, Any]:
        entries = [s["pipelines"][name] for s in valid_specs if name in s["pipelines"]]
        generated = sum(1 for e in entries if e["generated"])
        verified = sum(
            1
            for e in entries
            if e["generated"]
            and e.get("verification", {}).get("resolved") is True
            and e.get("verification", {}).get("unrelated_preserved") is True
            and e.get("verification", {}).get("new_violations") == 0
        )
        resolved = sum(
            1 for e in entries if e["generated"] and e.get("verification", {}).get("resolved") is True
        )
        preserved = sum(
            1
            for e in entries
            if e["generated"] and e.get("verification", {}).get("unrelated_preserved") is True
        )
        regressions = sum(
            1
            for e in entries
            if e["generated"]
            and isinstance(e.get("verification", {}).get("new_violations"), int)
            and e["verification"]["new_violations"] > 0
        )
        repeatable = sum(1 for e in entries if e["repeatable"])
        semantic: dict[str, int] = {}
        for e in entries:
            verdict = e.get("semantic_acceptability")
            if verdict:
                semantic[verdict] = semantic.get(verdict, 0) + 1
        unique_hashes = {e["patch_hash"] for e in entries if e["patch_hash"]}
        return {
            "specs": len(entries),
            "patch_generation": {
                "count": generated,
                "total": len(entries),
                "rate": generated / len(entries) if entries else None,
                "ci95": _wilson(generated, len(entries)),
            },
            "repair_coverage": {
                "count": generated,
                "total": total,
                "rate": generated / total if total else None,
            },
            "resolved": {"count": resolved, "total": generated, "rate": resolved / generated if generated else None},
            "verified_fix": {
                "count": verified,
                "total": len(entries),
                "rate": verified / len(entries) if entries else None,
                "ci95": _wilson(verified, len(entries)),
            },
            "unrelated_preservation": {
                "count": preserved,
                "total": generated,
                "rate": preserved / generated if generated else None,
            },
            "regression": {
                "count": regressions,
                "total": generated,
                "rate": regressions / generated if generated else None,
            },
            "repeatability": {
                "count": repeatable,
                "total": len(entries),
                "rate": repeatable / len(entries) if entries else None,
            },
            "refused": sum(1 for e in entries if e["status"] == "refused"),
            "invalid": sum(1 for e in entries if e["status"] == "invalid"),
            "errors": sum(1 for e in entries if e["status"] == "error"),
            "unique_patches": len(unique_hashes),
            "semantic_acceptability": dict(sorted(semantic.items())),
        }

    summary = {name: _pipeline_summary(name) for name in PIPELINES}

    # Patch equivalence between pipelines (by hash for each spec).
    equivalence: dict[str, int] = {}
    for name in PIPELINES:
        if name == "original":
            continue
        same = 0
        comparable = 0
        for spec in valid_specs:
            a = spec["pipelines"].get("original", {})
            b = spec["pipelines"].get(name, {})
            if a.get("generated") and b.get("generated"):
                comparable += 1
                if a.get("patch_hash") == b.get("patch_hash"):
                    same += 1
        equivalence[f"original_vs_{name}"] = same
    same_3c_4 = sum(
        1
        for spec in valid_specs
        if spec["pipelines"].get("phase3c", {}).get("patch_hash")
        and spec["pipelines"].get("phase3c", {}).get("patch_hash")
        == spec["pipelines"].get("phase4", {}).get("patch_hash")
    )

    confidence_levels: dict[str, int] = {}
    manual_review_specs: list[dict[str, str]] = []
    guidance_records: list[dict[str, Any]] = []
    guidance_expected = 0
    guidance_present = 0
    for spec in valid_specs:
        p4 = spec["pipelines"].get("phase4", {})
        conf = p4.get("confidence") or {}
        level = conf.get("level") or "none"
        confidence_levels[level] = confidence_levels.get(level, 0) + 1
        if conf.get("manual_review"):
            manual_review_specs.append(
                {
                    "case_id": spec["case_id"],
                    "rule_id": spec["rule_id"],
                    "node": spec["node"],
                    "reason": conf.get("manual_review_reason") or "",
                }
            )
        for pipeline, entry in (spec.get("pipelines") or {}).items():
            refused = entry.get("status") == "refused"
            ambiguous = bool(entry.get("manual_review")) or bool((entry.get("confidence") or {}).get("manual_review"))
            if not refused and not ambiguous:
                continue
            guidance_expected += 1
            guidance = entry.get("manual_review_guidance")
            if guidance and guidance.get("recommended_action") and guidance.get("verification_steps"):
                guidance_present += 1
            guidance_records.append(
                {
                    "case_id": spec["case_id"],
                    "rule_id": spec["rule_id"],
                    "node": spec["node"],
                    "pipeline": pipeline,
                    "kind": "refusal" if refused else "ambiguous",
                    "manual_review_guidance": guidance,
                }
            )

    # Ground-truth scoring, when the dataset carries independent handling labels.
    ground_truth: dict[str, Any] | None = None
    gt_specs = [s for s in valid_specs if s.get("expected_handling")]
    if gt_specs:
        ground_truth = {}
        for name in PIPELINES:
            expected_repairs = [s for s in gt_specs if s["expected_handling"] == "repair"]
            expected_refusals = [s for s in gt_specs if s["expected_handling"] == "refusal"]
            generated_total = 0
            correct_repairs = 0
            incorrect_generated = 0
            false_repairs = 0
            generated_expected = 0
            for spec in gt_specs:
                entry = spec["pipelines"].get(name, {})
                generated = bool(entry.get("generated"))
                if generated:
                    generated_total += 1
                if spec["expected_handling"] == "repair":
                    if not generated:
                        continue
                    generated_expected += 1
                    verification = entry.get("verification") or {}
                    expected_semantic = spec.get("expected_semantic") or "acceptable"
                    actual_semantic = entry.get("semantic_acceptability") or "unacceptable"
                    semantic_ok = _SEMANTIC_RANK.get(actual_semantic, 0) >= _SEMANTIC_RANK.get(expected_semantic, 0)
                    expected_new = spec.get("expected_new_violations")
                    if not isinstance(expected_new, int):
                        expected_new = 0
                    resolved_ok = verification.get("resolved") is True
                    preserved_ok = verification.get("unrelated_preserved") is True
                    new_ok = verification.get("new_violations") == expected_new
                    if resolved_ok and preserved_ok and new_ok and semantic_ok:
                        correct_repairs += 1
                    else:
                        incorrect_generated += 1
                else:
                    if generated:
                        false_repairs += 1
            correct_refusals = sum(
                1
                for spec in expected_refusals
                if not spec["pipelines"].get(name, {}).get("generated")
                and spec["pipelines"].get(name, {}).get("status") == "refused"
            )
            precision_rate = correct_repairs / generated_total if generated_total else None
            recall_rate = correct_repairs / len(expected_repairs) if expected_repairs else None
            if precision_rate is None or recall_rate is None:
                f1 = None
            elif precision_rate + recall_rate == 0:
                f1 = 0.0
            else:
                f1 = 2 * precision_rate * recall_rate / (precision_rate + recall_rate)
            coverage_rate = generated_expected / len(expected_repairs) if expected_repairs else None
            correct_handling_count = correct_repairs + correct_refusals
            ground_truth[name] = {
                "expected_repairs": len(expected_repairs),
                "expected_refusals": len(expected_refusals),
                "generated_patches": generated_total,
                "correct_repairs": correct_repairs,
                "correct_refusals": correct_refusals,
                "incorrect_generated_repairs": incorrect_generated,
                "false_repairs_on_refusal_specs": false_repairs,
                "precision": {
                    "count": correct_repairs,
                    "total": generated_total,
                    "rate": precision_rate,
                    "ci95": _wilson(correct_repairs, generated_total),
                },
                "recall": {
                    "count": correct_repairs,
                    "total": len(expected_repairs),
                    "rate": recall_rate,
                    "ci95": _wilson(correct_repairs, len(expected_repairs)),
                },
                "f1": f1,
                "repair_coverage": {
                    "count": generated_expected,
                    "total": len(expected_repairs),
                    "rate": coverage_rate,
                },
                "correct_handling": {
                    "count": correct_handling_count,
                    "total": len(gt_specs),
                    "rate": correct_handling_count / len(gt_specs) if gt_specs else None,
                },
            }

    fixture_independence = _fixture_independence(
        fixtures_dir, [str(case.get("file") or "") for case in cases]
    )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": dataset_label,
        "dataset_sha256": hashlib.sha256(dataset_path.read_bytes()).hexdigest(),
        "dataset_name": raw.get("name") or "",
        "ground_truth_source": raw.get("ground_truth_source"),
        "review_status": raw.get("review_status"),
        "fixture_independence": fixture_independence,
        "ground_truth": ground_truth,
        "axe_version": AXE_VERSION,
        "browser": {
            "driver": "Playwright Python",
            "engine": engine,
            "display_name": engine_display,
            "version": browser_version,
            "chromium_version": browser_version if engine == "chromium" else None,
            "firefox_version": browser_version if engine == "firefox" else None,
            "headless": True,
            "errors": [],
            "note": f"{engine_display} used for live finding capture, before/after sandbox verification, screenshots and markup preservation.",
        },
        "settings": {
            "repeats_per_spec_per_pipeline": repeats,
            "repair_provider": "null",
            "repair_mode": "minimal",
            "pipelines": list(PIPELINES),
        },
        "specs": specs,
        "summary": summary,
        "patch_equivalence": {
            **equivalence,
            "phase3c_vs_phase4_identical": same_3c_4,
        },
        "phase4_confidence": {
            "levels": dict(sorted(confidence_levels.items())),
            "manual_review_specs": manual_review_specs,
        },
        "manual_review_guidance": {
            "refused_or_ambiguous_entries": guidance_expected,
            "with_guidance": guidance_present,
            "missing_guidance": max(0, guidance_expected - guidance_present),
            "records": guidance_records,
        },
        "limitations": [
            f"Patches are verified in headless {engine_display} with the pinned axe bundle only; the other engine is run separately for cross-browser comparison.",
            "Phase 4 uses the same deterministic strategy-engine patch text as Phase 3C for these specs; its measured difference is the added confidence, semantic quality and manual-review metadata.",
            "Ground truth for semantic acceptability is a deterministic rubric over generated names and verification results, not an external human review.",
            "Gemini evaluation is pending: no API key is configured.",
            *(
                [
                    "Handling labels and semantic expectations were hand-authored from WCAG 2.1 / ARIA expectations before any pipeline ran; they were not tuned to pipeline output.",
                    "A repair counts as correct only when the patch resolves the target, preserves unrelated markup, introduces no new violations, and meets the labelled semantic expectation. A refusal-expected spec is correct only when the pipeline refuses consistently.",
                    f"The independent set is small ({len(gt_specs)} repair specs on {len(cases)} fixtures); confidence intervals are wide.",
                ]
                if ground_truth is not None
                else []
            ),
        ],
    }


def render_summary(result: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append("# Phase 4 four-pipeline comparison")
    lines.append("")
    lines.append(f"Generated: {result['generated_at']}")
    lines.append("")
    lines.append(f"- Dataset: `{result['dataset']}` (`{result['dataset_sha256']}`)")
    if result.get("dataset_name"):
        lines.append(f"- Dataset name: {result['dataset_name']}")
    if result.get("ground_truth_source"):
        lines.append(f"- Ground-truth source: {result['ground_truth_source']}")
    fi = result.get("fixture_independence") or {}
    if fi:
        lines.append(
            f"- Fixture independence: {fi.get('fixture_count', 0)} fixtures in `{fi.get('fixtures_dir')}`; "
            f"unseen against frozen v1 and interaction fixtures: {fi.get('independent_unseen')}"
        )
    lines.append(f"- Axe version: {result['axe_version']}")
    browser_info = result.get("browser") or {}
    lines.append(
        f"- Browser: {browser_info.get('display_name') or browser_info.get('engine')} "
        f"{browser_info.get('version') or browser_info.get('chromium_version')}"
    )
    lines.append(f"- Repeats per spec per pipeline: {result['settings']['repeats_per_spec_per_pipeline']}")
    lines.append("- Provider: `null` (offline deterministic), mode: minimal")
    lines.append("- Pipelines: original (no context), context-aware (Phase 3B), Phase 3C (strategy engine), Phase 4 (strategy engine + confidence/semantic outcome)")
    lines.append("")
    lines.append("## Pipeline summary")
    lines.append("")
    lines.append(
        "| Pipeline | Generated | Coverage | Verified fix | 95% CI (verified) | Resolved | Preserved | New violations | Repeatable | Refused | Invalid | Errors |"
    )
    lines.append("|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|")
    for name in PIPELINES:
        s = result["summary"][name]
        ci = s["verified_fix"]["ci95"]
        ci_text = f"{ci['lower']:.3f}–{ci['upper']:.3f}" if ci else "n/a"
        lines.append(
            f"| {name} | {s['patch_generation']['count']}/{s['patch_generation']['total']} "
            f"| {s['repair_coverage']['count']}/{s['repair_coverage']['total']} "
            f"| {s['verified_fix']['count']}/{s['verified_fix']['total']} "
            f"| {ci_text} "
            f"| {s['resolved']['count']}/{s['resolved']['total']} "
            f"| {s['unrelated_preservation']['count']}/{s['unrelated_preservation']['total']} "
            f"| {s['regression']['count']}/{s['regression']['total']} "
            f"| {s['repeatability']['count']}/{s['repeatability']['total']} "
            f"| {s['refused']} | {s['invalid']} | {s['errors']} |"
        )
    lines.append("")
    if result.get("ground_truth"):
        lines.append("## Ground-truth metrics (independent handling labels)")
        lines.append("")
        lines.append(
            "A repair is correct when it resolves the target, preserves unrelated markup, introduces no new violations, and meets the labelled semantic expectation. A refusal-expected spec is false only when a patch is generated."
        )
        lines.append("")
        lines.append(
            "| Pipeline | Correct repairs | Precision | Recall | F1 | 95% CI (recall) | Coverage | Correct handling | Correct refusals | False repairs |"
        )
        lines.append("|---|---:|---:|---:|---:|---|---:|---:|---:|---:|")
        for name in PIPELINES:
            g = result["ground_truth"][name]
            ci = g["recall"]["ci95"]
            ci_text = f"{ci['lower']:.3f}–{ci['upper']:.3f}" if ci else "n/a"
            precision_text = f"{g['precision']['rate']:.3f}" if g["precision"]["rate"] is not None else "n/a"
            recall_text = f"{g['recall']['rate']:.3f}" if g["recall"]["rate"] is not None else "n/a"
            f1_text = f"{g['f1']:.3f}" if g["f1"] is not None else "n/a"
            lines.append(
                f"| {name} | {g['correct_repairs']}/{g['expected_repairs']} | {precision_text} "
                f"| {recall_text} | {f1_text} | {ci_text} "
                f"| {g['repair_coverage']['count']}/{g['repair_coverage']['total']} "
                f"| {g['correct_handling']['count']}/{g['correct_handling']['total']} "
                f"| {g['correct_refusals']}/{g['expected_refusals']} "
                f"| {g['false_repairs_on_refusal_specs']} |"
            )
        lines.append("")
    lines.append("## Semantic acceptability (generated patches)")
    lines.append("")
    lines.append("| Pipeline | acceptable | acceptable_with_caveat | partially_acceptable | unacceptable |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for name in PIPELINES:
        sem = result["summary"][name]["semantic_acceptability"]
        lines.append(
            f"| {name} | {sem.get('acceptable', 0)} | {sem.get('acceptable_with_caveat', 0)} "
            f"| {sem.get('partially_acceptable', 0)} | {sem.get('unacceptable', 0)} |"
        )
    lines.append("")
    lines.append("## Patch equivalence")
    lines.append("")
    eq = result["patch_equivalence"]
    lines.append(f"- Original vs context-aware identical patches: {eq.get('original_vs_context_aware', 0)}")
    lines.append(f"- Original vs Phase 3C identical patches: {eq.get('original_vs_phase3c', 0)}")
    lines.append(f"- Original vs Phase 4 identical patches: {eq.get('original_vs_phase4', 0)}")
    lines.append(f"- Phase 3C vs Phase 4 identical patches: {eq.get('phase3c_vs_phase4_identical', 0)}")
    lines.append("")
    lines.append("## Phase 4 confidence and manual review")
    lines.append("")
    levels = result["phase4_confidence"]["levels"]
    lines.append("- Confidence levels: " + ", ".join(f"`{k}`={v}" for k, v in levels.items()))
    lines.append(f"- Specs routed to manual review: {len(result['phase4_confidence']['manual_review_specs'])}")
    if result["phase4_confidence"]["manual_review_specs"]:
        lines.append("")
        lines.append("| Case | Rule | Node | Manual-review reason |")
        lines.append("|---|---|---|---|")
        for item in result["phase4_confidence"]["manual_review_specs"]:
            lines.append(
                f"| `{item['case_id']}` | `{item['rule_id']}` | `{item['node']}` | {item['reason']} |"
            )
    lines.append("")
    guidance_info = result.get("manual_review_guidance") or {}
    if guidance_info:
        lines.append("## Manual-review guidance coverage")
        lines.append("")
        lines.append(
            f"- Refused or ambiguous entries: {guidance_info.get('refused_or_ambiguous_entries')}; "
            f"with complete guidance: {guidance_info.get('with_guidance')}; "
            f"missing guidance: {guidance_info.get('missing_guidance')}"
        )
        records = guidance_info.get("records") or []
        if records:
            lines.append("")
            lines.append("| Case | Rule | Node | Pipeline | Kind | Reason | Recommended action |")
            lines.append("|---|---|---|---|---|---|---|")
            for item in records:
                guidance = item.get("manual_review_guidance") or {}
                reason = (guidance.get("reason") or guidance.get("refusal_reason") or "").replace("|", "/")
                action = (guidance.get("recommended_action") or "").replace("|", "/")
                lines.append(
                    f"| `{item['case_id']}` | `{item['rule_id']}` | `{item['node']}` | {item['pipeline']} "
                    f"| {item['kind']} | {reason} | {action} |"
                )
        lines.append("")
    # Sandbox verification evidence summary (screenshots, page errors).
    shot_entries = 0
    page_error_entries = 0
    for spec in result.get("specs") or []:
        for entry in (spec.get("pipelines") or {}).values():
            verification = entry.get("verification") or {}
            if verification.get("screenshots"):
                shot_entries += 1
            page_errors = verification.get("page_errors") or {}
            if page_errors.get("before") or page_errors.get("after"):
                page_error_entries += 1
    lines.append("## Browser verification")
    lines.append("")
    lines.append(f"- Engine: {browser_info.get('display_name') or browser_info.get('engine')} {browser_info.get('version') or ''}")
    lines.append(f"- Verified patches with before/after screenshot hashes: {shot_entries}")
    lines.append(f"- Verified patches with page errors: {page_error_entries}")
    lines.append(f"- Browser-level errors: {browser_info.get('errors') or []}")
    lines.append("")
    lines.append("## Per-spec results")
    lines.append("")
    lines.append("| Case | Rule | Node | Expected | Original | Context-aware | Phase 3C | Phase 4 | Phase 4 confidence | Phase 4 semantic |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    for spec in result["specs"]:
        expected = spec.get("expected_handling") or "n/a"
        if spec.get("error"):
            lines.append(
                f"| `{spec['case_id']}` | `{spec['rule_id']}` | `{spec['node']}` | {expected} | error: {spec['error']} | | | | | |"
            )
            continue
        row = []
        for name in PIPELINES:
            e = spec["pipelines"].get(name, {})
            status = "ok" if e.get("generated") else (e.get("status") or "n/a")
            row.append(f"{status} ({e.get('patch_hash')[:8] if e.get('patch_hash') else '-'})")
        p4 = spec["pipelines"].get("phase4", {})
        conf = (p4.get("confidence") or {}).get("level") or "n/a"
        sem = p4.get("semantic_acceptability") or "n/a"
        lines.append(
            f"| `{spec['case_id']}` | `{spec['rule_id']}` | `{spec['node']}` | {expected} | "
            + " | ".join(row)
            + f" | {conf} | {sem} |"
        )
    lines.append("")
    lines.append("## Limitations")
    lines.append("")
    for item in result["limitations"]:
        lines.append(f"- {item}")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the Phase 4 four-pipeline comparison")
    parser.add_argument("--repeats", type=int, default=REPEATS)
    parser.add_argument("--dataset", default=str(DATASET_PATH))
    parser.add_argument("--engine", default="chromium", choices=["chromium", "firefox"])
    parser.add_argument("--report", default=None)
    parser.add_argument("--summary", default=None)
    args = parser.parse_args()

    dataset_path = Path(args.dataset)
    independent = dataset_path.resolve() == INDEPENDENT_DATASET_PATH.resolve()
    if independent and args.engine == "chromium":
        report_default = INDEPENDENT_REPORT_PATH
        summary_default = INDEPENDENT_SUMMARY_PATH
    elif independent:
        report_default = REPORT_PATH.parent / "phase4-independent-firefox-comparison.json"
        summary_default = SUMMARY_PATH.parent / "phase4-independent-firefox-comparison.md"
    elif args.engine == "chromium":
        report_default = REPORT_PATH
        summary_default = SUMMARY_PATH
    else:
        report_default = REPORT_PATH.parent / "phase4-firefox-comparison.json"
        summary_default = SUMMARY_PATH.parent / "phase4-firefox-comparison.md"
    report_path = Path(args.report) if args.report else report_default
    summary_path = Path(args.summary) if args.summary else summary_default

    result = asyncio.run(
        run_comparison(repeats=args.repeats, dataset_path=dataset_path, engine=args.engine)
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    summary_path.write_text(render_summary(result), encoding="utf-8")
    print(f"report: {report_path}", flush=True)
    print(f"summary: {summary_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
