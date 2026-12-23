"""Playwright browser lifecycle (Chromium or Firefox): one browser process for the app lifetime.

Scanning itself is Phase 2. Phase 1 owns startup, shutdown, isolation defaults and
an honest status for ``/health``. Two hardening defaults are set here already:
service workers are blocked for every context, and a failure to launch Chromium is
reported (``/health`` -> degraded) instead of taking the API down.
"""

from __future__ import annotations

import asyncio
from typing import Any, Literal

from app.core.logging import get_logger, redact

logger = get_logger(__name__)

BrowserStatus = Literal["running", "stopped", "error", "disabled"]
BrowserEngine = Literal["chromium", "firefox"]

_LAUNCH_ARGS = (
    "--disable-dev-shm-usage",
    "--disable-background-networking",
    "--disable-component-update",
    "--no-first-run",
    "--no-default-browser-check",
)


class BrowserManager:
    """Owns the Chromium process. One instance per application."""

    def __init__(
        self,
        headless: bool = True,
        launch_timeout_ms: int = 30_000,
        enabled: bool = True,
        engine: BrowserEngine = "chromium",
        channel: str | None = None,
    ) -> None:
        if engine not in {"chromium", "firefox"}:
            raise ValueError(f"Unsupported browser engine: {engine}")
        self.engine: BrowserEngine = engine
        self.channel: str | None = channel
        self._display_name = "Chromium" if engine == "chromium" else "Firefox"
        self.headless = headless
        self.launch_timeout_ms = launch_timeout_ms
        self.enabled = enabled
        self.status: BrowserStatus = "stopped" if enabled else "disabled"
        self.last_error: str | None = None
        self._playwright: Any | None = None
        self._browser: Any | None = None
        self._lock = asyncio.Lock()

    @property
    def is_running(self) -> bool:
        browser = self._browser
        return bool(browser is not None and browser.is_connected())

    @property
    def version(self) -> str | None:
        """The actual browser build in use, for honest preview/verification metadata."""
        browser = self._browser
        if browser is None:
            return None
        try:
            return str(browser.version) or None
        except Exception:  # noqa: BLE001 - metadata must never break a request
            return None

    async def start(self) -> bool:
        """Launch the configured browser engine. Never raises on a missing browser."""
        if not self.enabled:
            self.status = "disabled"
            return False
        async with self._lock:
            if self.is_running:
                self.status = "running"
                return True
            try:
                from playwright.async_api import async_playwright

                self._playwright = await async_playwright().start()
                launcher = getattr(self._playwright, self.engine)
                launch_kwargs = {
                    "headless": self.headless,
                    "timeout": self.launch_timeout_ms,
                }
                if self.engine == "chromium":
                    launch_kwargs["args"] = list(_LAUNCH_ARGS)
                    if self.channel:
                        launch_kwargs["channel"] = self.channel
                self._browser = await launcher.launch(**launch_kwargs)
                self.status = "running"
                self.last_error = None
                logger.info("browser_started", extra={"event": "browser.started", "engine": self.engine})
                return True
            except Exception as exc:  # noqa: BLE001 - surfaced through /health
                self.status = "error"
                self.last_error = redact(str(exc))[:400]
                logger.warning(
                    "browser_start_failed",
                    extra={"event": "browser.start_failed"},
                    exc_info=True,
                )
                await self._teardown()
                return False

    async def new_context(
        self,
        viewport: dict[str, int] | None = None,
        *,
        reduced_motion: Literal["reduce", "no-preference"] = "reduce",
        locale: str = "en-US",
        timezone: str = "UTC",
    ) -> Any:
        """Fresh, isolated context per scan. Service workers are always blocked."""
        if not self.is_running:
            raise RuntimeError(f"{self._display_name} is not running; call start() before new_context().")
        return await self._browser.new_context(
            viewport=viewport or {"width": 1280, "height": 800},
            service_workers="block",
            reduced_motion=reduced_motion,
            locale=locale,
            timezone_id=timezone,
            ignore_https_errors=False,
            java_script_enabled=True,
        )

    async def stop(self) -> None:
        await self._teardown()
        self.status = "disabled" if not self.enabled else "stopped"

    async def _teardown(self) -> None:
        browser, playwright = self._browser, self._playwright
        self._browser, self._playwright = None, None
        if browser is not None:
            try:
                await browser.close()
            except Exception:  # noqa: BLE001 - best-effort shutdown
                logger.warning("browser_close_failed", extra={"event": "browser.close_failed"})
        if playwright is not None:
            try:
                await playwright.stop()
            except Exception:  # noqa: BLE001
                logger.warning("playwright_stop_failed", extra={"event": "playwright.stop_failed"})

    def health(self) -> dict[str, str | None]:
        status: BrowserStatus = self.status
        if self.enabled and status == "running" and not self.is_running:
            status = "error"
            self.last_error = self.last_error or f"{self._display_name} is no longer connected."
        return {"status": status, "error": self.last_error}


__all__ = ["BrowserEngine", "BrowserManager", "BrowserStatus"]
