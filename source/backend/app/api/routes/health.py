"""Liveness and capability discovery.

Both routes report observed state only. ``/health`` is exempt from bearer auth so
setup scripts and monitoring can reach it; it exposes no user data.
"""

from __future__ import annotations

import time

from fastapi import APIRouter, Request
from sqlalchemy import text

from app.ai.registry import available_providers
from app.core.config import API_PREFIX, APP_NAME, APP_VERSION, AXE_VERSION, SCORING_VERSION
from app.core.logging import get_logger, redact
from app.scanner.axe_runner import axe_available
from app.schemas.common import (
    DISCLAIMER,
    BrowserHealth,
    FeaturesRead,
    HealthRead,
    LimitsRead,
    MetaRead,
)

router = APIRouter(tags=["System"])
logger = get_logger(__name__)


@router.get("/health", response_model=HealthRead, summary="Liveness and component status")
async def health(request: Request) -> HealthRead:
    settings = request.app.state.settings
    engine = request.app.state.engine
    browser = request.app.state.browser

    db_status: str = "ok"
    db_error: str | None = None
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001 - reported, not raised
        db_status = "error"
        db_error = redact(str(exc))[:300]
        logger.warning("db_health_failed", extra={"event": "db.health_failed"})

    browser_health = browser.health()
    started_at = getattr(request.app.state, "started_at", time.monotonic())

    healthy = db_status == "ok" and browser_health["status"] in {"running", "disabled"}
    return HealthRead(
        status="ok" if healthy else "degraded",
        version=APP_VERSION,
        environment=settings.env,
        uptime_s=round(max(0.0, time.monotonic() - started_at), 2),
        db=db_status,  # type: ignore[arg-type]
        db_error=db_error,
        browser=BrowserHealth(
            status=browser_health["status"],  # type: ignore[arg-type]
            error=browser_health["error"],
        ),
        provider=settings.active_ai_provider,
        axe_version=AXE_VERSION,
        axe_vendored=axe_available(),
        arbitrary_url_scans=settings.arbitrary_url_scans_enabled,
    )


@router.get("/meta", response_model=MetaRead, summary="Capabilities, limits and disclaimer")
async def meta(request: Request) -> MetaRead:
    settings = request.app.state.settings

    return MetaRead(
        name=APP_NAME,
        version=APP_VERSION,
        api_base=API_PREFIX,
        axe_version=AXE_VERSION,
        axe_vendored=axe_available(),
        scoring_version=SCORING_VERSION,
        active_provider=settings.active_ai_provider,
        providers=available_providers(settings),
        limits=LimitsRead(
            scan_timeout_s=settings.scan_timeout_s,
            max_pages=settings.scan_max_pages,
            concurrency=settings.scan_concurrency,
            queue_max=settings.scan_queue_max,
            viewport={"width": settings.viewport_width, "height": settings.viewport_height},
        ),
        features=FeaturesRead(
            arbitrary_url_scans=settings.arbitrary_url_scans_enabled,
            # A bundled fixture can be scanned. The demo catalogue and the four
            # teaching fixtures remain Phase 5.
            demo_scans=True,
            explanations=True,
            repairs=True,
            verification=True,
        ),
        disclaimer=DISCLAIMER,
    )
