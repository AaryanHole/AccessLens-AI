"""UNDERSTAND: cache-aware explanation with an explicit offline fallback.

Flow (architecture §8.2):
  1. an existing explanation is returned without a provider call;
  2. a cloud reply is looked up in the persistent cache by prompt hash;
  3. otherwise the provider is called, validated, cached and stored;
  4. provider failure is a 503 and invalid output is a 422 — nothing is stored.
"""

from __future__ import annotations

import json
import time

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.base import AIProvider, ExplainRequest, ExplanationDraft
from app.ai.cache import SqliteAICache, cache_key, calls_today, prompt_fingerprint
from app.ai.errors import AIInvalidOutputError, AIUnavailableError
from app.ai.prompts import build_explain_prompt
from app.ai.registry import resolve_provider
from app.ai.validators import validate_explanation
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.logging import get_logger
from app.models import Issue, Scan, ScanPage
from app.repositories import knowledge as knowledge_repo
from app.schemas.knowledge import ExplainOptions, ExplanationRead
from app.services import issue_service

logger = get_logger(__name__)

SNIPPET_LIMIT = 1500
SELECTOR_LIMIT = 10


def _tags(issue: Issue) -> tuple[str, ...]:
    try:
        value = json.loads(issue.wcag_tags or "[]")
    except ValueError:
        return ()
    return tuple(str(tag) for tag in value) if isinstance(value, list) else ()


def _selectors(nodes: list) -> tuple[str, ...]:  # type: ignore[type-arg]
    seen: list[str] = []
    for node in nodes:
        try:
            targets = json.loads(node.target_selectors or "[]")
        except ValueError:
            continue
        if not isinstance(targets, list):
            continue
        for target in targets:
            text = str(target)
            if text and text not in seen:
                seen.append(text)
    return tuple(seen[:SELECTOR_LIMIT])


def build_explain_request(
    issue: Issue, scan: Scan, page: ScanPage
) -> ExplainRequest:
    """Reduce the stored finding to the facts a provider may see."""
    nodes = sorted(issue.nodes, key=lambda item: item.ordinal)
    first = nodes[0] if nodes else None
    return ExplainRequest(
        rule_id=issue.rule_id,
        impact=issue.impact,
        principle=issue.principle or "robust",
        title=issue.title,
        description=issue.description or "",
        help_url=issue.help_url or "",
        wcag_tags=_tags(issue),
        node_count=max(issue.node_count, len(nodes), 1),
        selectors=_selectors(nodes),
        html_snippet=(first.html_snippet or "")[:SNIPPET_LIMIT] if first else "",
        failure_summary=(first.failure_summary or "") if first else "",
        page_title=page.title or scan.page_title,
    )


def _unavailable(exc: AIUnavailableError) -> AppError:
    return AppError(
        ErrorCode.AI_UNAVAILABLE,
        exc.message,
        status_code=503,
        details=exc.details,
    )


def _invalid(exc: AIInvalidOutputError) -> AppError:
    return AppError(
        ErrorCode.AI_INVALID_OUTPUT,
        exc.message,
        status_code=422,
        details=exc.details,
    )


async def _generate(provider: AIProvider, request: ExplainRequest) -> ExplanationDraft:
    try:
        draft = await provider.explain(request)
    except AIUnavailableError as exc:
        raise _unavailable(exc) from exc
    except AIInvalidOutputError as exc:
        raise _invalid(exc) from exc

    # Trust boundary: the service validates whatever a provider returned, even a
    # provider that claims it already did.
    try:
        return validate_explanation(draft.as_payload())
    except AIInvalidOutputError as exc:
        raise _invalid(exc) from exc


async def explain(
    session: AsyncSession,
    settings: Settings,
    issue_id: str,
    options: ExplainOptions,
) -> ExplanationRead:
    issue, scan, page = await issue_service.load(session, issue_id)

    if issue.explanation is not None and not options.force:
        return issue_service.to_explanation_read(issue.explanation, cached=True)

    try:
        provider = resolve_provider(settings, options.provider)
    except AIUnavailableError as exc:
        raise _unavailable(exc) from exc

    request = build_explain_request(issue, scan, page)
    system, user = build_explain_prompt(request)
    fingerprint = prompt_fingerprint(system, user)

    started = time.perf_counter()
    cached = False
    draft: ExplanationDraft | None = None

    if not provider.offline:
        cache = SqliteAICache(session)
        key = cache_key(provider.name, provider.model, "explain", fingerprint)
        stored = await cache.get(key)
        if stored is not None:
            try:
                draft = validate_explanation(stored)
                cached = True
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
                    },
                )
            draft = await _generate(provider, request)
            await cache.put(
                key,
                provider=provider.name,
                model=provider.model,
                kind="explain",
                response=draft.as_payload(),
            )
    else:
        draft = await _generate(provider, request)

    latency_ms = int((time.perf_counter() - started) * 1000)
    row = await knowledge_repo.upsert(
        session,
        issue.id,
        provider=provider.name,
        model=provider.model,
        prompt_hash=fingerprint,
        draft=draft,
        latency_ms=latency_ms,
    )

    logger.info(
        "explanation_stored",
        extra={
            "event": "explanation.stored",
            "provider": provider.name,
            "issue_id": issue.id,
            "cached": cached,
            "latency_ms": latency_ms,
        },
    )
    return issue_service.to_explanation_read(row, cached=cached)


__all__ = ["build_explain_request", "explain"]
