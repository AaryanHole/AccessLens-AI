"""Manual review service: creates and manages persistent review records.

This service bridges the strategy engine's refusals and the AI Repair Studio's
manual review UI. It does not generate patches and does not automatically apply
human recommendations.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.manual_review import STATUS_PENDING, STATUS_CLOSED
from app.repositories.manual_review import (
    create,
    get_by_id,
    get_for_issue,
    get_for_scan,
    get_pending_count,
    list_all,
    update,
    update_status,
    get_by_repair_id,
)
from app.schemas.manual_review import (
    ManualReviewCreate,
    ManualReviewHistoryEntry,
    ManualReviewRead,
    ManualReviewUpdate,
    ManualReviewListRead,
)


import json


async def create_from_refusal(
    session: AsyncSession,
    issue_id: str,
    scan_id: str,
    repair_id: str | None,
    rule_id: str,
    *,
    category: str = "refused",
    refusal_reason: str = "",
    missing_evidence: list[str] | None = None,
    affected_elements: list[str] | None = None,
    recommended_action: str = "",
    verification_requirements: list[str] | None = None,
    actor_id: str | None = None,
) -> ManualReviewRead:
    """Create a manual review record from a repair refusal."""
    create_data = ManualReviewCreate(
        issue_id=issue_id,
        scan_id=scan_id,
        repair_id=repair_id,
        rule_id=rule_id,
        category=category,
        refusal_reason=refusal_reason,
        missing_evidence=missing_evidence or [],
        affected_elements=affected_elements or [],
        recommended_action=recommended_action,
        verification_requirements=verification_requirements or [],
    )
    record = await create(session, create_data, actor_id=actor_id, load_history=True)
    # Re-fetch with history to ensure the response includes all entries.
    return await get_review(session, record.id, load_history=True)


async def get_review(
    session: AsyncSession, review_id: str, *, load_history: bool = True
) -> ManualReviewRead | None:
    """Get a manual review record by ID with its audit history.

    History is loaded explicitly via selectinload so the common read path always
    returns the persisted history without relying on lazy loading or greenlets.
    """
    record = await get_by_id(session, review_id, load_history=load_history)
    if record is None:
        return None
    if load_history:
        return _read_from_model(record)
    return ManualReviewRead.from_model(record)


async def list_for_issue(
    session: AsyncSession,
    issue_id: str,
    *,
    page: int = 1,
    page_size: int = 20,
) -> ManualReviewListRead:
    """List manual review records for an issue."""
    records, total = await get_for_issue(session, issue_id, page=page, page_size=page_size)
    items = [ManualReviewRead.from_model(r) for r in records]
    has_more = page * page_size < total
    return ManualReviewListRead(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        has_more=has_more,
    )


async def list_for_scan(
    session: AsyncSession,
    scan_id: str,
    *,
    page: int = 1,
    page_size: int = 20,
) -> ManualReviewListRead:
    """List manual review records for a scan."""
    records, total = await get_for_scan(session, scan_id, page=page, page_size=page_size)
    items = [ManualReviewRead.from_model(r) for r in records]
    has_more = page * page_size < total
    return ManualReviewListRead(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        has_more=has_more,
    )


async def transition_review(
    session: AsyncSession,
    review_id: str,
    new_status: str,
    *,
    actor_id: str | None = None,
    note: str | None = None,
    details: dict[str, Any] | None = None,
) -> ManualReviewRead | None:
    """Transition a manual review to a new status.

    The returned read model includes the full audit history so API responses
    always reflect the persisted transition trail.
    """
    record = await update_status(
        session,
        review_id,
        new_status,
        actor_id=actor_id,
        note=note,
        details=details,
        load_history=True,
    )
    if record is None:
        return None
    # Re-fetch with history to ensure the response includes all entries.
    return await get_review(session, review_id, load_history=True)


async def update_review(
    session: AsyncSession,
    review_id: str,
    update_data: ManualReviewUpdate,
    *,
    actor_id: str | None = None,
) -> ManualReviewRead | None:
    """Update a manual review record's mutable fields.

    The returned read model includes the full audit history.
    """
    record = await update(session, review_id, update_data, actor_id=actor_id)
    if record is None:
        return None
    # Re-fetch with history to ensure the response includes all entries.
    return await get_review(session, review_id, load_history=True)


async def list_all_reviews(
    session: AsyncSession,
    *,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> ManualReviewListRead:
    """List manual review records across all scans with optional status filter."""
    records, total = await list_all(session, status=status, page=page, page_size=page_size)
    items = [ManualReviewRead.from_model(r) for r in records]
    has_more = page * page_size < total
    return ManualReviewListRead(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        has_more=has_more,
    )


async def get_pending_count_service(session: AsyncSession) -> int:
    """Get the count of pending manual reviews."""
    return await get_pending_count(session)


def _now_str() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def _read_from_model(record: "ManualReview") -> ManualReviewRead:
    """Build a ManualReviewRead from a model whose history is already loaded.

    Uses the history entries that were loaded via selectinload so the response
    includes the full audit trail without triggering async lazy loading in a
    synchronous context.
    """
    from app.schemas.manual_review import (
        ManualReviewHistoryEntry,
        ManualReviewRead,
        _json_dict,
        _json_list,
    )

    history = [
        ManualReviewHistoryEntry(
            id=h.id,
            from_status=h.from_status,
            to_status=h.to_status,
            action=h.action,
            actor_id=h.actor_id,
            note=h.note,
            details=_json_dict(h.details_json),
            created_at=h.created_at,
        )
        for h in (record.history or [])
    ]
    return ManualReviewRead(
        id=record.id,
        issue_id=record.issue_id,
        scan_id=record.scan_id,
        repair_id=record.repair_id,
        rule_id=record.rule_id,
        status=record.status,
        category=record.category,
        refusal_reason=record.refusal_reason,
        missing_evidence=_json_list(record.missing_evidence_json),
        affected_elements=_json_list(record.affected_elements_json),
        recommended_action=record.recommended_action,
        verification_requirements=_json_list(record.verification_requirements_json),
        review_notes=record.review_notes,
        reviewer_id=record.reviewer_id,
        resolution=record.resolution,
        resolved_at=record.resolved_at,
        closed_reason=record.closed_reason,
        created_at=record.created_at,
        updated_at=record.updated_at,
        history=history,
    )


async def close_review(
    session: AsyncSession,
    review_id: str,
    *,
    actor_id: str | None = None,
    closed_reason: str | None = None,
    note: str | None = None,
) -> ManualReviewRead | None:
    """Close a manual review record through the validated transition path.

    Closing is a terminal status transition. It always goes through
    ``update_status`` so one validated transition mechanism is used for every
    lifecycle change, history is appended consistently, and failed transitions
    roll back cleanly.
    """
    result = await update_status(
        session,
        review_id,
        STATUS_CLOSED,
        actor_id=actor_id,
        note=note,
        details={"closed_reason": closed_reason} if closed_reason else {},
        load_history=True,
    )
    if result is None:
        return None
    # Re-fetch with history to ensure the response includes all entries.
    return await get_review(session, review_id, load_history=True)


