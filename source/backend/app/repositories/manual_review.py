"""Repository for manual review records."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.manual_review import (
    ManualReview,
    ManualReviewHistory,
    STATUS_PENDING,
    STATUS_IN_PROGRESS,
    STATUS_AWAITING_EVIDENCE,
    STATUS_RESOLVED,
    STATUS_CLOSED,
    VALID_TRANSITIONS,
)
from app.schemas.manual_review import ManualReviewCreate, ManualReviewUpdate

#: Allowed status values (re-exported for convenience)
STATUS_PENDING = "pending"
STATUS_IN_PROGRESS = "in_progress"
STATUS_AWAITING_EVIDENCE = "awaiting_evidence"
STATUS_RESOLVED = "resolved"
STATUS_CLOSED = "closed"

VALID_TRANSITIONS: dict[str, set[str]] = {
    STATUS_PENDING: {STATUS_IN_PROGRESS, STATUS_CLOSED},
    STATUS_IN_PROGRESS: {
        STATUS_PENDING,
        STATUS_AWAITING_EVIDENCE,
        STATUS_RESOLVED,
        STATUS_CLOSED,
    },
    STATUS_AWAITING_EVIDENCE: {STATUS_IN_PROGRESS, STATUS_CLOSED},
    STATUS_RESOLVED: {STATUS_CLOSED},
    STATUS_CLOSED: set(),  # Terminal state
}


def _now_str() -> str:
    """Return current UTC timestamp as ISO string."""
    return datetime.now(timezone.utc).isoformat()


async def create(
    session: AsyncSession,
    create: ManualReviewCreate,
    *,
    actor_id: str | None = None,
    load_history: bool = False,
) -> ManualReview:
    """Create a new manual review record."""
    record = ManualReview(
        issue_id=create.issue_id,
        scan_id=create.scan_id,
        repair_id=create.repair_id,
        rule_id=create.rule_id,
        status=STATUS_PENDING,
        category=create.category,
        refusal_reason=create.refusal_reason,
        missing_evidence_json=json.dumps(create.missing_evidence or []),
        affected_elements_json=json.dumps(create.affected_elements or []),
        recommended_action=create.recommended_action,
        verification_requirements_json=json.dumps(
            create.verification_requirements or []
        ),
        created_at=_now_str(),
        updated_at=_now_str(),
    )
    session.add(record)
    await session.flush()

    # Add initial history entry
    history = ManualReviewHistory(
        manual_review_id=record.id,
        from_status=None,
        to_status=STATUS_PENDING,
        action="created",
        actor_id=actor_id,
        note="Manual review record created.",
        details_json=json.dumps(
            {
                "rule_id": create.rule_id,
                "category": create.category,
                "refusal_reason": create.refusal_reason,
            }
        ),
        created_at=_now_str(),
    )
    session.add(history)
    await session.commit()

    if load_history:
        from sqlalchemy.orm import selectinload
        stmt = select(ManualReview).options(selectinload(ManualReview.history)).where(ManualReview.id == record.id)
        result = await session.execute(stmt)
        return result.scalar_one()

    return record


async def get_by_id(
    session: AsyncSession, review_id: str, *, load_history: bool = False
) -> ManualReview | None:
    """Get a manual review record by ID."""
    stmt = select(ManualReview).where(ManualReview.id == review_id)
    if load_history:
        from sqlalchemy.orm import selectinload

        stmt = stmt.options(selectinload(ManualReview.history)).execution_options(
            populate_existing=True
        )
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def get_for_issue(
    session: AsyncSession, issue_id: str, *, page: int = 1, page_size: int = 20
) -> tuple[list[ManualReview], int]:
    """Get manual review records for an issue, with pagination."""
    count_stmt = select(ManualReview).where(ManualReview.issue_id == issue_id)
    count_result = await session.execute(count_stmt)
    total = len(count_result.scalars().all())

    offset = (page - 1) * page_size
    stmt = (
        select(ManualReview)
        .where(ManualReview.issue_id == issue_id)
        .order_by(ManualReview.created_at.desc())
        .offset(offset)
        .limit(page_size)
    )
    result = await session.execute(stmt)
    records = list(result.scalars().all())

    return records, total


async def get_for_scan(
    session: AsyncSession, scan_id: str, *, page: int = 1, page_size: int = 20
) -> tuple[list[ManualReview], int]:
    """Get manual review records for a scan, with pagination."""
    count_stmt = select(ManualReview).where(ManualReview.scan_id == scan_id)
    count_result = await session.execute(count_stmt)
    total = len(count_result.scalars().all())

    offset = (page - 1) * page_size
    stmt = (
        select(ManualReview)
        .where(ManualReview.scan_id == scan_id)
        .order_by(ManualReview.created_at.desc())
        .offset(offset)
        .limit(page_size)
    )
    result = await session.execute(stmt)
    records = list(result.scalars().all())

    return records, total


async def list_all(
    session: AsyncSession,
    *,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[ManualReview], int]:
    """List manual review records across all scans with optional status filter."""
    from sqlalchemy import func

    filters = []
    if status == "open":
        filters.append(ManualReview.status.in_((STATUS_PENDING, STATUS_IN_PROGRESS, STATUS_AWAITING_EVIDENCE)))
    elif status:
        filters.append(ManualReview.status == status)

    total = int(
        await session.scalar(
            select(func.count()).select_from(ManualReview).where(*filters)
        )
        or 0
    )
    offset = (page - 1) * page_size
    stmt = (
        select(ManualReview)
        .where(*filters)
        .order_by(ManualReview.created_at.desc())
        .offset(offset)
        .limit(page_size)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all()), total


async def update_status(
    session: AsyncSession,
    review_id: str,
    new_status: str,
    *,
    actor_id: str | None = None,
    note: str | None = None,
    details: dict[str, Any] | None = None,
    load_history: bool = False,
) -> ManualReview | None:
    """Transition a manual review to a new status, with validation and an appended history entry.

    This is the single validated status-change path. Setting STATUS_CLOSED carries
    ``details["closed_reason"]`` onto the record so documenting a close reason
    and recording the transition are one atomic operation.
    """
    record = await get_by_id(session, review_id, load_history=False)
    if record is None:
        return None

    if record.status not in VALID_TRANSITIONS:
        raise ValueError(f"Unknown current status: {record.status}")

    if new_status not in VALID_TRANSITIONS.get(record.status, set()):
        raise ValueError(
            f"Invalid transition from {record.status} to {new_status}. "
            f"Allowed: {VALID_TRANSITIONS.get(record.status, set())}"
        )

    old_status = record.status
    record.status = new_status
    record.updated_at = _now_str()

    # Add history entry
    history = ManualReviewHistory(
        manual_review_id=record.id,
        from_status=old_status,
        to_status=new_status,
        action=f"status_change:{new_status}",
        actor_id=actor_id,
        note=note,
        details_json=json.dumps(details or {}),
        created_at=_now_str(),
    )
    session.add(history)

    # Handle terminal state timestamps
    if new_status == STATUS_RESOLVED or new_status == STATUS_CLOSED:
        record.resolved_at = _now_str()

    if new_status == STATUS_CLOSED and details and "closed_reason" in details:
        record.closed_reason = details["closed_reason"]

    try:
        await session.commit()
    except Exception:
        await session.rollback()
        raise

    if load_history:
        loaded = await get_by_id(session, review_id, load_history=True)
        assert loaded is not None
        return loaded

    return record


async def update(
    session: AsyncSession,
    review_id: str,
    update: ManualReviewUpdate,
    *,
    actor_id: str | None = None,
) -> ManualReview | None:
    """Update a manual review record's mutable fields.

    Status changes are not allowed through this path. Any status, including
    terminal ``closed`` via ``closed_reason``, must go through
    ``update_status`` so both record changes and history are validated and
    rolled back together.
    """
    record = await get_by_id(session, review_id, load_history=False)
    if record is None:
        return None

    if update.status is not None:
        raise ValueError(
            "Status changes must use the /status transition endpoint. "
            "PATCH is for notes, reviewer, resolution and close reason only."
        )

    if update.review_notes is not None:
        record.review_notes = update.review_notes

    if update.reviewer_id is not None:
        record.reviewer_id = update.reviewer_id

    if update.resolution is not None:
        record.resolution = update.resolution

    if update.closed_reason is not None:
        # Setting closed_reason alone does not transition the status. The record
        # keeps its current status; the close_reason is stored for documentation.
        # A terminal close transition must go through the /status endpoint.
        record.closed_reason = update.closed_reason
        record.updated_at = _now_str()
        await session.commit()
        return await get_by_id(session, review_id, load_history=True)

    record.updated_at = _now_str()
    await session.commit()

    return await get_by_id(session, review_id, load_history=True)


async def get_pending_count(session: AsyncSession) -> int:
    """Get the count of pending manual reviews."""
    stmt = select(ManualReview).where(ManualReview.status == STATUS_PENDING)
    result = await session.execute(stmt)
    return len(result.scalars().all())


async def get_by_repair_id(
    session: AsyncSession, repair_id: str
) -> ManualReview | None:
    """Get a manual review record by repair ID."""
    stmt = select(ManualReview).where(ManualReview.repair_id == repair_id)
    result = await session.execute(stmt)
    return result.scalar_one_or_none()
