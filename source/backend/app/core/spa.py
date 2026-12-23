"""Serve the compiled frontend from FastAPI (single-process production mode).

In development the Vite dev server serves the SPA and proxies ``/api``. For a
production build, ``npm run build`` writes ``frontend/dist``; when that folder
exists this module registers a catch-all route that serves its files and falls
back to ``index.html`` for client-side routes. Every response still passes
through :class:`app.core.middleware.SecurityHeadersMiddleware`, so the actual
production server sends the same hardening headers as the API.

API paths are never rewritten to the SPA: an unknown ``/api/...`` URL keeps the
JSON error envelope. Hashed files under ``assets/`` are cached as immutable;
``index.html`` is revalidated so a new build is picked up at once.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse

from app.core.errors import AppError, ErrorCode
from app.core.logging import get_logger

logger = get_logger(__name__)

_IMMUTABLE_CACHE = "public, max-age=31536000, immutable"
_REVALIDATE = "no-cache"

#: Explicit types, because Windows registries sometimes map ``.js`` to
#: ``text/plain`` and ``X-Content-Type-Options: nosniff`` would then block it.
_MEDIA_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".map": "application/json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".txt": "text/plain; charset=utf-8",
}


def register_frontend(app: FastAPI, dist_dir: Path) -> bool:
    """Register the SPA route when ``dist_dir`` holds a built ``index.html``."""
    index = dist_dir / "index.html"
    if not dist_dir.is_dir() or not index.is_file():
        logger.info(
            "frontend_not_served",
            extra={"event": "frontend.static", "reason": "dist_missing"},
        )
        return False

    root = dist_dir.resolve()

    def safe_file(relative: str) -> Path | None:
        candidate = (root / relative).resolve()
        if root not in candidate.parents or not candidate.is_file():
            return None
        return candidate

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_frontend(full_path: str, request: Request) -> Response:
        path = request.url.path
        if path == "/api" or path.startswith("/api/"):
            raise AppError(
                ErrorCode.NOT_FOUND,
                "That endpoint does not exist.",
                status_code=404,
            )

        if full_path:
            file = safe_file(full_path)
            if file is not None:
                cache = _IMMUTABLE_CACHE if full_path.startswith("assets/") else _REVALIDATE
                return FileResponse(
                    file,
                    media_type=_MEDIA_TYPES.get(file.suffix.lower()),
                    headers={"Cache-Control": cache},
                )
            # A missing file with an extension is never a client-side route.
            if Path(full_path).suffix:
                raise AppError(ErrorCode.NOT_FOUND, "That file does not exist.", status_code=404)

        return FileResponse(
            index,
            media_type="text/html; charset=utf-8",
            headers={"Cache-Control": _REVALIDATE},
        )

    logger.info("frontend_served", extra={"event": "frontend.static"})
    return True


__all__ = ["register_frontend"]
