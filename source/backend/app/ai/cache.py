"""Persistent AI cache keyed by provider, model, kind and prompt hash.

The cache is injected into the provider layer as a small protocol, never imported
by it: ``ai/providers`` only ever sees ``get``/``put``. Repeat demos cost nothing,
and an identical issue in another scan is served without a network call.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.models import AICache

logger = get_logger(__name__)


def prompt_fingerprint(system: str, user: str) -> str:
    """Stable hash of the exact prompt text a provider would receive."""
    return hashlib.sha256(f"{system}\x1f{user}".encode()).hexdigest()


def cache_key(provider: str, model: str | None, kind: str, fingerprint: str) -> str:
    """Stable key: changing provider, model or kind must miss the old entry."""
    raw = f"{provider}|{model or ''}|{kind}|{fingerprint}"
    return hashlib.sha256(raw.encode()).hexdigest()


def _today_start() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT00:00:00Z")


class SqliteAICache:
    """Two-method cache over the ``ai_cache`` table."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, key: str) -> dict[str, Any] | None:
        row = await self.session.get(AICache, key)
        if row is None:
            return None
        try:
            payload = json.loads(row.response_json)
        except json.JSONDecodeError:
            logger.warning("ai_cache_corrupt", extra={"event": "ai.cache.corrupt"})
            return None
        if not isinstance(payload, dict):
            return None
        row.hits += 1
        await self.session.commit()
        return payload

    async def put(
        self,
        key: str,
        *,
        provider: str,
        model: str | None,
        kind: str,
        response: dict[str, Any],
    ) -> None:
        existing = await self.session.get(AICache, key)
        if existing is not None:
            return
        self.session.add(
            AICache(
                key=key,
                provider=provider,
                model=model,
                kind=kind,
                response_json=json.dumps(response, ensure_ascii=False),
            )
        )
        await self.session.commit()


async def calls_today(
    session: AsyncSession, provider: str, kind: str | None = None
) -> int:
    """Count stored replies generated since UTC midnight.

    This is the persisted spend guard: cache hits are free and are not counted,
    and one stored reply corresponds to one successful paid call. By default both
    explanations and repairs count against the same daily budget; ``kind`` narrows
    the count for diagnostics only.
    """
    if provider == "null":
        return 0
    filters = [
        AICache.provider == provider,
        AICache.created_at >= _today_start(),
    ]
    if kind is not None:
        filters.append(AICache.kind == kind)
    total = await session.scalar(
        select(func.count()).select_from(AICache).where(*filters)
    )
    return int(total or 0)


__all__ = ["SqliteAICache", "cache_key", "calls_today", "prompt_fingerprint"]
