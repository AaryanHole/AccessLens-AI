"""The single aggregate router. Every endpoint lives under ``/api/v1``."""

from __future__ import annotations

from fastapi import APIRouter

from app.core.config import API_PREFIX
from app.api.routes import analytics, demos, health, issues, manual_reviews, repairs, scans

api_router = APIRouter(prefix=API_PREFIX)
api_router.include_router(health.router)
api_router.include_router(scans.router)
api_router.include_router(issues.router)
api_router.include_router(repairs.router)
api_router.include_router(manual_reviews.router)
api_router.include_router(analytics.router)
api_router.include_router(demos.router)

__all__ = ["api_router"]
