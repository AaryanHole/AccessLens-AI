"""Issue reads: one issue with its nodes, page context and explanation."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Issue, Scan, ScanPage


async def get_issue(session: AsyncSession, issue_id: str) -> Issue | None:
    """Load an issue with the two collections the detail screen renders."""
    return await session.scalar(
        select(Issue)
        .where(Issue.id == issue_id)
        .options(
            selectinload(Issue.nodes),
            selectinload(Issue.explanation),
            selectinload(Issue.repairs),
        )
    )


async def get_scan_and_page(
    session: AsyncSession, issue: Issue
) -> tuple[Scan | None, ScanPage | None]:
    """The scan and captured page an issue belongs to (FKs guarantee they exist)."""
    scan = await session.get(Scan, issue.scan_id)
    page = await session.get(ScanPage, issue.page_id)
    return scan, page


__all__ = ["get_issue", "get_scan_and_page"]
