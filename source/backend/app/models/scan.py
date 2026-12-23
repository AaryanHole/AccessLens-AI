"""Scan, captured page and progress-event models."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Index, Integer, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, new_id, utc_now

if TYPE_CHECKING:
    from app.models.issue import Issue
    from app.models.scan import ScanEvent


class Scan(Base):
    __tablename__ = "scans"
    __table_args__ = (
        Index("idx_scans_created", "created_at"),
        Index("idx_scans_status", "status"),
        Index("idx_scans_final", "final_url"),
    )

    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    status: Mapped[str] = mapped_column(nullable=False, default="queued")
    target_type: Mapped[str] = mapped_column(nullable=False, default="url")
    target_input: Mapped[str] = mapped_column(nullable=False)
    requested_url: Mapped[str | None] = mapped_column()
    final_url: Mapped[str | None] = mapped_column()
    demo_slug: Mapped[str | None] = mapped_column()
    page_title: Mapped[str | None] = mapped_column()
    http_status: Mapped[int | None] = mapped_column(Integer)
    wcag_level: Mapped[str] = mapped_column(nullable=False, default="AA")
    ruleset: Mapped[str] = mapped_column(
        nullable=False, default="wcag2a,wcag2aa,wcag21a,wcag21aa"
    )
    viewport_json: Mapped[str] = mapped_column(nullable=False, default='{"width":1280,"height":800}')
    axe_version: Mapped[str | None] = mapped_column()
    app_version: Mapped[str | None] = mapped_column()
    score: Mapped[int | None] = mapped_column(Integer)
    total_issues: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    count_critical: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    count_serious: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    count_moderate: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    count_minor: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))
    stage: Mapped[str | None] = mapped_column()
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    error_code: Mapped[str | None] = mapped_column()
    error_message: Mapped[str | None] = mapped_column()
    started_at: Mapped[str | None] = mapped_column()
    finished_at: Mapped[str | None] = mapped_column()
    created_at: Mapped[str] = mapped_column(nullable=False, default=utc_now)
    updated_at: Mapped[str] = mapped_column(nullable=False, default=utc_now, onupdate=utc_now)

    pages: Mapped[list[ScanPage]] = relationship(
        back_populates="scan", cascade="all, delete-orphan", passive_deletes=True
    )
    events: Mapped[list[ScanEvent]] = relationship(
        back_populates="scan", cascade="all, delete-orphan", passive_deletes=True
    )
    issues: Mapped[list[Issue]] = relationship(
        back_populates="scan", cascade="all, delete-orphan", passive_deletes=True
    )


class ScanPage(Base):
    __tablename__ = "scan_pages"
    __table_args__ = (Index("idx_pages_scan", "scan_id"),)

    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    scan_id: Mapped[str] = mapped_column(
        ForeignKey("scans.id", ondelete="CASCADE"), nullable=False
    )
    url: Mapped[str] = mapped_column(nullable=False)
    final_url: Mapped[str | None] = mapped_column()
    depth: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    http_status: Mapped[int | None] = mapped_column(Integer)
    title: Mapped[str | None] = mapped_column()
    load_ms: Mapped[int | None] = mapped_column(Integer)
    screenshot_path: Mapped[str | None] = mapped_column()
    document_path: Mapped[str | None] = mapped_column()
    document_bytes: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[str] = mapped_column(nullable=False, default=utc_now)

    scan: Mapped[Scan] = relationship(back_populates="pages")
    issues: Mapped[list[Issue]] = relationship(
        back_populates="page", cascade="all, delete-orphan", passive_deletes=True
    )


class ScanEvent(Base):
    __tablename__ = "scan_events"
    __table_args__ = (Index("idx_events_scan", "scan_id", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scan_id: Mapped[str] = mapped_column(
        ForeignKey("scans.id", ondelete="CASCADE"), nullable=False
    )
    ts: Mapped[str] = mapped_column(nullable=False, default=utc_now)
    level: Mapped[str] = mapped_column(nullable=False, default="info")
    stage: Mapped[str | None] = mapped_column()
    message: Mapped[str] = mapped_column(nullable=False)

    scan: Mapped[Scan] = relationship(back_populates="events")
