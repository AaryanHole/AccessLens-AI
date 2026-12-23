"""Manual review records for refused, ambiguous and insufficient-evidence repairs.

A manual review record is created when a repair is refused or when confidence
is lowered to manual review. It captures the finding context, the refusal reason,
the missing evidence, the affected elements, the recommended human actions, the
verification requirements, and the review history.

Records are append-only for history; status transitions are validated.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from sqlalchemy import ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, new_id, utc_now

#: Allowed status values
STATUS_PENDING = "pending"
STATUS_IN_PROGRESS = "in_progress"
STATUS_AWAITING_EVIDENCE = "awaiting_evidence"
STATUS_RESOLVED = "resolved"
STATUS_CLOSED = "closed"

VALID_TRANSITIONS: dict[str, set[str]] = {
    STATUS_PENDING: {STATUS_IN_PROGRESS, STATUS_CLOSED},
    STATUS_IN_PROGRESS: {
        STATUS_PENDING,
        STATUS_AWAITING_EVIDENCE,
        STATUS_RESOLVED,
        STATUS_CLOSED,
    },
    STATUS_AWAITING_EVIDENCE: {STATUS_IN_PROGRESS, STATUS_CLOSED},
    STATUS_RESOLVED: {STATUS_CLOSED},
    STATUS_CLOSED: set(),  # Terminal state
}


class ManualReview(Base):
    """A persistent manual-review record for a refused or ambiguous repair."""

    __tablename__ = "manual_reviews"
    __table_args__ = (
        Index("idx_mr_issue", "issue_id"),
        Index("idx_mr_scan", "scan_id"),
        Index("idx_mr_repair", "repair_id"),
        Index("idx_mr_status", "status"),
        Index("idx_mr_created", "created_at"),
    )

    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    issue_id: Mapped[str] = mapped_column(
        ForeignKey("issues.id", ondelete="CASCADE"), nullable=False
    )
    scan_id: Mapped[str] = mapped_column(
        ForeignKey("scans.id", ondelete="CASCADE"), nullable=False
    )
    repair_id: Mapped[str | None] = mapped_column(
        ForeignKey("repairs.id", ondelete="SET NULL"), nullable=True
    )
    rule_id: Mapped[str] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(
        nullable=False, default=STATUS_PENDING, server_default=STATUS_PENDING
    )
    category: Mapped[str] = mapped_column(
        nullable=False, default="refused", server_default="refused"
    )
    refusal_reason: Mapped[str] = mapped_column(nullable=False)
    missing_evidence_json: Mapped[str] = mapped_column(
        Text, nullable=False, default="[]"
    )
    affected_elements_json: Mapped[str] = mapped_column(
        Text, nullable=False, default="[]"
    )
    recommended_action: Mapped[str] = mapped_column(nullable=False)
    verification_requirements_json: Mapped[str] = mapped_column(
        Text, nullable=False, default="[]"
    )
    review_notes: Mapped[str | None] = mapped_column()
    reviewer_id: Mapped[str | None] = mapped_column()
    resolution: Mapped[str | None] = mapped_column()
    resolved_at: Mapped[str | None] = mapped_column()
    closed_reason: Mapped[str | None] = mapped_column()
    created_at: Mapped[str] = mapped_column(nullable=False, default=utc_now)
    updated_at: Mapped[str] = mapped_column(
        nullable=False, default=utc_now, onupdate=utc_now
    )

    # Relationship to history - defined as a simple list for loading
    history: Mapped[list[ManualReviewHistory]] = relationship(
        backref="manual_review",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ManualReviewHistory.created_at",
    )


class ManualReviewHistory(Base):
    """Append-only audit history for a manual review record."""

    __tablename__ = "manual_review_history"
    __table_args__ = (Index("idx_mrh_review", "manual_review_id"),)

    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    manual_review_id: Mapped[str] = mapped_column(
        ForeignKey("manual_reviews.id", ondelete="CASCADE"), nullable=False
    )
    from_status: Mapped[str | None] = mapped_column()
    to_status: Mapped[str] = mapped_column(nullable=False)
    action: Mapped[str] = mapped_column(nullable=False)
    actor_id: Mapped[str | None] = mapped_column()
    note: Mapped[str | None] = mapped_column()
    details_json: Mapped[str] = mapped_column(
        Text, nullable=False, default="{}"
    )
    created_at: Mapped[str] = mapped_column(nullable=False, default=utc_now)
