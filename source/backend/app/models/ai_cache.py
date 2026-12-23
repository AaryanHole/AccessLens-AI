"""AI response cache, keyed by a hash of provider, model, kind and prompt."""

from __future__ import annotations

from sqlalchemy import Integer, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utc_now


class AICache(Base):
    __tablename__ = "ai_cache"

    key: Mapped[str] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(nullable=False)
    model: Mapped[str | None] = mapped_column()
    kind: Mapped[str] = mapped_column(nullable=False)
    response_json: Mapped[str] = mapped_column(nullable=False)
    hits: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    created_at: Mapped[str] = mapped_column(nullable=False, default=utc_now)
