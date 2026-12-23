"""Explanation persistence: one row per issue, replaced on regeneration."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.base import ExplanationDraft
from app.models import Explanation
from app.models.base import new_id


async def get_for_issue(session: AsyncSession, issue_id: str) -> Explanation | None:
    return await session.scalar(
        select(Explanation).where(Explanation.issue_id == issue_id)
    )


async def upsert(
    session: AsyncSession,
    issue_id: str,
    *,
    provider: str,
    model: str | None,
    prompt_hash: str,
    draft: ExplanationDraft,
    latency_ms: int | None,
) -> Explanation:
    """Store the explanation, replacing an earlier one for the same issue.

    The schema is 1:1 (``issue_id`` is unique), so regenerating must not insert a
    second row: the UI would otherwise show two explanations for one issue.
    """
    row = await get_for_issue(session, issue_id)
    if row is None:
        row = Explanation(id=new_id(), issue_id=issue_id, provider=provider, prompt_hash=prompt_hash)
        session.add(row)

    row.provider = provider
    row.model = model
    row.prompt_hash = prompt_hash
    row.summary = draft.summary
    row.who_affected = draft.who_affected
    row.what_happens = draft.what_happens
    row.why_matters = draft.why_matters
    row.manual_test = draft.manual_test
    row.latency_ms = latency_ms
    row.tokens_in = draft.tokens_in
    row.tokens_out = draft.tokens_out

    await session.commit()
    return row


__all__ = ["get_for_issue", "upsert"]
