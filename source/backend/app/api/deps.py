"""Typed access to application-scoped resources (settings, engine, browser, runner)."""

from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.scanner.browser import BrowserManager
from app.services.scan_runner import ScanRunner


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_engine(request: Request) -> AsyncEngine:
    return request.app.state.engine


def get_session_factory(request: Request) -> async_sessionmaker[AsyncSession]:
    return request.app.state.session_factory


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    factory: async_sessionmaker[AsyncSession] = request.app.state.session_factory
    async with factory() as session:
        yield session


def get_browser(request: Request) -> BrowserManager:
    return request.app.state.browser


def get_runner(request: Request) -> ScanRunner:
    return request.app.state.runner


__all__ = [
    "get_app_settings",
    "get_browser",
    "get_engine",
    "get_runner",
    "get_session",
    "get_session_factory",
]
