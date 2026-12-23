"""Application lifespan: database, schema, orphan reconciliation, Chromium."""

from __future__ import annotations

import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import Settings
from app.core.logging import get_logger
from app.db.init_db import init_db, reconcile_orphan_scans
from app.db.session import build_engine, build_session_factory
from app.scanner.browser import BrowserManager
from app.services.scan_runner import ScanRunner

logger = get_logger(__name__)


def create_lifespan(settings: Settings) -> Callable[[FastAPI], AsyncIterator[None]]:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        settings.ensure_directories()

        engine = build_engine(settings.database_url)
        session_factory = build_session_factory(engine)
        browser = BrowserManager(
            headless=settings.browser_headless,
            launch_timeout_ms=settings.browser_launch_timeout_ms,
            enabled=settings.browser_enabled,
        )

        app.state.settings = settings
        app.state.engine = engine
        app.state.session_factory = session_factory
        app.state.browser = browser
        app.state.started_at = time.monotonic()

        runner = ScanRunner(
            settings=settings,
            browser=browser,
            session_factory=session_factory,
            evidence_root=settings.evidence_dir,
        )
        app.state.runner = runner

        await init_db(engine, session_factory)
        reconciled = await reconcile_orphan_scans(session_factory)
        if reconciled:
            logger.warning(
                "orphan_scans_reconciled",
                extra={"event": "scan.orphans_reconciled"},
            )

        if settings.browser_enabled:
            started = await browser.start()
            if not started:
                logger.warning(
                    "browser_unavailable",
                    extra={"event": "browser.unavailable"},
                )
        else:
            logger.info("browser_disabled", extra={"event": "browser.disabled"})

        await runner.start()

        logger.info(
            "app_started",
            extra={"event": "app.started"},
        )
        try:
            yield
        finally:
            await runner.shutdown()
            await browser.stop()
            await engine.dispose()
            logger.info("app_stopped", extra={"event": "app.stopped"})

    return lifespan
