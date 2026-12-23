"""Scan API: create, list, detail, issues, events, cancel, delete, evidence."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_app_settings, get_runner, get_session
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.models import Issue, ScanEvent
from app.repositories import scans as repo
from app.schemas.scan import (
    IssueRead,
    Page,
    ScanCreate,
    ScanEventRead,
    ScanListItem,
    ScanRead,
)
from app.scanner.evidence import safe_path
from app.services import issue_service, report_service, scan_service
from app.services.scan_runner import ScanRunner

router = APIRouter(prefix="/scans", tags=["Scans"])

TERMINAL = {"completed", "failed", "cancelled"}
EVIDENCE_TYPES = {".png": "image/png", ".html": "text/html"}


def _not_found(scan_id: str) -> AppError:
    return AppError(
        ErrorCode.SCAN_NOT_FOUND,
        "That scan does not exist.",
        status_code=404,
        details={"scan_id": scan_id},
    )


@router.post("", response_model=ScanRead, status_code=202, summary="Create and enqueue a scan")
async def create_scan(
    payload: ScanCreate,
    session: AsyncSession = Depends(get_session),
    runner: ScanRunner = Depends(get_runner),
    settings: Settings = Depends(get_app_settings),
) -> ScanRead:
    scan = await scan_service.create_scan(session, runner, settings, payload)
    return scan_service.to_read(scan)


@router.get("", response_model=Page[ScanListItem], summary="List scans")
async def list_scans(
    q: str | None = Query(default=None, max_length=200),
    status: str | None = Query(default=None),
    days: int | None = Query(default=None, ge=1, le=365),
    impact: Literal["critical", "serious", "moderate", "minor"] | None = Query(default=None),
    date: str | None = Query(default=None, max_length=10),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> Page[ScanListItem]:
    rows, total = await repo.list_scans(
        session,
        q=q,
        status=status,
        limit=limit,
        offset=offset,
        days=days,
        impact=impact,
        date=date,
    )
    return Page[ScanListItem](
        items=[scan_service.to_list_item(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{scan_id}", response_model=ScanRead, summary="Scan status (the polling endpoint)")
async def get_scan(
    scan_id: str,
    session: AsyncSession = Depends(get_session),
) -> ScanRead:
    scan = await repo.get_scan(session, scan_id)
    if scan is None:
        raise _not_found(scan_id)
    return scan_service.to_read(scan)


@router.get(
    "/{scan_id}/issues",
    response_model=Page[IssueRead],
    summary="Issues found by a scan",
)
async def list_issues(
    scan_id: str,
    impact: str | None = Query(default=None),
    principle: str | None = Query(default=None),
    rule_id: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> Page[IssueRead]:
    scan = await repo.get_scan(session, scan_id)
    if scan is None:
        raise _not_found(scan_id)

    filters = [Issue.scan_id == scan_id]
    if impact:
        filters.append(Issue.impact == impact)
    if principle:
        filters.append(Issue.principle == principle)
    if rule_id:
        filters.append(Issue.rule_id == rule_id)

    total = await session.scalar(select(func.count()).select_from(Issue).where(*filters)) or 0
    rows = (
        await session.scalars(
            select(Issue)
            .where(*filters)
            .options(selectinload(Issue.nodes))
            .order_by(Issue.created_at, Issue.rule_id)
            .limit(limit)
            .offset(offset)
        )
    ).all()

    items = [issue_service.to_issue_read(issue) for issue in rows]
    items.sort(key=lambda item: (_IMPACT_ORDER.get(item.impact, 9), item.rule_id))
    return Page[IssueRead](items=items, total=int(total), limit=limit, offset=offset)


_IMPACT_ORDER = {"critical": 0, "serious": 1, "moderate": 2, "minor": 3}


@router.get(
    "/{scan_id}/events",
    response_model=list[ScanEventRead],
    summary="Progress events for a scan",
)
async def list_events(
    scan_id: str,
    after_id: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
) -> list[ScanEventRead]:
    scan = await repo.get_scan(session, scan_id)
    if scan is None:
        raise _not_found(scan_id)

    rows = (
        await session.scalars(
            select(ScanEvent)
            .where(ScanEvent.scan_id == scan_id, ScanEvent.id > after_id)
            .order_by(ScanEvent.id)
            .limit(limit)
        )
    ).all()
    return [
        ScanEventRead(
            id=row.id,
            ts=row.ts,
            level=row.level,
            stage=row.stage,
            message=row.message,
        )
        for row in rows
    ]


@router.post("/{scan_id}/cancel", response_model=ScanRead, status_code=202, summary="Cancel a scan")
async def cancel_scan(
    scan_id: str,
    session: AsyncSession = Depends(get_session),
    runner: ScanRunner = Depends(get_runner),
) -> ScanRead:
    scan = await repo.get_scan(session, scan_id)
    if scan is None:
        raise _not_found(scan_id)
    if scan.status in TERMINAL:
        return scan_service.to_read(scan)

    runner.request_cancel(scan_id)
    await repo.add_event(
        session, scan_id, stage=scan.stage, message="Cancellation requested.", level="warn"
    )
    await session.refresh(scan)
    return scan_service.to_read(scan)


@router.delete("/{scan_id}", status_code=204, summary="Delete a scan and its evidence")
async def delete_scan(
    scan_id: str,
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_session),
) -> Response:
    scan = await repo.get_scan(session, scan_id)
    if scan is None:
        raise _not_found(scan_id)
    if scan.status in {"queued", "running"}:
        raise AppError(
            ErrorCode.SCAN_BUSY,
            "Cancel the scan before deleting it.",
            status_code=409,
            details={"scan_id": scan_id, "status": scan.status},
        )

    await repo.delete_scan(session, scan)

    root = Path(settings.evidence_dir).resolve()
    target = (root / scan_id).resolve()
    if root in target.parents and target.exists():
        shutil.rmtree(target, ignore_errors=True)

    return Response(status_code=204)


@router.get(
    "/{scan_id}/report",
    summary="Report for a stored scan (JSON or printable HTML)",
)
async def get_report(
    scan_id: str,
    format: Literal["json", "html"] = Query(default="json"),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_session),
):
    """Assemble an export from stored rows; nothing is rescanned at export time."""
    report = await report_service.build_report(session, settings, scan_id)
    headers = {
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    }

    if format == "html":
        return Response(
            content=report_service.render_html(report, settings),
            media_type="text/html; charset=utf-8",
            headers={
                **headers,
                "Content-Disposition": f'inline; filename="accesslens-{scan_id}.html"',
                "Content-Security-Policy": (
                    "default-src 'none'; img-src data:; style-src 'unsafe-inline'"
                ),
            },
        )

    return JSONResponse(
        content=jsonable_encoder(report),
        headers={
            **headers,
            "Content-Disposition": f'attachment; filename="accesslens-{scan_id}.json"',
        },
    )


@router.get(
    "/{scan_id}/evidence/{filename}",
    summary="Serve a captured screenshot or document",
)
async def get_evidence(
    scan_id: str,
    filename: str,
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_session),
) -> FileResponse:
    scan = await repo.get_scan(session, scan_id)
    if scan is None:
        raise _not_found(scan_id)

    suffix = Path(filename).suffix.lower()
    if suffix not in EVIDENCE_TYPES:
        raise AppError(
            ErrorCode.NOT_FOUND,
            "That evidence file type is not served.",
            status_code=404,
            details={"filename": filename},
        )

    try:
        path = safe_path(Path(settings.evidence_dir), scan_id, filename)
    except ValueError as exc:
        raise AppError(
            ErrorCode.NOT_FOUND,
            "That evidence file does not exist.",
            status_code=404,
            details={"filename": filename},
        ) from exc

    if not path.is_file():
        raise AppError(
            ErrorCode.NOT_FOUND,
            "That evidence file does not exist.",
            status_code=404,
            details={"filename": filename},
        )
    return FileResponse(path, media_type=EVIDENCE_TYPES[suffix])


__all__ = ["router"]
