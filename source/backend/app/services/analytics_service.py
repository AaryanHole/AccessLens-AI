"""Analytics aggregations over persisted scan, issue, repair and verification rows."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories import analytics as repo
from app.schemas.analytics import (
    ActionCenterRead,
    ActionIssueItem,
    ActionRepairItem,
    ActionReviewItem,
    ActionVerificationItem,
    OverviewRead,
    SeverityCounts,
    TopPrincipleRead,
    TopRuleRead,
    TrendPoint,
)


async def get_overview(session: AsyncSession, days: int) -> OverviewRead:
    payload = await repo.overview(session, days)
    return OverviewRead(
        days=payload["days"],
        scans=payload["scans"],
        completed=payload["completed"],
        failed=payload["failed"],
        avg_score=payload["avg_score"],
        score_delta=payload["score_delta"],
        resolved_issues=payload["resolved_issues"],
        issues_by_severity=SeverityCounts(**payload["issues_by_severity"]),
        top_rules=[TopRuleRead(**item) for item in payload["top_rules"]],
        top_principles=[TopPrincipleRead(**item) for item in payload["top_principles"]],
        ai_calls_saved=payload["ai_calls_saved"],
        pending_manual_reviews=payload["pending_manual_reviews"],
        open_critical_serious=payload["open_critical_serious"],
        verified_repair_rate=payload["verified_repair_rate"],
    )


async def get_trends(session: AsyncSession, days: int, group_by: str) -> list[TrendPoint]:
    rows = await repo.trends(session, days, group_by)
    return [TrendPoint(**row) for row in rows]


async def get_rules(session: AsyncSession, days: int, limit: int) -> list[TopRuleRead]:
    rows = await repo.rules(session, days, limit)
    return [TopRuleRead(**row) for row in rows]


async def get_action_center(session: AsyncSession, limit: int = 6) -> ActionCenterRead:
    payload = await repo.action_center(session, limit=limit)
    return ActionCenterRead(
        pending_manual_reviews_count=payload["pending_manual_reviews_count"],
        open_manual_reviews_count=payload["open_manual_reviews_count"],
        failed_verifications_count=payload["failed_verifications_count"],
        unverified_repairs_count=payload["unverified_repairs_count"],
        critical_issues_count=payload["critical_issues_count"],
        pending_manual_reviews=[ActionReviewItem(**item) for item in payload["pending_manual_reviews"]],
        failed_verifications=[ActionVerificationItem(**item) for item in payload["failed_verifications"]],
        unverified_repairs=[ActionRepairItem(**item) for item in payload["unverified_repairs"]],
        critical_issues=[ActionIssueItem(**item) for item in payload["critical_issues"]],
    )


__all__ = ["get_action_center", "get_overview", "get_rules", "get_trends"]