"""Manual Review API routes.

Provides CRUD endpoints for manual review records, integrated into the existing
AI Repair Studio without creating a second repair interface.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_app_settings, get_session
from app.core.config import Settings
from app.schemas.manual_review import (
    ManualReviewCreate,
    ManualReviewHistoryEntry,
    ManualReviewRead,
    ManualReviewUpdate,
    ManualReviewListRead,
)
from app.services import manual_review_service

router = APIRouter(tags=["Manual Reviews"])


@router.post(
    "/issues/{issue_id}/manual-reviews",
    response_model=ManualReviewRead,
    status_code=201,
    summary="Create a manual review record for a refused or ambiguous repair",
)
async def create_manual_review(
    issue_id: str,
    payload: ManualReviewCreate,
    session: AsyncSession = Depends(get_session),
) -> ManualReviewRead:
    """Create a new manual review record for a refused or ambiguous repair.

    This is called when the strategy engine refuses a repair or when confidence
    is lowered to manual review. The record captures:
    - Why automatic repair was refused
    - What evidence is missing
    - What elements are affected
    - Recommended remediation steps
    - Verification requirements
    """
    if payload.issue_id != issue_id:
        raise HTTPException(
            status_code=400,
            detail="issue_id in path must match issue_id in payload",
        )
    return await manual_review_service.create_from_refusal(
        session,
        issue_id=payload.issue_id,
        scan_id=payload.scan_id,
        repair_id=payload.repair_id,
        rule_id=payload.rule_id,
        category=payload.category,
        refusal_reason=payload.refusal_reason,
        missing_evidence=payload.missing_evidence,
        affected_elements=payload.affected_elements,
        recommended_action=payload.recommended_action,
        verification_requirements=payload.verification_requirements,
    )


@router.get(
    "/issues/{issue_id}/manual-reviews",
    response_model=ManualReviewListRead,
    summary="List manual review records for an issue",
)
async def list_manual_reviews(
    issue_id: str,
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Items per page"),
    session: AsyncSession = Depends(get_session),
) -> ManualReviewListRead:
    """List manual review records for an issue, newest first."""
    return await manual_review_service.list_for_issue(
        session, issue_id, page=page, page_size=page_size
    )


@router.get(
    "/scans/{scan_id}/manual-reviews",
    response_model=ManualReviewListRead,
    summary="List manual review records for a scan",
)
async def list_manual_reviews_for_scan(
    scan_id: str,
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Items per page"),
    session: AsyncSession = Depends(get_session),
) -> ManualReviewListRead:
    """List manual review records for a scan, newest first."""
    return await manual_review_service.list_for_scan(
        session, scan_id, page=page, page_size=page_size
    )


@router.get(
    "/manual-reviews",
    response_model=ManualReviewListRead,
    summary="List manual review records across all scans",
)
async def list_all_manual_reviews(
    status: str | None = Query(
        default=None,
        description="Optional status filter (open, pending, in_progress, awaiting_evidence, resolved, closed)",
    ),
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Items per page"),
    session: AsyncSession = Depends(get_session),
) -> ManualReviewListRead:
    valid = {"open", "pending", "in_progress", "awaiting_evidence", "resolved", "closed"}
    if status is not None and status not in valid:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid status filter: {status}. Valid: {sorted(valid)}",
        )
    return await manual_review_service.list_all_reviews(
        session, status=status, page=page, page_size=page_size
    )


@router.get(
    "/manual-reviews/pending-count",
    response_model=int,
    summary="Get the count of pending manual reviews",
)
async def get_pending_manual_reviews_count(
    session: AsyncSession = Depends(get_session),
) -> int:
    """Get the count of manual reviews waiting for attention."""
    return await manual_review_service.get_pending_count_service(session)


@router.get(
    "/manual-reviews/{review_id}",
    response_model=ManualReviewRead,
    summary="Get a manual review record by ID",
)
async def get_manual_review(
    review_id: str,
    session: AsyncSession = Depends(get_session),
) -> ManualReviewRead:
    """Get a single manual review record with its full history."""
    review = await manual_review_service.get_review(session, review_id)
    if review is None:
        raise HTTPException(status_code=404, detail="Manual review record not found")
    return review

@router.patch(
    "/manual-reviews/{review_id}",
    response_model=ManualReviewRead,
    summary="Update a manual review record",
)
async def update_manual_review(
    review_id: str,
    payload: ManualReviewUpdate,
    session: AsyncSession = Depends(get_session),
) -> ManualReviewRead:
    """Update a manual review record's status, notes, reviewer, resolution, or close reason.

    Status transitions are validated:
    - pending -> in_progress, closed
    - in_progress -> pending, awaiting_evidence, resolved, closed
    - awaiting_evidence -> in_progress, closed
    - resolved -> closed
    - closed: terminal (no transitions allowed)
    """
    try:
        review = await manual_review_service.update_review(session, review_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if review is None:
        raise HTTPException(status_code=404, detail="Manual review record not found")
    return review

@router.post(
    "/manual-reviews/{review_id}/status",
    response_model=ManualReviewRead,
    summary="Transition a manual review to a new status",
)
async def transition_review_status(
    review_id: str,
    new_status: str,
    note: str | None = None,
    actor_id: str | None = None,
    closed_reason: str | None = None,
    session: AsyncSession = Depends(get_session),
) -> ManualReviewRead:
    """Transition a manual review to a new status with validation and audit history.

    Valid statuses: pending, in_progress, awaiting_evidence, resolved, closed
    """

    valid_statuses = {
        "pending",
        "in_progress",
        "awaiting_evidence",
        "resolved",
        "closed",
    }
    if new_status not in valid_statuses:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid status: {new_status}. Valid statuses: {valid_statuses}",
        )

    try:
        review = await manual_review_service.transition_review(
            session,
            review_id,
            new_status,
            actor_id=actor_id,
            note=note,
            details={"closed_reason": closed_reason} if closed_reason else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if review is None:
        raise HTTPException(status_code=404, detail="Manual review record not found")
    return review
