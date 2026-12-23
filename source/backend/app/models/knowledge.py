"""Cached, provider-attributed explanations (one per issue)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, new_id, utc_now

if TYPE_CHECKING:
    from app.models.issue import Issue


class Explanation(Base):
    __tablename__ = "explanations"

    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    issue_id: Mapped[str] = mapped_column(
        ForeignKey("issues.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    provider: Mapped[str] = mapped_column(nullable=False, default="null")
    model: Mapped[str | None] = mapped_column()
    prompt_hash: Mapped[str] = mapped_column(nullable=False)
    summary: Mapped[str] = mapped_column(nullable=False)
    who_affected: Mapped[str | None] = mapped_column()
    what_happens: Mapped[str | None] = mapped_column()
    why_matters: Mapped[str | None] = mapped_column()
    manual_test: Mapped[str | None] = mapped_column()
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    tokens_in: Mapped[int | None] = mapped_column(Integer)
    tokens_out: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[str] = mapped_column(nullable=False, default=utc_now)

    issue: Mapped[Issue] = relationship(back_populates="explanation")
