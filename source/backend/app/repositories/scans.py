"""Scan persistence: create, read, list, write results, delete.

Findings are written incrementally so a scan that hits its time budget keeps what
it already captured (architecture §5.1: timeout ⇒ ``failed/TIMEOUT`` with partial
results kept). Every write is idempotent: a scan has one page row, so a repeat
call refreshes evidence instead of inserting duplicate issues.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Issue, IssueNode, Scan, ScanEvent, ScanPage
from app.models.base import new_id
from app.scanner.normalizer import IssueDraft
from app.scanner.scoring import ScoreBreakdown

MAX_EVENTS_PER_SCAN = 200


@dataclass(slots=True)
class PageData:
    """Plain page values: safe to rebuild after a rollback, unlike an ORM row."""

    url: str
    final_url: str | None = None
    http_status: int | None = None
    title: str | None = None
    load_ms: int | None = None
    screenshot_path: str | None = None
    document_path: str | None = None
    document_bytes: int | None = None


async def insert_scan(session, scan: Scan) -> Scan:  # type: ignore[no-untyped-def]
    session.add(scan)
    await session.commit()
    await session.refresh(scan)
    return scan


async def get_scan(session, scan_id: str) -> Scan | None:  # type: ignore[no-untyped-def]
    return await session.get(Scan, scan_id)


async def list_scans(
    session,  # type: ignore[no-untyped-def]
    *,
    q: str | None,
    status: str | None,
    limit: int,
    offset: int,
    days: int | None = None,
    impact: str | None = None,
    date: str | None = None,
) -> tuple[list[Scan], int]:
    from datetime import datetime, timedelta, timezone

    filters = []
    if q:
        pattern = f"%{q.strip()}%"
        filters.append(or_(Scan.target_input.ilike(pattern), Scan.page_title.ilike(pattern)))
    if status:
        filters.append(Scan.status == status)
    if days is not None:
        cutoff = (
            (datetime.now(timezone.utc) - timedelta(days=days))
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )
        filters.append(Scan.created_at >= cutoff)
    if date:
        filters.append(func.substr(Scan.created_at, 1, 10) == date[:10])
    if impact == "critical":
        filters.append(Scan.count_critical > 0)
    elif impact == "serious":
        filters.append(Scan.count_serious > 0)
    elif impact == "moderate":
        filters.append(Scan.count_moderate > 0)
    elif impact == "minor":
        filters.append(Scan.count_minor > 0)

    total = await session.scalar(select(func.count()).select_from(Scan).where(*filters)) or 0
    rows = (
        await session.scalars(
            select(Scan)
            .where(*filters)
            .order_by(Scan.created_at.desc(), Scan.id.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()
    return list(rows), int(total)


async def add_event(
    session,  # type: ignore[no-untyped-def]
    scan_id: str,
    *,
    stage: str | None,
    message: str,
    level: str = "info",
) -> None:
    count = await session.scalar(
        select(func.count()).select_from(ScanEvent).where(ScanEvent.scan_id == scan_id)
    )
    if (count or 0) >= MAX_EVENTS_PER_SCAN:
        return
    session.add(ScanEvent(scan_id=scan_id, stage=stage, message=message[:1000], level=level))
    await session.commit()


async def set_status(
    session,  # type: ignore[no-untyped-def]
    scan: Scan,
    *,
    status: str,
    stage: str | None = None,
    error_code: str | None = None,
    error_message: str | None = None,
    started_at: str | None = None,
    finished_at: str | None = None,
    duration_ms: int | None = None,
) -> None:
    scan.status = status
    if stage is not None:
        scan.stage = stage
    if error_code is not None:
        scan.error_code = error_code
    if error_message is not None:
        scan.error_message = error_message[:2000]
    if started_at is not None:
        scan.started_at = started_at
    if finished_at is not None:
        scan.finished_at = finished_at
    if duration_ms is not None:
        scan.duration_ms = duration_ms
    await session.commit()


def _apply_counts(scan: Scan, drafts: list[IssueDraft]) -> None:
    counts = Counter(draft.impact for draft in drafts)
    scan.total_issues = len(drafts)
    scan.count_critical = counts.get("critical", 0)
    scan.count_serious = counts.get("serious", 0)
    scan.count_moderate = counts.get("moderate", 0)
    scan.count_minor = counts.get("minor", 0)
    scan.page_count = 1


async def _refresh_node_evidence(
    session: AsyncSession, scan: Scan, drafts: list[IssueDraft]
) -> None:
    """Copy bounding boxes and screenshots captured since the first write."""
    rows = (
        await session.scalars(
            select(Issue)
            .where(Issue.scan_id == scan.id)
            .options(selectinload(Issue.nodes))
        )
    ).all()
    by_key = {(issue.rule_id, issue.fingerprint): issue for issue in rows}

    for draft in drafts:
        issue = by_key.get((draft.rule_id, draft.fingerprint))
        if issue is None:
            continue
        nodes = sorted(issue.nodes, key=lambda item: item.ordinal)
        for index, node in enumerate(draft.nodes):
            if index >= len(nodes):
                break
            row = nodes[index]
            if node.bbox:
                row.bbox = json.dumps(node.bbox)
                row.is_hidden = 1 if node.is_hidden else 0
            if node.screenshot_path:
                row.screenshot_path = node.screenshot_path


async def _write_findings(
    session: AsyncSession,
    scan: Scan,
    *,
    page: PageData,
    drafts: list[IssueDraft],
    axe_version: str | None,
) -> None:
    """Insert the page and issues once, then keep refreshing their evidence."""
    page_row = await session.scalar(select(ScanPage).where(ScanPage.scan_id == scan.id))

    if page_row is None:
        page_row = ScanPage(
            id=new_id(),
            scan_id=scan.id,
            url=page.url,
            final_url=page.final_url,
            http_status=page.http_status,
            title=page.title,
            load_ms=page.load_ms,
            screenshot_path=page.screenshot_path,
            document_path=page.document_path,
            document_bytes=page.document_bytes,
        )
        session.add(page_row)

        for draft in drafts:
            issue = Issue(
                id=new_id(),
                scan_id=scan.id,
                page_id=page_row.id,
                rule_id=draft.rule_id,
                impact=draft.impact,
                principle=draft.principle,
                title=draft.title,
                description=draft.description,
                help_url=draft.help_url,
                wcag_tags=json.dumps(draft.wcag_tags),
                node_count=max(1, draft.node_count),
                health_cost=draft_node_cost(draft),
                fingerprint=draft.fingerprint,
            )
            session.add(issue)
            for ordinal, node in enumerate(draft.nodes, start=1):
                session.add(
                    IssueNode(
                        id=new_id(),
                        issue_id=issue.id,
                        ordinal=ordinal,
                        target_selectors=json.dumps(node.target),
                        html_snippet=node.html_snippet or None,
                        failure_summary=node.failure_summary or None,
                        bbox=json.dumps(node.bbox) if node.bbox else None,
                        screenshot_path=node.screenshot_path,
                        is_hidden=1 if node.is_hidden else 0,
                    )
                )
    else:
        page_row.final_url = page.final_url or page_row.final_url
        if page.http_status is not None:
            page_row.http_status = page.http_status
        if page.title:
            page_row.title = page.title
        if page.load_ms is not None:
            page_row.load_ms = page.load_ms
        if page.screenshot_path:
            page_row.screenshot_path = page.screenshot_path
        if page.document_path:
            page_row.document_path = page.document_path
            page_row.document_bytes = page.document_bytes
        await _refresh_node_evidence(session, scan, drafts)

    _apply_counts(scan, drafts)
    if axe_version:
        scan.axe_version = axe_version


async def save_findings(
    session: AsyncSession,
    scan: Scan,
    *,
    page: PageData,
    drafts: list[IssueDraft],
    axe_version: str | None,
) -> None:
    """Commit the findings captured so far. Safe to call more than once."""
    await _write_findings(session, scan, page=page, drafts=drafts, axe_version=axe_version)
    await session.commit()


async def finalize_scan(
    session: AsyncSession,
    scan: Scan,
    *,
    breakdown: ScoreBreakdown,
    axe_version: str,
    finished_at: str,
    duration_ms: int,
) -> None:
    """Complete a scan that ran to the end, in one transaction."""
    counts = breakdown.counts
    scan.score = breakdown.score
    scan.total_issues = sum(counts.values())
    scan.count_critical = counts.get("critical", 0)
    scan.count_serious = counts.get("serious", 0)
    scan.count_moderate = counts.get("moderate", 0)
    scan.count_minor = counts.get("minor", 0)
    scan.page_count = 1
    scan.axe_version = axe_version
    scan.status = "completed"
    scan.stage = "completed"
    scan.finished_at = finished_at
    scan.duration_ms = duration_ms
    scan.error_code = None
    scan.error_message = None
    await session.commit()


async def record_timeout(
    session: AsyncSession,
    scan: Scan,
    *,
    page: PageData | None,
    drafts: list[IssueDraft],
    axe_version: str | None,
    error_code: str,
    error_message: str,
    event_message: str,
    finished_at: str,
    duration_ms: int,
) -> None:
    """Mark the scan failed on its time budget and keep what it had captured.

    One transaction covers the findings and the status change, so a scan can never
    be recorded as timed out with half-written issues. ``score`` stays ``None``:
    a partial issue set cannot produce an honest Health Score.
    """
    if page is not None:
        await _write_findings(
            session, scan, page=page, drafts=drafts, axe_version=axe_version
        )
        scan.final_url = page.final_url or scan.final_url
        scan.page_title = page.title or scan.page_title
        if page.http_status is not None:
            scan.http_status = page.http_status

    scan.score = None
    scan.status = "failed"
    scan.stage = "timeout"
    scan.error_code = error_code
    scan.error_message = error_message[:2000]
    scan.finished_at = finished_at
    scan.duration_ms = duration_ms
    session.add(
        ScanEvent(
            scan_id=scan.id,
            stage="timeout",
            message=event_message[:1000],
            level="error",
        )
    )
    await session.commit()


def draft_node_cost(draft: IssueDraft) -> int:
    from app.scanner.scoring import WEIGHTS, NODE_CAP

    weight = WEIGHTS.get(draft.impact, WEIGHTS["minor"])
    return weight * min(max(draft.node_count, 1), NODE_CAP)


async def delete_scan(session, scan: Scan) -> None:  # type: ignore[no-untyped-def]
    await session.execute(delete(Scan).where(Scan.id == scan.id))
    await session.commit()


__all__ = [
    "MAX_EVENTS_PER_SCAN",
    "PageData",
    "add_event",
    "delete_scan",
    "finalize_scan",
    "get_scan",
    "insert_scan",
    "list_scans",
    "record_timeout",
    "save_findings",
    "set_status",
]
