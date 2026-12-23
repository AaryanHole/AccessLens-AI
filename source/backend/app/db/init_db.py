"""Idempotent schema creation and the ``meta`` bookkeeping rows."""

from __future__ import annotations

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import AXE_VERSION, SCORING_VERSION, APP_VERSION
from app.models import Base
from app.models.meta import Meta

SCHEMA_VERSION = "2"


async def init_db(engine: AsyncEngine, session_factory: async_sessionmaker[AsyncSession]) -> None:
    """Create all tables if missing (now includes manual_reviews and manual_review_history) and record schema metadata.

    Safe to run on every boot: ``create_all`` only issues ``CREATE`` for absent
    tables, and the meta inserts are ``INSERT OR IGNORE``.
    """
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async with session_factory() as session:
        existing = set((await session.scalars(select(Meta.key))).all())
        defaults = {
            "schema_version": SCHEMA_VERSION,
            "axe_version": AXE_VERSION,
            "scoring_version": SCORING_VERSION,
            "app_version": APP_VERSION,
        }
        for key, value in defaults.items():
            if key not in existing:
                session.add(Meta(key=key, value=value))
        await session.commit()


async def reconcile_orphan_scans(session_factory: async_sessionmaker[AsyncSession]) -> int:
    """Mark scans interrupted by a crash as failed, so the UI never spins forever."""
    async with session_factory() as session:
        result = await session.execute(
            text(
                "UPDATE scans SET status = 'failed', error_code = 'APP_RESTARTED', "
                "error_message = 'The server restarted before this scan finished.' "
                "WHERE status IN ('queued', 'running')"
            )
        )
        await session.commit()
        return int(result.rowcount or 0)
