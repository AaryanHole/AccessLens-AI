"""Schemas for manual review records."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ManualReviewCreate(BaseModel):
    """Create a new manual review record."""

    issue_id: str
    scan_id: str
    repair_id: str | None = None
    rule_id: str
    category: str = "refused"
    refusal_reason: str
    missing_evidence: list[str] = Field(default_factory=list)
    affected_elements: list[str] = Field(default_factory=list)
    recommended_action: str = ""
    verification_requirements: list[str] = Field(default_factory=list)


class ManualReviewUpdate(BaseModel):
    """Update an existing manual review record."""

    status: str | None = None
    review_notes: str | None = None
    reviewer_id: str | None = None
    resolution: str | None = None
    closed_reason: str | None = None


class ManualReviewHistoryEntry(BaseModel):
    """A single history entry for a manual review."""

    id: str
    from_status: str | None
    to_status: str
    action: str
    actor_id: str | None
    note: str | None
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class ManualReviewRead(BaseModel):
    """A full manual review record with history."""

    id: str
    issue_id: str
    scan_id: str
    repair_id: str | None
    rule_id: str
    status: str
    category: str
    refusal_reason: str
    missing_evidence: list[str]
    affected_elements: list[str]
    recommended_action: str
    verification_requirements: list[str]
    review_notes: str | None
    reviewer_id: str | None
    resolution: str | None
    resolved_at: str | None
    closed_reason: str | None
    created_at: str
    updated_at: str
    history: list[ManualReviewHistoryEntry] = Field(default_factory=list)

    @classmethod
    def from_model(cls, model: "ManualReview") -> "ManualReviewRead":
        """Convert a ManualReview model to a read schema.

        Note: history is not loaded by default to avoid async issues.
        Callers that need history should use get_by_id with load_history=True.
        """
        return cls(
            id=model.id,
            issue_id=model.issue_id,
            scan_id=model.scan_id,
            repair_id=model.repair_id,
            rule_id=model.rule_id,
            status=model.status,
            category=model.category,
            refusal_reason=model.refusal_reason,
            missing_evidence=_json_list(model.missing_evidence_json),
            affected_elements=_json_list(model.affected_elements_json),
            recommended_action=model.recommended_action,
            verification_requirements=_json_list(
                model.verification_requirements_json
            ),
            review_notes=model.review_notes,
            reviewer_id=model.reviewer_id,
            resolution=model.resolution,
            resolved_at=model.resolved_at,
            closed_reason=model.closed_reason,
            created_at=model.created_at,
            updated_at=model.updated_at,
            history=[],
        )


def _json_list(value: str) -> list[str]:
    """Parse a JSON list string, returning empty list on failure."""
    import json

    if not value:
        return []
    try:
        result = json.loads(value)
        return result if isinstance(result, list) else []
    except (json.JSONDecodeError, TypeError):
        return []


def _json_dict(value: str) -> dict[str, Any]:
    """Parse a JSON dict string, returning empty dict on failure."""
    import json

    if not value:
        return {}
    try:
        result = json.loads(value)
        return result if isinstance(result, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


class ManualReviewListRead(BaseModel):
    """Paginated list of manual review records."""

    items: list[ManualReviewRead]
    total: int
    page: int
    page_size: int
    has_more: bool
