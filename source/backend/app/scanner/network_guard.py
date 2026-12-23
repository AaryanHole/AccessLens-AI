"""SSRF gate 3: validate every request a live page makes.

Installed on the page *before* the first navigation, so the document request,
redirects, iframes, XHR/fetch, fonts, media and WebSocket handshakes all pass
through the same decision. Non-``GET``/``HEAD`` methods are aborted outright, so
scanning can never mutate a third-party site through a form post fired by script.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from app.core.logging import get_logger
from app.scanner.url_guard import (
    ALLOWED_SCHEMES,
    classify_address,
    coerce_ip_literal,
    normalise_host,
    resolve_addresses,
)

logger = get_logger(__name__)

#: Schemes a page may load without leaving the machine.
INERT_SCHEMES = frozenset({"data", "blob", "about", "chrome-extension"})
ALLOWED_METHODS = frozenset({"GET", "HEAD"})
RESOLUTION_CACHE_TTL_S = 60.0


@dataclass(slots=True)
class NetworkStats:
    allowed: int = 0
    blocked: int = 0
    blocked_hosts: set[str] = field(default_factory=set)

    @property
    def summary(self) -> dict[str, object]:
        return {
            "allowed": self.allowed,
            "blocked": self.blocked,
            "blocked_hosts": sorted(self.blocked_hosts),
        }


class NetworkGuard:
    """Route handler enforcing the SSRF decision on every request of one page."""

    def __init__(self) -> None:
        self.stats = NetworkStats()
        self._cache: dict[str, tuple[float, str | None]] = {}

    async def _check_host(self, host: str, port: int) -> str | None:
        """Return a block reason, or ``None`` when the host is public."""
        cached = self._cache.get(host)
        now = time.monotonic()
        if cached is not None and now - cached[0] < RESOLUTION_CACHE_TTL_S:
            return cached[1]

        literal = coerce_ip_literal(host)
        if literal is not None:
            reason = classify_address(literal)
            self._cache[host] = (now, reason)
            return reason

        try:
            addresses = await resolve_addresses(host, port)
        except Exception:  # noqa: BLE001 - any resolution failure is a refusal
            self._cache[host] = (now, "unresolvable host")
            return "unresolvable host"

        reason: str | None = None
        for address in addresses:
            blocked = classify_address(address)
            if blocked is not None:
                reason = f"{blocked} ({address})"
                break
        self._cache[host] = (now, reason)
        return reason

    async def install(self, page) -> NetworkStats:  # type: ignore[no-untyped-def]
        async def handler(route, request) -> None:  # type: ignore[no-untyped-def]
            try:
                url = request.url
                scheme = url.split(":", 1)[0].lower()

                if scheme in INERT_SCHEMES:
                    self.stats.allowed += 1
                    await route.continue_()
                    return

                if scheme not in ALLOWED_SCHEMES:
                    await self._block(route, f"scheme {scheme!r} is not allowed")
                    return

                if request.method.upper() not in ALLOWED_METHODS:
                    await self._block(route, f"method {request.method} is not allowed")
                    return

                from urllib.parse import urlsplit

                parts = urlsplit(url)
                if not parts.hostname:
                    await self._block(route, "request has no host")
                    return

                host = normalise_host(parts.hostname)
                port = parts.port or (443 if scheme == "https" else 80)
                reason = await self._check_host(host, port)
                if reason is not None:
                    await self._block(route, f"{host} resolves to a {reason}")
                    return

                self.stats.allowed += 1
                await route.continue_()
            except Exception:  # noqa: BLE001 - a broken handler must fail closed
                self.stats.blocked += 1
                try:
                    await route.abort("failed")
                except Exception:  # noqa: BLE001
                    pass

        await page.route("**/*", handler)
        return self.stats

    async def _block(self, route, reason: str) -> None:  # type: ignore[no-untyped-def]
        self.stats.blocked += 1
        self.stats.blocked_hosts.add(reason[:120])
        logger.info("request_blocked", extra={"event": "ssrf.request_blocked"})
        await route.abort("blockedbyclient")

    async def verify_final_url(self, url: str) -> None:
        """Gate 4: re-check the URL the browser actually ended on."""
        from urllib.parse import urlsplit

        from app.core.errors import AppError, ErrorCode

        parts = urlsplit(url)
        if parts.scheme.lower() not in ALLOWED_SCHEMES or not parts.hostname:
            raise AppError(
                ErrorCode.SSRF_BLOCKED,
                "The page ended on a URL that is not allowed.",
                status_code=403,
                details={"url": url},
            )
        host = normalise_host(parts.hostname)
        port = parts.port or (443 if parts.scheme.lower() == "https" else 80)
        reason = await self._check_host(host, port)
        if reason is not None:
            raise AppError(
                ErrorCode.SSRF_BLOCKED,
                f"The page redirected to {host!r}, which resolves to a {reason}.",
                status_code=403,
                details={"url": url, "reason": reason},
            )


async def block_everything(page) -> NetworkStats:  # type: ignore[no-untyped-def]
    """Demo and sandbox mode: no request leaves the process at all."""
    stats = NetworkStats()

    async def handler(route, request) -> None:  # type: ignore[no-untyped-def]
        scheme = request.url.split(":", 1)[0].lower()
        if scheme in INERT_SCHEMES:
            stats.allowed += 1
            await route.continue_()
            return
        stats.blocked += 1
        await route.abort("blockedbyclient")

    await page.route("**/*", handler)
    return stats


__all__ = ["ALLOWED_METHODS", "INERT_SCHEMES", "NetworkGuard", "NetworkStats", "block_everything"]
