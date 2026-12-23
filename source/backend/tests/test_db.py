"""Schema contract: ten tables, their indexes, FK cascades and restart reconciliation."""

from __future__ import annotations

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.db.init_db import SCHEMA_VERSION, init_db, reconcile_orphan_scans
from app.db.session import build_engine, build_session_factory
from app.models import Issue, Meta, Scan, ScanPage

EXPECTED_TABLES = {
    "meta",
    "scans",
    "scan_pages",
    "scan_events",
    "issues",
    "issue_nodes",
    "explanations",
    "repairs",
    "verifications",
    "ai_cache",
    "manual_reviews",
    "manual_review_history",
}

EXPECTED_INDEXES = {
    "idx_scans_created",
    "idx_scans_status",
    "idx_scans_final",
    "idx_pages_scan",
    "idx_events_scan",
    "idx_issues_scan",
    "idx_issues_rule",
    "idx_issues_fp",
    "idx_issues_page",
    "idx_nodes_issue",
    "idx_repairs_issue",
    "idx_verif_repair",
    "idx_mr_issue",
    "idx_mr_scan",
    "idx_mr_repair",
    "idx_mr_status",
    "idx_mr_created",
    "idx_mrh_review",
}


async def _prepare(settings: Settings):  # type: ignore[no-untyped-def]
    engine = build_engine(settings.database_url)
    factory = build_session_factory(engine)
    await init_db(engine, factory)
    return engine, factory


async def test_schema_has_expected_tables(settings: Settings) -> None:
    engine, _ = await _prepare(settings)
    async with engine.connect() as connection:
        names = set(
            (
                await connection.execute(
                    text(
                        "SELECT name FROM sqlite_master "
                        "WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                    )
                )
            )
            .scalars()
            .all()
        )
    assert names == EXPECTED_TABLES
    assert len(names) == len(EXPECTED_TABLES)
    await engine.dispose()


async def test_declared_indexes_exist(settings: Settings) -> None:
    engine, _ = await _prepare(settings)
    async with engine.connect() as connection:
        indexes = set(
            (
                await connection.execute(
                    text("SELECT name FROM sqlite_master WHERE type='index'")
                )
            )
            .scalars()
            .all()
        )
    assert EXPECTED_INDEXES <= indexes
    await engine.dispose()


async def test_init_db_is_idempotent_and_records_schema_version(settings: Settings) -> None:
    engine, factory = await _prepare(settings)
    await init_db(engine, factory)  # second run must not fail

    async with factory() as session:
        version = await session.scalar(select(Meta.value).where(Meta.key == "schema_version"))
    assert version == SCHEMA_VERSION
    await engine.dispose()


async def test_foreign_keys_are_enforced_and_cascade(settings: Settings) -> None:
    engine, factory = await _prepare(settings)
    await _insert_scan_with_child(factory, scan_id="scan-cascade", page_id="page-cascade", issue_id="issue-cascade")

    async with factory() as session:
        assert await session.scalar(text("PRAGMA foreign_keys")) == 1

        await session.execute(delete(Scan).where(Scan.id == "scan-cascade"))
        await session.commit()

        pages = await session.scalar(select(func.count()).select_from(ScanPage))
        issues = await session.scalar(select(func.count()).select_from(Issue))
    assert pages == 0
    assert issues == 0
    await engine.dispose()


async def test_reconcile_marks_interrupted_scans_failed(settings: Settings) -> None:
    engine, factory = await _prepare(settings)
    await _insert_scan_with_child(factory, scan_id="scan-orphan", page_id="page-orphan", issue_id="issue-orphan")

    reconciled = await reconcile_orphan_scans(factory)
    assert reconciled == 1

    async with factory() as session:
        scan = await session.get(Scan, "scan-orphan")
        assert scan is not None
        assert scan.status == "failed"
        assert scan.error_code == "APP_RESTARTED"
    await engine.dispose()


async def _insert_scan_with_child(
    factory: async_sessionmaker[AsyncSession],
    *,
    scan_id: str,
    page_id: str,
    issue_id: str,
) -> None:
    async with factory() as session:
        session.add(
            Scan(
                id=scan_id,
                status="running",
                target_type="url",
                target_input="https://example.com/",
                requested_url="https://example.com/",
            )
        )
        session.add(
            ScanPage(id=page_id, scan_id=scan_id, url="https://example.com/")
        )
        session.add(
            Issue(
                id=issue_id,
                scan_id=scan_id,
                page_id=page_id,
                rule_id="color-contrast",
                impact="serious",
                title="Elements must meet minimum color contrast ratio thresholds",
                fingerprint="sha1:color-contrast|#hero",
            )
        )
        await session.commit()


@pytest.mark.parametrize("table", sorted(EXPECTED_TABLES))
def test_every_expected_table_is_registered(table: str) -> None:
    from app.models import Base

    assert table in Base.metadata.tables
