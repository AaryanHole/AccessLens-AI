"""Shared fixtures: isolated settings, temp SQLite file, app client without Chromium, database session."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from typing import AsyncGenerator

from app.core.config import Settings
from app.db.session import build_engine, build_session_factory
from app.db.init_db import init_db
from app.main import create_app
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, AsyncSession


def build_settings(tmp_path, **overrides) -> Settings:  # type: ignore[no-untyped-def]
    database = (tmp_path / "accesslens-test.db").as_posix()
    values: dict = {
        "_env_file": None,
        "env": "test",
        "database_url": f"sqlite+aiosqlite:///{database}",
        "evidence_dir": tmp_path / "evidence",
        # Tests never serve a real build; SPA tests pass their own dist folder.
        "frontend_dist": tmp_path / "frontend-dist",
        "browser_enabled": False,
        "log_level": "WARNING",
    }
    values.update(overrides)
    return Settings(**values)


@pytest.fixture
def settings(tmp_path) -> Settings:  # type: ignore[no-untyped-def]
    return build_settings(tmp_path)


@pytest.fixture
def client(settings: Settings):
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
async def engine(settings: Settings) -> AsyncGenerator[AsyncEngine, None]:
    """Create an async engine for the test database."""
    engine = build_engine(settings.database_url)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture
async def session_factory(engine: AsyncEngine) -> AsyncGenerator[async_sessionmaker[AsyncSession], None]:
    """Create a session factory for the test database."""
    factory = build_session_factory(engine)
    yield factory


@pytest.fixture
async def session(session_with_schema) -> AsyncSession:
    """Create a database session for tests."""
    async with session_with_schema as s:
        yield s


@pytest.fixture
async def init_database(engine: AsyncEngine, session_factory: async_sessionmaker[AsyncSession]):
    """Initialize the database schema before tests."""
    await init_db(engine, session_factory)
    yield


@pytest.fixture
async def session_with_schema(init_database, session_factory) -> AsyncSession:
    """Create a database session with schema initialized."""
    async with session_factory() as s:
        yield s
