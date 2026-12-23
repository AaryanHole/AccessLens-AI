"""Analytics API: overview, trends and rule frequency from persisted rows."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.schemas.analytics import ActionCenterRead, OverviewRead, TopRuleRead, TrendPoint
from app.services import analytics_service

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("/overview", response_model=OverviewRead, summary="Analytics overview")
async def overview(
    days: int = Query(default=30, ge=1, le=365),
    session: AsyncSession = Depends(get_session),
) -> OverviewRead:
    return await analytics_service.get_overview(session, days)


@router.get("/trends", response_model=list[TrendPoint], summary="Score/issue trend points")
async def trends(
    days: int = Query(default=30, ge=1, le=365),
    group_by: Literal["target", "day"] = Query(default="target"),
    session: AsyncSession = Depends(get_session),
) -> list[TrendPoint]:
    return await analytics_service.get_trends(session, days, group_by)


@router.get("/rules", response_model=list[TopRuleRead], summary="Top failing rules")
async def rules(
    days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=10, ge=1, le=50),
    session: AsyncSession = Depends(get_session),
) -> list[TopRuleRead]:
    return await analytics_service.get_rules(session, days, limit)


@router.get(
    "/action-center",
    response_model=ActionCenterRead,
    summary="Actionable queue across manual reviews, verifications, repairs and critical issues",
)
async def action_center(
    limit: int = Query(default=6, ge=1, le=20),
    session: AsyncSession = Depends(get_session),
) -> ActionCenterRead:
    return await analytics_service.get_action_center(session, limit=limit)


__all__ = ["router"]