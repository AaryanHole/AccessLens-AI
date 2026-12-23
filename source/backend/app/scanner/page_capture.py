"""Deterministic page capture: navigate, settle, and read what we actually got.

Settling is deliberately bounded: a hostile or chatty page must not be able to
hold a scan open, so network-idle is best effort with a hard cap and the caller
wraps the whole scan in its own timeout as well.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from app.core.errors import AppError, ErrorCode
from app.core.logging import get_logger

logger = get_logger(__name__)

SETTLE_IDLE_MS = 2_000
SETTLE_MAX_MS = 6_000


@dataclass(slots=True)
class PageCapture:
    requested_url: str
    final_url: str
    title: str
    http_status: int | None
    load_ms: int
    html: str


async def dismiss_dialogs(page) -> None:  # type: ignore[no-untyped-def]
    """Never let a confirm()/alert() block a scan."""

    async def handler(dialog) -> None:  # type: ignore[no-untyped-def]
        try:
            await dialog.dismiss()
        except Exception:  # noqa: BLE001 - dialog may already be gone
            pass

    page.on("dialog", handler)


async def _settle(page) -> None:  # type: ignore[no-untyped-def]
    try:
        await page.wait_for_load_state("networkidle", timeout=SETTLE_IDLE_MS)
    except Exception:  # noqa: BLE001 - busy pages are expected
        pass
    # One animation frame plus a short paint window, capped.
    try:
        await page.evaluate(
            "() => new Promise((resolve) => requestAnimationFrame(() => setTimeout(resolve, 120)))"
        )
    except Exception:  # noqa: BLE001
        pass


async def navigate(page, url: str, *, timeout_ms: int) -> PageCapture:
    """Load a URL with a real response and capture its final state."""
    started = time.perf_counter()
    try:
        response = await page.goto(url, wait_until="load", timeout=timeout_ms)
    except AppError:
        raise
    except Exception as exc:  # noqa: BLE001 - mapped to a stable code
        raise AppError(
            ErrorCode.NAVIGATION_FAILED,
            "The page could not be loaded. It may be offline, slow or blocking automated browsers.",
            status_code=502,
            details={"url": url, "error": type(exc).__name__},
        ) from exc

    await _settle(page)
    load_ms = int((time.perf_counter() - started) * 1000)

    http_status = response.status if response is not None else None
    if http_status is not None and http_status >= 400:
        raise AppError(
            ErrorCode.HTTP_ERROR,
            f"The page responded with HTTP {http_status}.",
            status_code=502,
            details={"url": url, "status": http_status},
        )

    try:
        title = await page.title()
    except Exception:  # noqa: BLE001
        title = ""

    try:
        html = await page.content()
    except Exception:  # noqa: BLE001
        html = ""

    return PageCapture(
        requested_url=url,
        final_url=page.url,
        title=title.strip(),
        http_status=http_status,
        load_ms=load_ms,
        html=html,
    )


async def set_html(page, html: str, *, url: str) -> PageCapture:
    """Render bundled HTML with no navigation at all (demo mode)."""
    started = time.perf_counter()
    try:
        await page.set_content(html, wait_until="load")
    except Exception as exc:  # noqa: BLE001
        raise AppError(
            ErrorCode.NAVIGATION_FAILED,
            "The bundled fixture could not be rendered.",
            status_code=500,
            details={"error": type(exc).__name__},
        ) from exc
    await _settle(page)
    try:
        title = await page.title()
    except Exception:  # noqa: BLE001
        title = ""

    return PageCapture(
        requested_url=url,
        final_url=url,
        title=title.strip(),
        http_status=None,
        load_ms=int((time.perf_counter() - started) * 1000),
        html=html,
    )


__all__ = ["PageCapture", "dismiss_dialogs", "navigate", "set_html"]
