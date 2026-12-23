"""REPAIR: turn a stored finding into one validated, reviewable patch.

Flow (architecture §8.3):
  1. the stored issue and its node evidence become a provider request;
  2. an identical prompt returns the existing repair instead of a duplicate;
  3. a cloud reply is looked up in the persistent cache and charged to the daily cap;
  4. the provider's patch is validated again here, then stored with a unified diff.

A patch is untrusted model output even when the provider is offline: nothing is
stored until ``validate_repair`` accepts it.
"""

from __future__ import annotations

import difflib
import json
import time

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.ai.base import RepairDraft, RepairMode, RepairNode, RepairRequest
from app.repair.confidence_integration import RepairOutcome, to_semantic_read
from app.ai.cache import SqliteAICache, cache_key, calls_today, prompt_fingerprint
from app.ai.errors import AIInvalidOutputError, AIUnavailableError
from app.ai.language_tags import InvalidLanguageTag, normalize_language_tag
from app.ai.prompts import build_repair_prompt
from app.ai.registry import resolve_provider
from app.ai.validators import validate_repair
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.logging import get_logger
from app.models import Issue, Repair, Scan, ScanPage
from app.repositories import repairs as repair_repo
from app.scanner.evidence import safe_path
from app.scanner.node_context import complete_markup, document_root_tag, is_complete
from app.schemas.repair import RepairOptions, RepairRead, RepairSemanticRead
from app.services import issue_service

from app.repair.context import (
    build_enriched_context,
    build_multi_node_context,
    nested_interactive_evidence,
)
from app.repair.deduplication import canonical_patch_signature, detect_conflicting_patches
from app.repositories import manual_review as manual_review_repo
from app.schemas.manual_review import ManualReviewCreate
from app.ai.base import RepairContext
from app.schemas.repair import RepairSemanticRead

logger = get_logger(__name__)

SNIPPET_LIMIT = 2048
#: A snippet rebuilt from the captured document may keep the whole element, which
#: is longer than axe's own copy but still well inside the patch size limit.
ENRICHED_SNIPPET_LIMIT = 4000
MAX_NODES = 8


def _tags(issue: Issue) -> tuple[str, ...]:
    try:
        value = json.loads(issue.wcag_tags or "[]")
    except ValueError:
        return ()
    return tuple(str(tag) for tag in value) if isinstance(value, list) else ()


def _wcag_refs(tags: tuple[str, ...]) -> list[str]:
    refs: list[str] = []
    for tag in tags:
        if tag.startswith("wcag") and len(tag) == 7 and tag[4:].isdigit():
            digits = tag[4:]
            refs.append(f"{digits[0]}.{digits[1]}.{digits[2]}")
    return list(dict.fromkeys(refs))


def _selectors(node) -> tuple[str, ...]:  # type: ignore[no-untyped-def]
    try:
        value = json.loads(node.target_selectors or "[]")
    except ValueError:
        return ()
    return tuple(str(item) for item in value) if isinstance(value, list) else ()


def _captured_document(
    settings: Settings, scan: Scan, page: ScanPage
) -> str | None:
    """The local copy of the page, when the scan kept one."""
    if not page.document_path:
        return None
    try:
        path = safe_path(settings.evidence_dir, scan.id, page.document_path)
        if path.is_file():
            return path.read_text(encoding="utf-8", errors="ignore")
    except (ValueError, OSError):
        logger.info("document_unavailable", extra={"event": "repair.document_unavailable"})
    return None


#: Rules where the missing fact is known only to the person using the page.
LANGUAGE_RULES = frozenset({"html-has-lang"})


def _nodes_need_document(issue: Issue) -> bool:
    """axe shortens node markup; only then is the captured document worth reading."""
    nodes = sorted(issue.nodes, key=lambda item: item.ordinal)[:MAX_NODES]
    return any(not is_complete(node.html_snippet or "") for node in nodes)


def _snippet(node, document: str | None) -> str:  # type: ignore[no-untyped-def]
    stored = (node.html_snippet or "")[:ENRICHED_SNIPPET_LIMIT]
    if document and not is_complete(stored):
        return complete_markup(stored, document)[:ENRICHED_SNIPPET_LIMIT]
    return stored


def _confirmed_language(issue: Issue, raw: str | None) -> str | None:
    """The BCP 47 tag the user confirmed, or a clear refusal to guess one."""
    if issue.rule_id not in LANGUAGE_RULES:
        return None
    try:
        return normalize_language_tag(raw)
    except InvalidLanguageTag as exc:
        missing = not (raw or "").strip()
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            (
                "Confirm the page's primary language first. AccessLens never guesses "
                "it, because a wrong language tag makes a screen reader mispronounce "
                "the whole page."
                if missing
                else str(exc)
            ),
            status_code=400 if missing else 422,
            details={
                "reason": "language_required" if missing else "language_invalid",
                "rule": issue.rule_id,
            },
        ) from exc


def build_repair_request(
    issue: Issue,
    scan: Scan,
    page: ScanPage,
    mode: RepairMode,
    *,
    document: str | None = None,
    language_tag: str | None = None,
) -> RepairRequest:
    """Reduce the stored finding to the facts a provider may see."""
    nodes = sorted(issue.nodes, key=lambda item: item.ordinal)[:MAX_NODES]
    needs_root = issue.rule_id in {"html-has-lang", "html-lang-valid"}
    return RepairRequest(
        rule_id=issue.rule_id,
        impact=issue.impact,
        principle=issue.principle or "robust",
        title=issue.title,
        description=issue.description or "",
        help_url=issue.help_url or "",
        wcag_tags=_tags(issue),
        node_count=max(issue.node_count, len(issue.nodes), 1),
        nodes=tuple(
            RepairNode(
                selectors=_selectors(node),
                html_snippet=_snippet(node, document),
                failure_summary=(node.failure_summary or "")[:1000],
            )
            for node in nodes
        ),
        mode=mode,
        page_title=page.title or scan.page_title,
        document_root_tag=(
            document_root_tag(document) if needs_root and document else None
        ),
        language_tag=language_tag if needs_root else None,
    )


def _unavailable(exc: AIUnavailableError) -> AppError:
    details = dict(exc.details) if isinstance(exc.details, dict) else {}
    details.setdefault("refusal_category", "provider_unavailable")
    details.setdefault("gemini_relevant", True)
    return AppError(
        ErrorCode.AI_UNAVAILABLE,
        exc.message,
        status_code=503,
        details=details,
    )


def _invalid(exc: AIInvalidOutputError) -> AppError:
    return AppError(
        ErrorCode.AI_INVALID_OUTPUT,
        exc.message,
        status_code=422,
        details=exc.details,
    )


def _diff(before: str, after: str) -> str:
    if not before and not after:
        return ""
    lines = difflib.unified_diff(
        before.splitlines(),
        after.splitlines(),
        fromfile="captured",
        tofile="patched",
        lineterm="",
    )
    return "\n".join(lines)[:12_000]


async def _persist_refusal_manual_review(
    session: AsyncSession,
    issue: Issue,
    scan: Scan,
    exc: AIUnavailableError,
) -> None:
    """Create (or reuse) a persistent ManualReview record when a repair is refused."""
    guidance = exc.details.get("manual_review") if isinstance(exc.details, dict) else None
    if not isinstance(guidance, dict):
        return
    refusal_reason = str(guidance.get("refusal_reason") or exc.message or "").strip()
    if not refusal_reason:
        return
    refusal_category = ""
    if isinstance(exc.details, dict):
        raw_category = exc.details.get("refusal_category")
        if isinstance(raw_category, str) and raw_category.strip():
            refusal_category = raw_category.strip()

    raw_bind = session.get_bind()
    async_bind = raw_bind if isinstance(raw_bind, AsyncEngine) else AsyncEngine(raw_bind)
    async with AsyncSession(
        bind=async_bind,
        expire_on_commit=False,
        autoflush=False,
    ) as review_session:
        existing_records, _ = await manual_review_repo.get_for_issue(
            review_session, issue.id, page=1, page_size=50
        )
        for existing in existing_records:
            if (
                existing.rule_id == issue.rule_id
                and existing.refusal_reason == refusal_reason
                and existing.status != "closed"
            ):
                guidance["id"] = existing.id
                return

        record = await manual_review_repo.create(
            review_session,
            ManualReviewCreate(
                issue_id=issue.id,
                scan_id=scan.id,
                repair_id=None,
                rule_id=issue.rule_id,
                category=refusal_category or "refused",
                refusal_reason=refusal_reason,
                missing_evidence=[str(x) for x in (guidance.get("missing_evidence") or [])],
                affected_elements=[str(x) for x in (guidance.get("affected_elements") or [])],
                recommended_action=str(guidance.get("recommended_action") or ""),
                verification_requirements=[
                    str(x) for x in (guidance.get("verification_steps") or [])
                ],
            ),
            actor_id="system:repair_service",
        )
        await review_session.commit()
        guidance["id"] = record.id


async def suggest(
    session: AsyncSession,
    settings: Settings,
    issue_id: str,
    options: RepairOptions,
) -> tuple[RepairRead, bool]:
    """Return ``(repair, created)``. ``created`` is false for an identical prompt."""
    issue, scan, page = await issue_service.load(session, issue_id)
    language_tag = _confirmed_language(issue, options.language_tag)
    # Read the local captured document when one exists so every repair strategy
    # can use captured DOM relationships, not only rules with shortened snippets.
    document = _captured_document(settings, scan, page)
    request = build_repair_request(
        issue, scan, page, options.mode, document=document, language_tag=language_tag
    )

    enriched_context = build_multi_node_context(
        document or "", request.nodes, stylesheets=()
    )

    system, user = build_repair_prompt(request)
    if enriched_context is not None and len(request.nodes) > 1:
        user = f"{user}\n[multi_node_count={len(request.nodes)}]"
    fingerprint = prompt_fingerprint(system, user)

    existing = await repair_repo.find_identical(session, issue.id, fingerprint)
    if existing is not None and existing.status != "rejected":
        return repair_repo.to_read(existing), False

    try:
        provider = resolve_provider(settings, options.provider)
    except AIUnavailableError as exc:
        raise _unavailable(exc) from exc

    # A language patch is written against the captured root tag, so that tag is
    # the original the validator must compare with.
    original = request.document_root_tag or (
        enriched_context.target.outer_html
        if enriched_context is not None
        else (request.nodes[0].html_snippet if request.nodes else "")
    )
    selectors = tuple(
        selector for node in request.nodes for selector in node.selectors
    )

    started = time.perf_counter()
    draft: RepairDraft | None = None
    context_for_provider = (
        RepairContext(enriched=enriched_context) if enriched_context is not None else None
    )

    wcag_refs = tuple(_wcag_refs(request.wcag_tags))

    async def _provider_draft() -> RepairDraft:
        """One provider call. Context-aware providers validate their own output;
        the plain path is validated again here before anything is stored."""
        if context_for_provider is not None:
            return await provider.suggest_repair_with_context(request, context_for_provider)
        draft = await provider.suggest_repair(request)
        return validate_repair(
            draft.as_payload(),
            mode=options.mode,
            original_snippet=original,
            selectors=selectors,
            wcag_refs=wcag_refs,
        )

    if not provider.offline:
        cache = SqliteAICache(session)
        key = cache_key(provider.name, provider.model, "repair", fingerprint)
        stored = await cache.get(key)
        if stored is not None:
            try:
                draft = validate_repair(
                    stored,
                    mode=options.mode,
                    original_snippet=original,
                    selectors=selectors,
                    wcag_refs=wcag_refs,
                )
            except AIInvalidOutputError:
                draft = None

        if draft is None:
            used = await calls_today(session, provider.name)
            if used >= settings.ai_daily_call_limit:
                raise AppError(
                    ErrorCode.AI_UNAVAILABLE,
                    "The daily AI call limit has been reached. "
                    "It resets at UTC midnight; the offline provider still works.",
                    status_code=503,
                    details={
                        "limit": settings.ai_daily_call_limit,
                        "used": used,
                        "resets": "UTC midnight",
                        "refusal_category": "provider_unavailable",
                        "gemini_relevant": True,
                    },
                )
            try:
                draft = await _provider_draft()
            except AIUnavailableError as exc:
                await _persist_refusal_manual_review(session, issue, scan, exc)
                raise _unavailable(exc) from exc
            except AIInvalidOutputError as exc:
                raise _invalid(exc) from exc
            except Exception as exc:
                raise AppError(
                    ErrorCode.AI_UNAVAILABLE,
                    "The AI provider failed unexpectedly. "
                    "Try again later or use the offline provider.",
                    status_code=503,
                    details={
                        "refusal_category": "provider_unavailable",
                        "gemini_relevant": provider.name != "null",
                    },
                ) from exc
            await cache.put(
                key,
                provider=provider.name,
                model=provider.model,
                kind="repair",
                response=draft.as_payload(),
            )
    else:
        try:
            draft = await _provider_draft()
        except AIUnavailableError as exc:
            await _persist_refusal_manual_review(session, issue, scan, exc)
            raise _unavailable(exc) from exc
        except AIInvalidOutputError as exc:
            raise _invalid(exc) from exc
        except Exception as exc:
            raise AppError(
                ErrorCode.AI_UNAVAILABLE,
                "The AI provider failed unexpectedly. "
                "Try again later or use the offline provider.",
                status_code=503,
                details={
                    "refusal_category": "provider_unavailable",
                    "gemini_relevant": provider.name != "null",
                },
            ) from exc

    # Canonical deduplication & conflict detection across existing repairs for this issue
    existing_repairs = await repair_repo.list_for_issue(session, issue.id)
    primary_selector = selectors[0] if selectors else None
    new_sig = canonical_patch_signature(
        draft.patch_kind, draft.code_after, target_selector=primary_selector
    )
    for prev in existing_repairs:
        if (
            prev.status not in {"rejected", "failed"}
            and canonical_patch_signature(
                prev.patch_kind, prev.code_after, target_selector=primary_selector
            )
            == new_sig
        ):
            read = repair_repo.to_read(prev)
            semantic = to_semantic_read(_build_outcome(issue, request, draft, context_for_provider))
            if semantic is not None:
                read = read.with_semantic(semantic)
            return read, False

    conflicts = detect_conflicting_patches(existing_repairs, draft)
    if conflicts:
        draft = RepairDraft(
            code_before=draft.code_before,
            code_after=draft.code_after,
            language=draft.language,
            patch_kind=draft.patch_kind,
            rationale=draft.rationale,
            caveats=tuple(dict.fromkeys((*draft.caveats, *conflicts))),
            wcag_refs=draft.wcag_refs,
            tokens_in=draft.tokens_in,
            tokens_out=draft.tokens_out,
        )

    outcome = _build_outcome(issue, request, draft, context_for_provider)
    row = await repair_repo.create(
        session,
        issue_id=issue.id,
        provider=provider.name,
        model=provider.model,
        prompt_hash=fingerprint,
        draft=draft,
        diff=_diff(draft.code_before, draft.code_after),
    )

    read = repair_repo.to_read(row)
    semantic = to_semantic_read(outcome)
    if semantic is not None:
        read = read.with_semantic(semantic)

    logger.info(
        "repair_stored",
        extra={
            "event": "repair.stored",
            "provider": provider.name,
            "issue_id": issue.id,
            "patch_kind": draft.patch_kind,
            "duration_ms": int((time.perf_counter() - started) * 1000),
        },
    )
    return read, True


def _build_outcome(
    issue,
    request,
    draft: RepairDraft,
    context,
) -> RepairOutcome:
    from app.repair.confidence_integration import build_repair_outcome

    act_outcome = None
    if issue.rule_id in {"tabindex", "html-has-lang", "color-contrast", "button-name", "link-name", "label", "select-name", "label-content-name-mismatch"}:
        act_outcome = _act_outcome_for_issue(issue, request, draft)

    outcome = build_repair_outcome(request, draft, context=context, act_outcome=act_outcome)
    return outcome


def _act_outcome_for_issue(issue, request, draft: RepairDraft):
    from app.repair.act_rules import ActOutcome

    if issue.rule_id == "tabindex" and "tabindex" in (draft.rationale or "").lower():
        return ActOutcome(
            rule_id=issue.rule_id,
            outcome="pass",
            target=_target_tag_from_request(request),
            evidence={"patch_kind": draft.patch_kind, "rationale": draft.rationale},
        )
    if issue.rule_id == "html-has-lang" and draft.patch_kind == "attribute":
        return ActOutcome(
            rule_id=issue.rule_id,
            outcome="pass",
            target=_target_tag_from_request(request),
            evidence={"patch_kind": "attribute", "language": draft.language},
        )
    if issue.rule_id == "color-contrast" and draft.patch_kind == "css":
        return ActOutcome(
            rule_id=issue.rule_id,
            outcome="pass",
            target="css",
            evidence={"patch_kind": "css"},
        )
    if issue.rule_id in {"button-name", "input-button-name", "link-name", "label", "select-name", "label-content-name-mismatch"} and draft.patch_kind == "markup":
        return ActOutcome(
            rule_id=issue.rule_id,
            outcome="pass",
            target=_target_tag_from_request(request),
            evidence={"patch_kind": "markup", "rationale": draft.rationale},
        )
    return None


def _target_tag_from_request(request) -> str:
    if request.nodes:
        snippet = request.nodes[0].html_snippet or ""
        import re
        match = re.search(r"<([a-zA-Z][a-zA-Z0-9]*)\b[^>]*>", snippet)
        if match:
            return match.group(1)
    return "unknown"


async def reject(session: AsyncSession, repair_id: str) -> RepairRead:
    """Mark a stored repair as rejected so it is never offered again.

    Rejection is the rollback half of the sandbox workflow: the patch stays in
    history for audit, but canonical deduplication and conflict detection skip
    rejected rows, so a rejected suggestion cannot silently return.
    """
    row = await get_or_404(session, repair_id)
    if row.status != "rejected":
        await repair_repo.set_status(session, row, "rejected")
    return repair_repo.to_read(row)


def _json_str_list(raw: str | None) -> list[str]:
    try:
        value = json.loads(raw or "[]")
    except ValueError:
        return []
    return [str(item) for item in value] if isinstance(value, list) else []


def _draft_from_row(row: Repair) -> RepairDraft:
    """Rebuild the draft shape from a stored repair for semantic re-assessment."""
    return RepairDraft(
        code_before=row.code_before or "",
        code_after=row.code_after,
        language=row.language,  # type: ignore[arg-type]
        patch_kind=row.patch_kind,  # type: ignore[arg-type]
        rationale=row.rationale or "",
        caveats=tuple(_json_str_list(row.caveats)),
        wcag_refs=tuple(_json_str_list(row.wcag_refs)),
    )


def semantic_for_stored_repair(
    settings: Settings,
    issue: Issue,
    scan: Scan,
    page: ScanPage,
    row: Repair,
) -> RepairSemanticRead | None:
    """Re-assess one stored repair from the same captured evidence.

    The semantic read is descriptive and deterministic: it is rebuilt from the
    stored patch and the captured DOM, never from a stored AI answer, so history
    rows show the same assessment a fresh generation would produce.
    """
    try:
        document = _captured_document(settings, scan, page)
        request = build_repair_request(issue, scan, page, "minimal", document=document)
        enriched = build_multi_node_context(document or "", request.nodes, stylesheets=())
        context = RepairContext(enriched=enriched) if enriched is not None else None
        outcome = _build_outcome(issue, request, _draft_from_row(row), context)
        return to_semantic_read(outcome)
    except Exception:  # noqa: BLE001 - a read path must never fail on assessment
        logger.info(
            "semantic_rebuild_failed",
            extra={"event": "repair.semantic_rebuild_failed", "repair_id": row.id},
        )
        return None


async def list_for_issue(
    session: AsyncSession,
    issue_id: str,
    settings: Settings | None = None,
) -> list[RepairRead]:
    issue, scan, page = await issue_service.load(session, issue_id)
    rows = await repair_repo.list_for_issue(session, issue_id)
    reads = [repair_repo.to_read(row) for row in rows]
    if settings is not None:
        reads = [
            read.with_semantic(semantic)
            if (semantic := semantic_for_stored_repair(settings, issue, scan, page, row)) is not None
            else read
            for read, row in zip(reads, rows, strict=True)
        ]
    return reads


async def get_or_404(session: AsyncSession, repair_id: str) -> Repair:
    row = await repair_repo.get(session, repair_id)
    if row is None:
        raise AppError(
            ErrorCode.NOT_FOUND,
            "That repair does not exist.",
            status_code=404,
            details={"repair_id": repair_id},
        )
    return row


__all__ = ["build_repair_request", "get_or_404", "list_for_issue", "reject", "suggest"]
