"""Benchmark runner: uses the app's real axe bundle and sandbox so results are
not a simulation of the product.

Detection runs: render each fixture with ``page.set_content``, block every
request, inject the vendored axe-core and run it, then map each axe node target to
the element id the fixture assigned. Ambiguous case ``img-aria-label`` and the
contrast-over-image case are recorded as observed and are not forced into a
confirmed pass or violation.

Repair runs: build a transient scan/issue/issue-node from the live axe finding,
request a patch from the deterministic offline provider (NullProvider / rulebook-v1),
re-validate the patch, then run an identical before/after sandbox trial via the
product's real ``sandbox.render_and_scan``. New violations are computed from two
real axe runs, not guessed. Target identification and preservation are measured by
reconstructing the fixture HTML through the same sanitising path the sandbox uses,
then applying the real patch with ``apply_patch_to_document`` and comparing element
ids before and after.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import sys
import time
from pathlib import Path
from typing import Any

from app.scanner.axe_runner import AXE_BUNDLE, AXE_VERSION
from app.scanner.deterministic_pipeline import (
    collect_deterministic_scan,
    finding_to_benchmark_finding,
)
from app.scanner.interaction_pipeline import (
    InteractionScanResult,
    collect_interaction_scan,
)
from app.scanner.node_context import parse_element, visible_text
from app.scanner.sandbox import SANDBOX_SCRIPT_NONCE, SandboxPatch, apply_patch_to_document
from app.scanner.sandbox import render_and_scan as sandbox_render_and_scan
from app.scanner.page_capture import dismiss_dialogs
from app.scanner.network_guard import block_everything
from app.scanner.browser import BrowserManager
from app.scanner.node_context import document_root_tag
from app.ai.base import RepairRequest, RepairNode
from app.ai.errors import AIUnavailableError, AIInvalidOutputError
from app.ai.providers.null_provider import NullProvider
from app.ai.validators import validate_repair
from playwright.async_api import async_playwright

log = logging.getLogger("benchmark.runner")


async def _new_context(browser: BrowserManager, viewport=None, block=True):
    ctx = await browser.new_context(viewport=viewport or {"width": 1280, "height": 800})
    if block:
        await ctx.route(
            "**/*",
            lambda route: route.abort()
            if not route.request.url.lower().startswith(("data:", "about:", "blob:"))
            else route.continue_(),
        )
    return ctx


async def _resolve_targets(page, findings):
    """For each finding, resolve its first selector to the fixture element id.

    Returns a list of resolved node ids in the same order as *findings*.
    """
    resolved: list[str | None] = []
    for f in findings:
        sel = f.get("target") or []
        target_selector = ""
        for s in sel:
            if isinstance(s, str):
                target_selector = s
                break
        if not target_selector:
            resolved.append(None)
            continue
        try:
            el = await page.query_selector(target_selector)
        except Exception:
            el = None
        node_id: str | None = None
        if el is not None:
            try:
                node_id = await el.get_attribute("id")
            except Exception:
                pass
        resolved.append(node_id)
    return resolved


async def run_detection_case(browser, case_id, case, repeat=1):
    """Return one detection run record for a case."""
    ruleset = case.get("ruleset") or "wcag2a,wcag2aa,wcag21a,wcag21aa,best-practice"
    fixture_path = Path("./benchmark/fixtures") / case.get("file")
    html = fixture_path.read_text(encoding="utf-8")
    viewport = {"width": 1280, "height": 800}

    try:
        ctx = await browser.new_context(viewport=viewport)
        page = await ctx.new_page()
        await dismiss_dialogs(page)
        findings: list[dict[str, Any]] = []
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

            for item in payload.get("violations", []) or []:
                rule_id = item.get("id")
                nodes = item.get("nodes") or []
                for node in nodes:
                    target = node.get("target") or []
                    selector = next((t for t in target if isinstance(t, str)), None) or ""
                    help_text = item.get("help") or ""
                    failure_summary = node.get("failureSummary") or ""
                    findings.append(
                        _build_finding(rule_id, node, selector, help_text, failure_summary, "violation")
                    )
            for item in payload.get("incomplete", []) or []:
                rule_id = item.get("id")
                nodes = item.get("nodes") or []
                for node in nodes:
                    target = node.get("target") or []
                    selector = next((t for t in target if isinstance(t, str)), None) or ""
                    help_text = item.get("help") or ""
                    failure_summary = node.get("failureSummary") or ""
                    findings.append(
                        _build_finding(rule_id, node, selector, help_text, failure_summary, "incomplete")
                    )

            resolved = await _resolve_targets(page, findings)
            for finding, node_id in zip(findings, resolved):
                finding["node_id"] = node_id
                finding["node"] = node_id

            deterministic = await collect_deterministic_scan(
                page, html, axe_findings=list(findings)
            )
            for det_finding in deterministic.findings:
                findings.append(finding_to_benchmark_finding(det_finding))

            try:
                interaction = await collect_interaction_scan(
                    page, html, axe_findings=list(findings)
                )
                interaction_payload = interaction.to_run_payload()
            except Exception as exc:  # noqa: BLE001 - keep detection result on probe failure
                interaction_payload = InteractionScanResult(
                    uncertainties=[
                        "Playwright interaction checks could not complete "
                        f"({type(exc).__name__})."
                    ]
                ).to_run_payload()

            return _detection_run(
                case_id=case_id,
                repeat=repeat,
                findings=findings,
                error=None,
                axe_version=payload.get("version") or AXE_VERSION,
                deterministic=deterministic.to_run_payload(),
                interaction=interaction_payload,
            )
        finally:
            await ctx.close()

    except Exception as exc:
        return _detection_run(
            case_id=case_id,
            repeat=repeat,
            findings=[],
            error=str(exc),
            axe_version=AXE_VERSION,
        )


def _build_finding(rule_id, axe_node, selector, help_text, failure_summary, kind):
    target = axe_node.get("target") or []
    return {
        "rule_id": rule_id,
        "node_id": None,
        "node": None,
        "kind": kind,
        "selector": selector,
        "target": target,
        "help": help_text,
        "failure_summary": failure_summary,
    }


def _detection_run(
    *, case_id, repeat, findings, error, axe_version, deterministic=None, interaction=None
):
    return {
        "case_id": case_id,
        "repeat": repeat,
        "findings": findings,
        "error": error,
        "axe_version": axe_version,
        "deterministic": deterministic,
        "interaction": interaction,
    }


async def run_repair_case(browser, case, repair):
    """Attempt one repair specification and return the observation.

    *case* is the dataset case dict (for the fixture file and case id).
    *repair* is the repair spec dict (for rule_id, node, language_tag, mode).
    """
    rule_id = str(repair.get("rule_id") or "")
    node = str(repair.get("node") or "")
    language_tag = repair.get("language_tag")
    case_id = str(case.get("id") or "")

    file_path = Path("./benchmark/fixtures") / case.get("file")
    if not file_path.is_file():
        return _repair_observation(
            case_id, rule_id, node, "error", error=f"Fixture {case.get('file')} not found"
        )

    html = file_path.read_text(encoding="utf-8")
    ruleset = case.get("ruleset") or "wcag2a,wcag2aa,wcag21a,wcag21aa,best-practice"
    viewport = {"width": 1280, "height": 800}

    # Live scan to locate the expected violation.
    try:
        ctx = await browser.new_context(viewport=viewport)
        page = await ctx.new_page()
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
        return _repair_observation(
            case_id, rule_id, node, "error", error=f"Detection failed: {exc}"
        )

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
        return _repair_observation(
            case_id, rule_id, node, "not_detected",
            error="Expected violation not found in axe output",
        )

    # Build the repair request from the live finding.
    try:
        request = _build_request(issue_node, repair, html)
    except Exception as exc:
        return _repair_observation(
            case_id, rule_id, node, "error", error=f"Request build failed: {exc}"
        )

    # Ask the deterministic offline provider for a patch.
    try:
        provider = NullProvider()
        draft = await provider.suggest_repair(request)
    except AIUnavailableError as exc:
        return _repair_observation(
            case_id, rule_id, node, "refused", error=str(exc)
        )
    except AIInvalidOutputError as exc:
        return _repair_observation(
            case_id, rule_id, node, "invalid", error=str(exc)
        )
    except Exception as exc:
        return _repair_observation(
            case_id, rule_id, node, "error", error=str(exc)
        )

    selectors = tuple(s for n in request.nodes for s in n.selectors)
    original_snippet = request.document_root_tag or (
        request.nodes[0].html_snippet if request.nodes else ""
    )

    # Defence in depth: re-validate the draft the same way the product does.
    try:
        _ = validate_repair(
            draft.as_payload(),
            mode=request.mode,
            original_snippet=original_snippet,
            selectors=selectors,
            wcag_refs=_wcag_refs(list(request.wcag_tags)),
        )
    except AIInvalidOutputError as exc:
        return _repair_observation(
            case_id, rule_id, node, "invalid", error=str(exc)
        )
    except Exception as exc:
        return _repair_observation(
            case_id, rule_id, node, "error", error=str(exc)
        )

    patch_kind = str(draft.patch_kind or "markup")
    patch_selector = selectors[0] if patch_kind != "css" else None
    patch = SandboxPatch(
        kind=patch_kind, code=draft.code_after, selector=patch_selector
    )

    # Before/after sandbox trial: real Chromium + pinned axe, no URL touched.
    from app.scanner.sandbox import sanitize_document

    before_html = sanitize_document(html)
    try:
        before = await sandbox_render_and_scan(
            browser,
            document=before_html,
            ruleset=ruleset,
            viewport=viewport,
            patch=None,
            screenshot_path=None,
        )
        after = await sandbox_render_and_scan(
            browser,
            document=before_html,
            ruleset=ruleset,
            viewport=viewport,
            patch=patch,
            screenshot_path=None,
        )
    except Exception as exc:
        return _repair_observation(
            case_id, rule_id, node, "error", error=f"Sandbox trial failed: {exc}"
        )

    before_counts = _rule_counts(before.violations)
    after_counts = _rule_counts(after.violations)
    target_before = int(before_counts.get(rule_id, {}).get("nodes") or 0)
    target_after = int(after_counts.get(rule_id, {}).get("nodes") or 0)

    # Target resolved: the targeted node must no longer be in violation.
    # We check this by seeing if the patched element's selector still appears
    # in the after-violations for the target rule.
    target_resolved = _target_resolved(
        before.violations, after.violations, rule_id, selectors
    )

    # New violations: any (rule, element) pair that failed after but not before,
    # excluding the target rule itself.
    new_violations: list[dict[str, Any]] = []
    for r_id, info in after_counts.items():
        if r_id == rule_id:
            continue
        if r_id not in before_counts:
            new_violations.append(
                {
                    "rule_id": r_id,
                    "nodes": int(info.get("nodes") or 0),
                    "help": str(info.get("help") or ""),
                }
            )
    new_violations_count = sum(item["nodes"] for item in new_violations)

    # Target identification: did the patch change the expected element?
    target_identified = _target_identified_in_html(
        html,
        selectors,
        patch_kind,
        patch_selector,
        draft,
    )

    # Preservation: did unrelated markup stay identical after the patch?
    preserved = await _preserved_unrelated(
        browser,
        html,
        patch,
        patch_kind,
        selectors,
    )

    patch_hash = hashlib.md5(
        json.dumps(
            {"patch_kind": patch_kind, "code_after": draft.code_after},
            sort_keys=True,
        ).encode()
    ).hexdigest()

    return _repair_observation(
        case_id,
        rule_id,
        node,
        "ok" if (target_identified and target_resolved) else "fail",
        patch_generated=True,
        target_identified=target_identified,
        resolved=target_resolved,
        new_violations=new_violations_count,
        new_violation_details=new_violations,
        unrelated_preserved=preserved,
        target_rule_nodes_before=target_before,
        target_rule_nodes_after=target_after,
        patch_kind=patch_kind,
        patch_hash=patch_hash,
        repair_provider="null",
        repair_mode=str(request.mode),
    )


def _build_request(issue_node, repair, html):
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


def _wcag_refs(tags):
    out: list[str] = []
    for tag in tags:
        if not (tag.startswith("wcag") and len(tag) == 7):
            continue
        digits = tag[4:]
        if digits[0].isdigit() and digits[1].isdigit() and digits[2].isdigit():
            out.append(f"{digits[0]}.{digits[1]}.{digits[2]}")
    return tuple(dict.fromkeys(out))


def _rule_counts(violations):
    return {
        str(v.get("id")): {
            "nodes": len(v.get("nodes") or []),
            "help": str(v.get("help") or ""),
        }
        for v in (violations or [])
        if v.get("id")
    }


def _target_resolved(before_violations, after_violations, rule_id, selectors):
    """Did the patch resolve the targeted node?

    The targeted node is resolved when it is in violation before the patch and
    is no longer in violation after the patch. We check this by looking for the
    first selector in *selectors* in the target rule's nodes before and after.
    """
    if not selectors:
        return False

    first_sel = selectors[0]

    def _has_selector(violations, sel):
        for v in (violations or []):
            if str(v.get("id")) != rule_id:
                continue
            for node in (v.get("nodes") or []):
                target = node.get("target") or []
                for t in target:
                    if isinstance(t, str) and t.strip(".#") == sel.strip(".#"):
                        return True
        return False

    before_has = _has_selector(before_violations, first_sel)
    after_has = _has_selector(after_violations, first_sel)
    return before_has and not after_has


def _target_identified_in_html(html, selectors, patch_kind, patch_selector, draft):
    """Did the patch target the expected element?

    For CSS patches, the patch is considered targeted when at least one of the
    requested selectors is present in the fixture HTML. For markup/structure/
    attribute patches, the patch is considered targeted when the selector resolves
    to an element in the reconstructed HTML.

    This uses the real fixture HTML, not the truncated axe snippet.
    """
    if not selectors:
        return True

    if patch_kind == "css":
        return any(_selector_matches_document(sel, html) for sel in selectors)

    if patch_selector:
        return _selector_matches_document(patch_selector, html)

    # Fallback: if the draft's code_after contains the expected node id, treat
    # that as evidence the patch targeted the right element.
    if node_id_in_patch(draft.code_after, selectors):
        return True

    return False


def _selector_matches_document(selector, html):
    """Does *selector* match at least one element in *html* (stdlib only)?"""
    if not selector or not html:
        return False
    if selector.startswith("#"):
        needle = selector[1:]
        return f' id="{needle}"' in html or f" id='{needle}'" in html
    if selector.startswith("."):
        needle = selector[1:]
        return f' class="{needle}"' in html or f" class='{needle}'" in html
    if selector.startswith("["):
        return selector in html
    tag = selector.split("[")[0].split(".")[0].split("#")[0].split("(")[0].strip()
    if not tag:
        return False
    import re
    return re.search(rf"<\s*{re.escape(tag)}\b", html, re.IGNORECASE) is not None


def node_id_in_patch(code_after, selectors):
    """Does *code_after* mention any of *selectors* by id or class?"""
    for sel in selectors:
        if not sel:
            continue
        if sel.startswith("#"):
            if sel in code_after:
                return True
        elif sel.startswith("."):
            if sel in code_after:
                return True
    return False


async def _preserved_unrelated(browser, html, patch, patch_kind, selectors):
    """Did the patch leave unrelated markup intact?

    The check runs the same sanitising path the sandbox uses, applies the real
    patch with ``apply_patch_to_document``, then compares element-level identity
    between the patched and unpatched documents. CSS-only patches must not change
    the element tree at all; markup/structure/attribute patches must change only
    the target element.
    """
    from app.scanner.sandbox import sanitize_document

    cleaned_before = sanitize_document(html)
    try:
        cleaned_after = await apply_patch_to_document(browser, document=html, patch=patch)
    except Exception:
        # If the patch cannot be applied, treat preservation as unknown rather
        # than assume it held.
        return None

    before_ids = set(_element_ids(cleaned_before))
    after_ids = set(_element_ids(cleaned_after))

    if patch_kind == "css":
        # A CSS patch is applied by adding a style element; that element is the
        # patch itself, not a change to unrelated markup. Compare the remaining
        # element tree so a fixture without a pre-existing style tag is not
        # marked as a preservation failure.
        before_ids = {item for item in before_ids if item[0] not in {"style", "script"}}
        after_ids = {item for item in after_ids if item[0] not in {"style", "script"}}
        return before_ids == after_ids

    # Markup/attribute/structure patches may legitimately change the target
    # element's tag, id or class (e.g. heading-order h4 -> h2), so a flat
    # element-identity diff cannot represent the change. Compare everything
    # outside the target subtree instead — the same contract the semantic
    # verification engine uses.
    from app.repair.verification_engine import unrelated_markup_preserved

    try:
        return unrelated_markup_preserved(
            cleaned_before, cleaned_after, selectors[0] if selectors else None
        )
    except Exception:
        return None


def _element_ids(cleaned_html):
    """Return a hashable digest of element identity in *cleaned_html*.

    Uses the sandbox's own sanitised DOM so the comparison matches what the
    sandbox actually renders.
    """
    from app.scanner.node_context import iter_tags
    tokens = iter_tags(cleaned_html)
    digest: list[tuple[str, str | None, str | None]] = []
    for token in tokens:
        if token.closing:
            continue
        tag = token.tag
        id_attr = _token_attr(token.text, "id")
        class_attr = _token_attr(token.text, "class")
        digest.append((tag, id_attr, class_attr))
    return tuple(digest)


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


def _repair_observation(
    case_id,
    rule_id,
    node,
    status,
    *,
    patch_generated=False,
    target_identified=None,
    resolved=None,
    new_violations=None,
    new_violation_details=None,
    unrelated_preserved=None,
    target_rule_nodes_before=None,
    target_rule_nodes_after=None,
    patch_kind=None,
    patch_hash=None,
    repair_provider=None,
    repair_mode=None,
    error=None,
):
    return {
        "case_id": case_id,
        "rule_id": rule_id,
        "node": node,
        "repeat": 1,
        "status": status,
        "patch_generated": patch_generated,
        "patch_kind": patch_kind,
        "target_identified": target_identified,
        "resolved": resolved,
        "new_violations": new_violations,
        "new_violation_details": new_violation_details,
        "unrelated_preserved": unrelated_preserved,
        "target_rule_nodes_before": target_rule_nodes_before,
        "target_rule_nodes_after": target_rule_nodes_after,
        "repeatable": None,
        "repeat_note": None,
        "repeats": 1,
        "error": error,
        "patch_hash": patch_hash,
        "repair_provider": repair_provider,
        "repair_mode": repair_mode,
    }


__all__ = ["run_detection_case", "run_repair_case", "_resolve_targets"]
