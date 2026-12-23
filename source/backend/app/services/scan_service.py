"""Scan use cases: validate a target, create the row, map it for the API."""

from __future__ import annotations

import json

from app.core.config import APP_VERSION, AXE_VERSION, Settings
from app.core.errors import AppError, ErrorCode
from app.models import Scan
from app.models.base import new_id, utc_now
from app.repositories import scans as repo
from app.schemas.scan import ScanCounts, ScanCreate, ScanListItem, ScanRead
from app.scanner.axe_runner import build_ruleset
from app.scanner.demo_registry import load_demo
from app.scanner.url_guard import validate_target
from app.services.scan_runner import ScanRunner


def viewport_for(payload: ScanCreate, settings: Settings) -> dict[str, int]:
    if payload.viewport is not None:
        return {"width": payload.viewport.width, "height": payload.viewport.height}
    return {"width": settings.viewport_width, "height": settings.viewport_height}


async def create_scan(
    session,  # type: ignore[no-untyped-def]
    runner: ScanRunner,
    settings: Settings,
    payload: ScanCreate,
) -> Scan:
    """Validate synchronously (syntax, host, DNS class), persist, then enqueue."""
    if not runner.has_capacity:
        raise AppError(
            ErrorCode.SCAN_BUSY,
            "The scan queue is full. Wait for a running scan to finish.",
            status_code=429,
            details={"queue_max": settings.scan_queue_max},
        )

    if payload.demo_slug:
        demo = load_demo(payload.demo_slug)
        target_type = "demo"
        target_input = demo.slug
        requested_url = None
    else:
        assert payload.url is not None
        resolved = await validate_target(
            payload.url, allow_arbitrary=settings.arbitrary_url_scans_enabled
        )
        target_type = "url"
        target_input = payload.url
        requested_url = resolved.url

    ruleset = build_ruleset(payload.wcag_level, payload.include_best_practices)
    timestamp = utc_now()
    scan = Scan(
        id=new_id(),
        status="queued",
        stage="queued",
        target_type=target_type,
        target_input=target_input,
        requested_url=requested_url,
        demo_slug=payload.demo_slug if target_type == "demo" else None,
        wcag_level=payload.wcag_level,
        ruleset=ruleset,
        viewport_json=json.dumps(viewport_for(payload, settings)),
        axe_version=AXE_VERSION,
        app_version=APP_VERSION,
        created_at=timestamp,
        updated_at=timestamp,
    )

    await repo.insert_scan(session, scan)

    if payload.max_pages > 1:
        await repo.add_event(
            session,
            scan.id,
            stage="queued",
            message="Single-page capture: multi-page crawling is not implemented in v1.",
            level="warn",
        )

    try:
        await runner.enqueue(scan.id)
    except AppError:
        await repo.delete_scan(session, scan)
        raise

    return scan


def counts_for(scan: Scan) -> ScanCounts:
    return ScanCounts(
        critical=scan.count_critical,
        serious=scan.count_serious,
        moderate=scan.count_moderate,
        minor=scan.count_minor,
        total=scan.total_issues,
    )


def _viewport(scan: Scan) -> dict[str, int]:
    try:
        payload = json.loads(scan.viewport_json)
        return {
            "width": int(payload.get("width", 1280)),
            "height": int(payload.get("height", 800)),
        }
    except (ValueError, TypeError, AttributeError):
        return {"width": 1280, "height": 800}


def to_read(scan: Scan) -> ScanRead:
    return ScanRead(
        id=scan.id,
        status=scan.status,  # type: ignore[arg-type]
        stage=scan.stage,
        target_type=scan.target_type,  # type: ignore[arg-type]
        target_input=scan.target_input,
        requested_url=scan.requested_url,
        final_url=scan.final_url,
        demo_slug=scan.demo_slug,
        page_title=scan.page_title,
        http_status=scan.http_status,
        wcag_level=scan.wcag_level,
        ruleset=scan.ruleset,
        viewport=_viewport(scan),
        axe_version=scan.axe_version,
        app_version=scan.app_version,
        score=scan.score,
        counts=counts_for(scan),
        page_count=scan.page_count,
        duration_ms=scan.duration_ms,
        error=(
            {"code": scan.error_code, "message": scan.error_message or ""}
            if scan.error_code
            else None
        ),
        created_at=scan.created_at,
        updated_at=scan.updated_at,
        started_at=scan.started_at,
        finished_at=scan.finished_at,
    )


def to_list_item(scan: Scan) -> ScanListItem:
    return ScanListItem(
        id=scan.id,
        status=scan.status,  # type: ignore[arg-type]
        target_type=scan.target_type,  # type: ignore[arg-type]
        target_input=scan.target_input,
        page_title=scan.page_title,
        score=scan.score,
        counts=counts_for(scan),
        duration_ms=scan.duration_ms,
        created_at=scan.created_at,
        finished_at=scan.finished_at,
    )


__all__ = ["counts_for", "create_scan", "to_list_item", "to_read", "viewport_for"]
