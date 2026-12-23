"""VERIFY: trial a validated patch in an offline reconstruction and report honestly.

Both sides of the comparison are real axe 4.14.1 runs:

* **before** renders the captured local document and records every rule's nodes;
* **after** renders the same document with the patch applied (or, for a structural
  patch, the patched document itself) and records the same rules.

The status is derived only from those two observations. If the sandbox cannot
reproduce the original finding, the result is ``error`` — never a fabricated pass.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.base import RepairDraft
from app.ai.errors import AIInvalidOutputError
from app.ai.validators import validate_repair
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.logging import get_logger
from app.models import Issue, Repair, Scan, ScanPage
from app.repositories import repairs as repair_repo
from app.repair.verification_engine import dom_diff, verify_semantic_repair
from app.scanner.evidence import safe_path, scan_dir
from app.scanner.sandbox import (
    MAX_PREVIEW_BYTES,
    SandboxPatch,
    SandboxScan,
    apply_patch_to_document,
    build_fallback_document,
    render_and_scan,
    render_patch_pair,
)
from app.schemas.repair import SandboxPreviewConfidence, SandboxPreviewRead, VerificationRead

logger = get_logger(__name__)


def _selectors(issue: Issue) -> tuple[str, ...]:
    first = sorted(issue.nodes, key=lambda item: item.ordinal)[0] if issue.nodes else None
    if first is None:
        return ()
    try:
        value = json.loads(first.target_selectors or "[]")
    except ValueError:
        return ()
    return tuple(str(item) for item in value) if isinstance(value, list) else ()


def _snippet(issue: Issue) -> str:
    first = sorted(issue.nodes, key=lambda item: item.ordinal)[0] if issue.nodes else None
    return (first.html_snippet or "") if first is not None else ""


def _load_document(settings: Settings, scan: Scan, page: ScanPage, issue: Issue) -> str:
    """The controlled local copy: captured HTML, or a minimal shell as fallback."""
    if page.document_path:
        try:
            path = safe_path(settings.evidence_dir, scan.id, page.document_path)
            if path.is_file():
                text = path.read_text(encoding="utf-8", errors="ignore")
                if text.strip():
                    return text
        except (ValueError, OSError):
            logger.info("document_unavailable", extra={"event": "verify.document_unavailable"})
    return build_fallback_document(_snippet(issue) or "<main></main>")


def _rule_counts(violations: list[dict]) -> dict[str, dict[str, object]]:
    counts: dict[str, dict[str, object]] = {}
    for violation in violations:
        rule_id = str(violation.get("id") or "").strip()
        if not rule_id:
            continue
        nodes = violation.get("nodes") if isinstance(violation.get("nodes"), list) else []
        counts[rule_id] = {
            "title": str(violation.get("help") or rule_id),
            "nodes": len(nodes),
        }
    return counts


def _regressions(
    before: dict[str, dict[str, object]],
    after: dict[str, dict[str, object]],
    target: str,
) -> list[dict[str, object]]:
    """Rules that fail now and did not fail before (the target rule excluded)."""
    return [
        {
            "rule_id": rule_id,
            "title": str(info.get("title") or rule_id),
            "nodes": int(info.get("nodes") or 0),
        }
        for rule_id, info in sorted(after.items())
        if rule_id != target and rule_id not in before
    ]


def _status(before_nodes: int, after_nodes: int, new_violations: int) -> str:
    if before_nodes == 0:
        return "error"
    if after_nodes == 0 and new_violations == 0:
        return "pass"
    if new_violations == 0 and after_nodes >= before_nodes:
        return "fail"
    return "partial"


def _notes(
    status: str,
    rule_id: str,
    before_nodes: int,
    after_nodes: int,
    regressions: list[dict[str, object]],
) -> str:
    resolved = max(0, before_nodes - after_nodes)
    if status == "pass":
        return f"Resolved {resolved} of {before_nodes} {rule_id} node(s). No new violations."
    if status == "fail":
        return (
            f"{after_nodes} of {before_nodes} {rule_id} node(s) still fail. "
            "The patch did not improve this finding."
        )
    if status == "partial":
        base = f"Resolved {resolved} of {before_nodes} {rule_id} node(s)."
        if regressions:
            names = ", ".join(f"{item['rule_id']} ({item['nodes']} node(s))" for item in regressions)
            return f"{base} New violations introduced: {names}."
        return f"{base} {after_nodes} node(s) still fail."
    return ""


async def _run_trials(
    settings: Settings,
    browser,  # type: ignore[no-untyped-def]
    *,
    repair_id: str,
    document: str,
    draft: RepairDraft,
    scan: Scan,
    issue: Issue,
) -> tuple[SandboxScan, SandboxScan]:
    ruleset = scan.ruleset
    try:
        viewport = json.loads(scan.viewport_json)
        viewport = {
            "width": int(viewport.get("width", 1280)),
            "height": int(viewport.get("height", 800)),
        }
    except (ValueError, TypeError, AttributeError):
        viewport = {"width": 1280, "height": 800}

    directory = scan_dir(settings.evidence_dir, scan.id)
    before = await render_and_scan(
        browser,
        document=document,
        ruleset=ruleset,
        viewport=viewport,
        screenshot_path=directory / f"verify-{repair_id}-before.png",
    )

    if draft.patch_kind == "structure":
        after = await render_and_scan(
            browser,
            document=draft.code_after,
            ruleset=ruleset,
            viewport=viewport,
            screenshot_path=directory / f"verify-{repair_id}-after.png",
        )
    else:
        selector = (_selectors(issue) or (None,))[0]
        after = await render_and_scan(
            browser,
            document=document,
            ruleset=ruleset,
            viewport=viewport,
            patch=SandboxPatch(
                kind=draft.patch_kind,
                code=draft.code_after,
                selector=selector,
            ),
            screenshot_path=directory / f"verify-{repair_id}-after.png",
        )
    return before, after


async def _store_error(
    session: AsyncSession,
    repair: Repair,
    *,
    message: str,
    duration_ms: int,
) -> VerificationRead:
    row = await repair_repo.create_verification(
        session,
        repair_id=repair.id,
        status="error",
        rule_id=repair.issue.rule_id,
        violations_before=0,
        violations_after=0,
        new_violations=0,
        nodes_total=0,
        nodes_resolved=0,
        evidence=None,
        notes=message,
        duration_ms=duration_ms,
    )
    await repair_repo.set_status(session, repair, "failed")
    return repair_repo.to_verification_read(row)


def _preview_confidence(repair: Repair, draft: RepairDraft, issue: Issue) -> SandboxPreviewConfidence | None:
    """Best-effort confidence for a sandbox preview.

    The preview is not a verification result, so the confidence is descriptive only.
    When confidence is not available, the field stays absent.
    """
    from app.repair.confidence_integration import Confidence, SemanticNameIssues, assess_semantic_name, to_semantic_read
    from app.schemas.repair import SandboxPreviewConfidence

    candidate_name = ""
    if draft.patch_kind == "markup" and draft.code_after:
        import re
        match = re.search(r'aria-label\s*=\s*"([^"]*)"', draft.code_after, re.IGNORECASE)
        if match:
            candidate_name = match.group(1)
        else:
            match = re.search(r"aria-label\s*=\s*'([^']*)'", draft.code_after, re.IGNORECASE)
            if match:
                candidate_name = match.group(1)

    semantic_name = assess_semantic_name(
        candidate_name,
        rule_id=issue.rule_id,
        element_tag=_target_tag_from_request_like(issue),
        visible_text=_snippet(issue),
        existing_name="",
    )

    level = None
    reasons: list[str] = []
    suggested_review_before_apply = False
    review_reason = None

    if semantic_name.has_issues:
        suggested_review_before_apply = True
        review_reason = "The previewed patch carries a semantic concern: " + ", ".join(semantic_name.issues)
        reasons.append(review_reason)

    if draft.patch_kind == "markup" and semantic_name.is_generic:
        level = "manual_review"
        reasons.append("The previewed accessible name is generic.")

    if draft.patch_kind == "markup" and semantic_name.is_misleading:
        if level != "manual_review":
            level = "manual_review"
        reasons.append("The previewed accessible name suggests a different action than the visible text.")

    if draft.patch_kind == "markup" and semantic_name.is_contextually_incorrect:
        if level != "manual_review":
            level = "probable"
        reasons.append("The previewed accessible name does not match nearby label or context.")

    if not suggested_review_before_apply and not reasons:
        if draft.patch_kind in {"markup", "attribute", "structure"}:
            level = "probable"
            reasons.append("Previewed markup patch; verification is required before claiming a fix.")
        elif draft.patch_kind == "css":
            level = "probable"
            reasons.append("Previewed CSS patch; verification is required before claiming a fix.")
        elif draft.patch_kind == "attribute":
            level = "verified"
            reasons.append("Previewed single-attribute patch on the document root.")

    if level is None and not reasons:
        return None

    guidance = None
    if suggested_review_before_apply:
        from app.repair.manual_review import build_manual_review_guidance

        guidance = build_manual_review_guidance(
            issue.rule_id,
            target=_snippet(issue)[:160],
            reason=review_reason or "The previewed patch needs manual review.",
            affected_elements=_selectors(issue),
        ).to_dict()

    return SandboxPreviewConfidence(
        level=level,
        reasons=reasons,
        suggested_review_before_apply=suggested_review_before_apply,
        review_reason=review_reason,
        manual_review_guidance=guidance,
    )


def _target_tag_from_request_like(issue: Issue) -> str:
    import re
    snippet = _snippet(issue)
    if snippet:
        match = re.search(r"<([a-zA-Z][a-zA-Z0-9]*)\b[^>]*>", snippet)
        if match:
            return match.group(1)
    return "unknown"


def _stored_draft(repair: Repair, issue: Issue) -> RepairDraft:
    """Re-validate a stored patch before the sandbox sees it. Defence in depth."""
    try:
        return validate_repair(
            {
                "code_before": repair.code_before or "",
                "code_after": repair.code_after,
                "language": repair.language,
                "rationale": repair.rationale or "Stored repair.",
                "caveats": _json_list(repair.caveats),
            },
            mode="minimal",
            # The stored original is what the patch was written against: the
            # captured root tag for a language patch, the node for markup.
            original_snippet=repair.code_before or _snippet(issue),
            selectors=_selectors(issue),
        )
    except AIInvalidOutputError as exc:
        raise AppError(
            ErrorCode.AI_INVALID_OUTPUT,
            "The stored patch failed safety validation and was not run.",
            status_code=422,
            details=exc.details,
        ) from exc


#: Attributes whose change can alter the rendered pixels. Anything else (``lang``,
#: ``aria-*``, ``id``, ``name``, ``data-*``) changes semantics or metadata only.
_VISUAL_ATTRS = frozenset(
    {
        "alt", "align", "checked", "class", "colspan", "dir", "disabled", "height",
        "hidden", "open", "placeholder", "poster", "rowspan", "selected", "size",
        "src", "srcset", "style", "type", "valign", "value", "width",
    }
)
#: Elements that exist in the DOM but paint nothing on their own.
_NON_RENDERED_TAGS = frozenset(
    {"base", "head", "link", "meta", "noscript", "script", "template", "title"}
)


def _visual_change_expected(patch_kind: str, comparison: dict) -> bool:
    """Whether this patch could plausibly alter the rendered pixels.

    A pure attribute patch (``lang``, ``aria-*``) is applied to the DOM only, so
    Before and After look identical by design. Saying so explicitly is the honest
    answer, not a defect to hide.
    """
    if patch_kind in {"css", "structure"}:
        return True
    for group in ("changed_nodes", "added_nodes", "removed_nodes"):
        for node in comparison.get(group, []):
            tag = str(node.get("tag") or "")
            if group in {"added_nodes", "removed_nodes"} and tag not in _NON_RENDERED_TAGS:
                return True
            for attribute in node.get("attributes", []):
                if str(attribute.get("name") or "").lower() in _VISUAL_ATTRS:
                    return True
            if node.get("text_before") != node.get("text_after"):
                return True
    return False


async def sandbox_preview(
    session: AsyncSession,
    settings: Settings,
    browser,  # type: ignore[no-untyped-def]
    repair_id: str,
) -> SandboxPreviewRead:
    """Apply one stored patch inside the isolated sandbox and return both pages.

    This is the Preview/Apply half of the Repair Studio: it shows the real patched
    document without running axe and without storing anything. Verification stays
    the only source of counts. The response also carries the ids, hashes, browser
    version and a DOM comparison so the preview can be independently checked.
    """
    repair = await repair_service_get(session, repair_id)
    issue = repair.issue
    scan, page = await _scan_and_page(session, issue)
    draft = _stored_draft(repair, issue)

    if not browser.is_running:
        raise AppError(
            ErrorCode.VERIFY_FAILED,
            "Chromium is not running, so the patch cannot be applied in the sandbox. "
            "Run `playwright install chromium` and restart the API.",
            status_code=503,
        )

    document = _load_document(settings, scan, page, issue)
    selector = (_selectors(issue) or (None,))[0] if draft.patch_kind == "markup" else None

    try:
        render = await asyncio.wait_for(
            render_patch_pair(
                browser,
                document=document,
                patch=SandboxPatch(
                    kind=draft.patch_kind,
                    code=draft.code_after,
                    selector=selector,
                ),
            ),
            timeout=settings.verify_timeout_s,
        )
    except (asyncio.TimeoutError, TimeoutError):
        raise AppError(
            ErrorCode.VERIFY_FAILED,
            f"The sandbox exceeded its {settings.verify_timeout_s} second budget, "
            "so the patch was not applied to the preview.",
            status_code=503,
        ) from None

    # Both sides come from the same Chromium pass, so the two hashes are directly
    # comparable and browser normalisation can never look like an authored change.
    before_html = render.before_html
    after_html = render.after_html
    before_bytes = len(before_html.encode("utf-8"))
    after_bytes = len(after_html.encode("utf-8"))
    for size in (before_bytes, after_bytes):
        if size > MAX_PREVIEW_BYTES:
            raise AppError(
                ErrorCode.VERIFY_FAILED,
                "The captured page is too large to send to the browser preview. "
                "Run verification instead, which returns screenshots.",
                status_code=422,
                details={"limit_bytes": MAX_PREVIEW_BYTES, "size": size},
            )

    # The diff compares the two documents the *same* sandbox render produced, so
    # browser normalisation can never masquerade as an authored change.
    comparison = dom_diff(render.before_html, render.after_html)
    patch_id = hashlib.sha256(
        f"{draft.patch_kind}:{selector or ''}:{draft.code_after}".encode("utf-8")
    ).hexdigest()[:16]

    logger.info(
        "sandbox_preview_built",
        extra={
            "event": "sandbox.preview_built",
            "repair_id": repair.id,
            "patch_kind": draft.patch_kind,
            "before_bytes": before_bytes,
            "after_bytes": after_bytes,
            "changes": comparison["total_changes"],
            "document_changed": render.before_html != render.after_html,
        },
    )
    preview_confidence = _preview_confidence(repair, draft, issue)

    return SandboxPreviewRead(
        repair_id=repair.id,
        issue_id=issue.id,
        rule_id=issue.rule_id,
        patch_id=patch_id,
        scan_id=scan.id,
        patch_kind=draft.patch_kind,
        language=draft.language,
        selector=selector,
        before_html=before_html,
        after_html=after_html,
        before_bytes=before_bytes,
        after_bytes=after_bytes,
        before_hash=hashlib.sha256(before_html.encode("utf-8")).hexdigest(),
        after_hash=hashlib.sha256(after_html.encode("utf-8")).hexdigest(),
        browser_version=browser.version,
        preview_at=datetime.now(timezone.utc).isoformat(),
        patch_applied=render.applied,
        document_changed=render.before_html != render.after_html,
        visual_change_expected=_visual_change_expected(draft.patch_kind, comparison),
        dom_comparison=comparison,
        notes=(
            "Rendered from the stored local copy of the captured page. The patch was "
            "applied inside Chromium with every non-data: request blocked, so the live "
            "website was not contacted. This preview is not a verification result."
        ),
        confidence=preview_confidence,
    )


async def verify(
    session: AsyncSession,
    settings: Settings,
    browser,  # type: ignore[no-untyped-def]
    repair_id: str,
) -> VerificationRead:
    repair = await repair_service_get(session, repair_id)
    issue = repair.issue
    scan, page = await _scan_and_page(session, issue)

    # Defence in depth: a stored patch is re-validated before anything runs, even
    # when Chromium is unavailable. An unsafe row must never reach the sandbox.
    draft = _stored_draft(repair, issue)

    if not browser.is_running:
        raise AppError(
            ErrorCode.VERIFY_FAILED,
            "Chromium is not running, so the patch cannot be verified. "
            "Run `playwright install chromium` and restart the API.",
            status_code=503,
        )

    document = _load_document(settings, scan, page, issue)
    started = time.perf_counter()

    try:
        before, after = await asyncio.wait_for(
            _run_trials(
                settings,
                browser,
                repair_id=repair.id,
                document=document,
                draft=draft,
                scan=scan,
                issue=issue,
            ),
            timeout=settings.verify_timeout_s,
        )
    except (asyncio.TimeoutError, TimeoutError):
        duration = int((time.perf_counter() - started) * 1000)
        return await _store_error(
            session,
            repair,
            message=(
                f"The sandbox exceeded its {settings.verify_timeout_s} second budget, "
                "so this patch was not verified."
            ),
            duration_ms=duration,
        )
    except AppError as exc:
        duration = int((time.perf_counter() - started) * 1000)
        return await _store_error(
            session,
            repair,
            message=f"The sandbox could not complete the trial: {exc.message}",
            duration_ms=duration,
        )
    except Exception:  # noqa: BLE001 - an unexpected failure is an error, never a pass
        duration = int((time.perf_counter() - started) * 1000)
        logger.exception(
            "verification_failed",
            extra={"event": "verification.failed", "repair_id": repair.id},
        )
        return await _store_error(
            session,
            repair,
            message=(
                "The sandbox hit an unexpected error, so this patch was not verified."
            ),
            duration_ms=duration,
        )

    duration = int((time.perf_counter() - started) * 1000)
    before_counts = _rule_counts(before.violations)
    after_counts = _rule_counts(after.violations)
    target = issue.rule_id
    before_nodes = int(before_counts.get(target, {}).get("nodes") or 0)
    after_nodes = int(after_counts.get(target, {}).get("nodes") or 0)
    regressions = _regressions(before_counts, after_counts, target)
    new_violations = sum(int(item["nodes"] or 0) for item in regressions)
    status = _status(before_nodes, after_nodes, new_violations)

    selector = (_selectors(issue) or (None,))[0]
    after_html = (
        draft.code_after
        if draft.patch_kind == "structure"
        else await apply_patch_to_document(
            browser,
            document=document,
            patch=SandboxPatch(
                kind=draft.patch_kind,
                code=draft.code_after,
                selector=selector,
            ),
        )
    )
    semantic = verify_semantic_repair(
        before_html=document,
        after_html=after_html,
        rule_id=target,
        target_selector=selector,
        patch_kind=draft.patch_kind,
        axe_before_nodes=before_nodes,
        axe_after_nodes=after_nodes,
        new_violations=new_violations,
    )
    if status == "pass" and semantic.outcome == "FAILED":
        status = "fail"
    elif status == "pass" and semantic.outcome in {"PARTIALLY_VERIFIED", "MANUAL_REVIEW"}:
        status = "partial"

    notes = _notes(status, target, before_nodes, after_nodes, regressions)
    if before_nodes == 0:
        notes = (
            "The original violation could not be reproduced in the sandbox "
            f"(the run found 0 {target} nodes), so this patch cannot be verified. "
            "The captured page may depend on styles loaded from the network."
        )
    elif semantic.reasons:
        notes = f"{notes} Semantic check ({semantic.outcome}): {' '.join(semantic.reasons)}".strip()

    evidence = {
        "before": before.screenshot,
        "after": after.screenshot,
        "regressions": regressions,
        "target_before": before_nodes,
        "target_after": after_nodes,
        "semantic_outcome": semantic.outcome,
        "semantic_checks": semantic.to_dict(),
    }
    row = await repair_repo.create_verification(
        session,
        repair_id=repair.id,
        status=status,
        rule_id=target,
        violations_before=1 if before_nodes else 0,
        violations_after=1 if after_nodes else 0,
        new_violations=new_violations,
        nodes_total=before_nodes,
        nodes_resolved=max(0, before_nodes - after_nodes),
        evidence=evidence,
        notes=notes,
        duration_ms=duration,
    )
    repair_status = (
        "verified"
        if status == "pass"
        else "partial"
        if status == "partial"
        else "failed"
    )
    await repair_repo.set_status(session, repair, repair_status)

    logger.info(
        "verification_stored",
        extra={
            "event": "verification.stored",
            "repair_id": repair.id,
            "status": status,
            "before": before_nodes,
            "after": after_nodes,
            "new_violations": new_violations,
            "duration_ms": duration,
        },
    )
    return repair_repo.to_verification_read(row)


async def repair_service_get(session: AsyncSession, repair_id: str) -> Repair:
    row = await repair_repo.get(session, repair_id)
    if row is None:
        raise AppError(
            ErrorCode.NOT_FOUND,
            "That repair does not exist.",
            status_code=404,
            details={"repair_id": repair_id},
        )
    return row


async def _scan_and_page(session: AsyncSession, issue: Issue) -> tuple[Scan, ScanPage]:
    from app.repositories import issues as issue_repo

    scan, page = await issue_repo.get_scan_and_page(session, issue)
    if scan is None or page is None:
        raise AppError(
            ErrorCode.INTERNAL,
            "The repair's issue is missing its scan or captured page.",
            status_code=500,
        )
    return scan, page


def _json_list(raw: str | None) -> list[str]:
    try:
        value = json.loads(raw or "[]")
    except ValueError:
        return []
    return [str(item) for item in value] if isinstance(value, list) else []


async def list_verifications(
    session: AsyncSession, repair_id: str
) -> list[VerificationRead]:
    await repair_service_get(session, repair_id)
    rows = await repair_repo.list_verifications(session, repair_id)
    return [repair_repo.to_verification_read(row) for row in rows]


__all__ = ["list_verifications", "sandbox_preview", "verify"]
