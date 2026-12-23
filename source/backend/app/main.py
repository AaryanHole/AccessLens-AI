"""Application factory.

Run locally with:
    backend/.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir backend --reload
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.router import api_router
from app.core.config import API_PREFIX, APP_NAME, Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.lifespan import create_lifespan
from app.core.logging import configure_logging, get_logger
from app.core.middleware import (
    BearerAuthMiddleware,
    RequestContextMiddleware,
    SecurityHeadersMiddleware,
)
from app.core.spa import register_frontend

logger = get_logger(__name__)

DESCRIPTION = (
    "AccessLens AI detects, explains and helps repair accessibility issues in web pages. "
    "Automated checks cover part of WCAG 2.1 A/AA and do not prove conformance. "
    "The AccessLens Health Score is an internal indicator, not a certification."
)


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings or get_settings()
    configure_logging(resolved.log_level)

    app = FastAPI(
        title=f"{APP_NAME} API",
        version=__version__,
        description=DESCRIPTION,
        lifespan=create_lifespan(resolved),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url=f"{API_PREFIX}/openapi.json",
        contact={"name": "AccessLens AI", "url": "http://127.0.0.1:5173"},
        license_info={"name": "MIT"},
    )
    app.state.settings = resolved

    # Order matters: the last middleware added runs first.
    if resolved.bearer_token:
        app.add_middleware(BearerAuthMiddleware, token=resolved.bearer_token)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
        expose_headers=["X-Request-ID", "X-Response-Time-Ms"],
        max_age=600,
    )
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)

    register_exception_handlers(app)
    app.include_router(api_router)
    # Registered last so /docs, /redoc and /api/v1 keep precedence. The built
    # SPA, when present, is served from the same origin with the same headers.
    register_frontend(app, resolved.frontend_dist)

    logger.info("app_configured", extra={"event": "app.configured"})
    return app


app = create_app()
