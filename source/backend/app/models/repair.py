"""Repair suggestions and their sandboxed verification runs."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Index, Integer, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, new_id, utc_now

if TYPE_CHECKING:
    from app.models.issue import Issue


class Repair(Base):
    __tablename__ = "repairs"
    __table_args__ = (Index("idx_repairs_issue", "issue_id", "created_at"),)

    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    issue_id: Mapped[str] = mapped_column(
        ForeignKey("issues.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(nullable=False, default="null")
    model: Mapped[str | None] = mapped_column()
    prompt_hash: Mapped[str] = mapped_column(nullable=False)
    patch_kind: Mapped[str] = mapped_column(nullable=False, default="markup")
    language: Mapped[str] = mapped_column(nullable=False, default="html")
    code_before: Mapped[str | None] = mapped_column()
    code_after: Mapped[str] = mapped_column(nullable=False)
    diff: Mapped[str | None] = mapped_column()
    rationale: Mapped[str | None] = mapped_column()
    caveats: Mapped[str | None] = mapped_column()
    wcag_refs: Mapped[str | None] = mapped_column()
    status: Mapped[str] = mapped_column(nullable=False, default="suggested")
    created_at: Mapped[str] = mapped_column(nullable=False, default=utc_now)

    issue: Mapped[Issue] = relationship(back_populates="repairs")
    verifications: Mapped[list[Verification]] = relationship(
        back_populates="repair", cascade="all, delete-orphan", passive_deletes=True
    )


class Verification(Base):
    __tablename__ = "verifications"
    __table_args__ = (Index("idx_verif_repair", "repair_id", "created_at"),)

    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    repair_id: Mapped[str] = mapped_column(
        ForeignKey("repairs.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(nullable=False)
    rule_id: Mapped[str] = mapped_column(nullable=False)
    violations_before: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    violations_after: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    new_violations: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    nodes_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    nodes_resolved: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    evidence_json: Mapped[str | None] = mapped_column()
    notes: Mapped[str | None] = mapped_column()
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[str] = mapped_column(nullable=False, default=utc_now)

    repair: Mapped[Repair] = relationship(back_populates="verifications")
