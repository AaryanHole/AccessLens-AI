"""Issue API: cross-scan listing, single issue detail, and UNDERSTAND explanation call."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.api.deps import get_app_settings, get_session
from app.core.config import Settings
from app.models import Issue, ManualReview, Repair, Scan, Verification
from app.schemas.knowledge import ExplainOptions, ExplanationRead, IssueDetailRead
from app.schemas.scan import Page
from app.services import explain_service, issue_service

router = APIRouter(prefix="/issues", tags=["Issues"])


class CrossScanIssueRead(BaseModel):
    id: str
    scan_id: str
    scan_target: str
    scan_title: str | None = None
    scan_created_at: str
    rule_id: str
    impact: str
    principle: str | None = None
    title: str
    node_count: int = Field(ge=0, default=0)
    repair_count: int = Field(ge=0, default=0)
    latest_verification_status: str | None = None
    open_manual_reviews: int = Field(ge=0, default=0)


@router.get(
    "",
    response_model=Page[CrossScanIssueRead],
    summary="List accessibility issues across all scans",
)
async def list_all_issues(
    q: str | None = Query(default=None, max_length=200),
    impact: Literal["critical", "serious", "moderate", "minor"] | None = Query(default=None),
    principle: str | None = Query(default=None, max_length=60),
    rule_id: str | None = Query(default=None, max_length=120),
    scan_id: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> Page[CrossScanIssueRead]:
    filters = []
    if q:
        pat = f"%{q.strip()}%"
        filters.append(
            or_(
                Issue.title.ilike(pat),
                Issue.rule_id.ilike(pat),
                Scan.target_input.ilike(pat),
                Scan.page_title.ilike(pat),
            )
        )
    if impact:
        filters.append(Issue.impact == impact)
    if principle:
        filters.append(Issue.principle == principle)
    if rule_id:
        filters.append(Issue.rule_id == rule_id)
    if scan_id:
        filters.append(Issue.scan_id == scan_id)

    total = int(
        await session.scalar(
            select(func.count())
            .select_from(Issue)
            .join(Scan, Issue.scan_id == Scan.id)
            .where(*filters)
        )
        or 0
    )

    repair_count_sq = (
        select(func.count(Repair.id))
        .where(Repair.issue_id == Issue.id)
        .correlate(Issue)
        .scalar_subquery()
    )
    open_mr_sq = (
        select(func.count(ManualReview.id))
        .where(
            ManualReview.issue_id == Issue.id,
            ManualReview.status.in_(("pending", "in_progress", "awaiting_evidence")),
        )
        .correlate(Issue)
        .scalar_subquery()
    )
    v_alias = aliased(Verification)
    r_alias = aliased(Repair)
    latest_v_sq = (
        select(v_alias.status)
        .join(r_alias, v_alias.repair_id == r_alias.id)
        .where(r_alias.issue_id == Issue.id)
        .order_by(v_alias.created_at.desc(), v_alias.id.desc())
        .limit(1)
        .correlate(Issue)
        .scalar_subquery()
    )

    rows = (
        await session.execute(
            select(
                Issue,
                Scan.target_input,
                Scan.page_title,
                Scan.created_at,
                repair_count_sq.label("repair_count"),
                open_mr_sq.label("open_manual_reviews"),
                latest_v_sq.label("latest_verification_status"),
            )
            .join(Scan, Issue.scan_id == Scan.id)
            .where(*filters)
            .order_by(
                case(
                    (Issue.impact == "critical", 0),
                    (Issue.impact == "serious", 1),
                    (Issue.impact == "moderate", 2),
                    else_=3,
                ),
                Scan.created_at.desc(),
                Issue.rule_id,
            )
            .limit(limit)
            .offset(offset)
        )
    ).all()

    items = [
        CrossScanIssueRead(
            id=iss.id,
            scan_id=iss.scan_id,
            scan_target=target_input or "",
            scan_title=page_title,
            scan_created_at=scan_created_at,
            rule_id=iss.rule_id,
            impact=iss.impact,
            principle=iss.principle,
            title=iss.title,
            node_count=int(iss.node_count or 0),
            repair_count=int(rep_cnt or 0),
            latest_verification_status=ver_status,
            open_manual_reviews=int(open_mr or 0),
        )
        for iss, target_input, page_title, scan_created_at, rep_cnt, open_mr, ver_status in rows
    ]
    return Page[CrossScanIssueRead](items=items, total=total, limit=limit, offset=offset)


@router.get(
    "/{issue_id}",
    response_model=IssueDetailRead,
    summary="One issue with nodes, scan context and explanation",
)
async def get_issue(
    issue_id: str,
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_session),
) -> IssueDetailRead:
    return await issue_service.get_detail(session, issue_id, settings)


@router.post(
    "/{issue_id}/explain",
    response_model=ExplanationRead,
    summary="Explain an issue in plain language",
)
async def explain_issue(
    issue_id: str,
    payload: ExplainOptions | None = None,
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_session),
) -> ExplanationRead:
    """Return the stored explanation, or generate one.

    ``provider`` overrides the configured provider for this call; ``force``
    regenerates even when an explanation exists. Nothing is stored when the
    provider is unavailable (503) or its reply fails validation (422).
    """
    return await explain_service.explain(
        session, settings, issue_id, payload or ExplainOptions()
    )


__all__ = ["router"]
