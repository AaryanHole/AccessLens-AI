"""Issue and issue-node models (axe results aggregated per rule, one row per node)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Index, Integer, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, new_id, utc_now

if TYPE_CHECKING:
    from app.models.knowledge import Explanation
    from app.models.repair import Repair
    from app.models.scan import Scan, ScanPage


class Issue(Base):
    __tablename__ = "issues"
    __table_args__ = (
        Index("idx_issues_scan", "scan_id", "impact"),
        Index("idx_issues_rule", "rule_id"),
        Index("idx_issues_fp", "fingerprint"),
        Index("idx_issues_page", "page_id"),
    )

    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    scan_id: Mapped[str] = mapped_column(
        ForeignKey("scans.id", ondelete="CASCADE"), nullable=False
    )
    page_id: Mapped[str] = mapped_column(
        ForeignKey("scan_pages.id", ondelete="CASCADE"), nullable=False
    )
    rule_id: Mapped[str] = mapped_column(nullable=False)
    impact: Mapped[str] = mapped_column(nullable=False)
    principle: Mapped[str | None] = mapped_column()
    title: Mapped[str] = mapped_column(nullable=False)
    description: Mapped[str | None] = mapped_column()
    help_url: Mapped[str | None] = mapped_column()
    wcag_tags: Mapped[str | None] = mapped_column()
    node_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))
    health_cost: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    fingerprint: Mapped[str] = mapped_column(nullable=False)
    created_at: Mapped[str] = mapped_column(nullable=False, default=utc_now)

    scan: Mapped[Scan] = relationship(back_populates="issues")
    page: Mapped[ScanPage] = relationship(back_populates="issues")
    nodes: Mapped[list[IssueNode]] = relationship(
        back_populates="issue", cascade="all, delete-orphan", passive_deletes=True
    )
    explanation: Mapped[Explanation | None] = relationship(
        back_populates="issue", cascade="all, delete-orphan", passive_deletes=True, uselist=False
    )
    repairs: Mapped[list[Repair]] = relationship(
        back_populates="issue", cascade="all, delete-orphan", passive_deletes=True
    )


class IssueNode(Base):
    __tablename__ = "issue_nodes"
    __table_args__ = (Index("idx_nodes_issue", "issue_id", "ordinal"),)

    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    issue_id: Mapped[str] = mapped_column(
        ForeignKey("issues.id", ondelete="CASCADE"), nullable=False
    )
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    target_selectors: Mapped[str] = mapped_column(nullable=False)
    xpath: Mapped[str | None] = mapped_column()
    html_snippet: Mapped[str | None] = mapped_column()
    failure_summary: Mapped[str | None] = mapped_column()
    bbox: Mapped[str | None] = mapped_column()
    screenshot_path: Mapped[str | None] = mapped_column()
    is_hidden: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    created_at: Mapped[str] = mapped_column(nullable=False, default=utc_now)

    issue: Mapped[Issue] = relationship(back_populates="nodes")
