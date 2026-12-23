"""Explanation and issue-detail payloads (Phase 3: UNDERSTAND)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.repair import RepairRead
from app.schemas.scan import IssueRead

ExplainProvider = Literal["null", "gemini"]


class ExplainOptions(BaseModel):
    """Body of ``POST /issues/{id}/explain``. Both fields are optional."""

    provider: ExplainProvider | None = None
    force: bool = False


class ExplanationRead(BaseModel):
    id: str
    issue_id: str
    provider: str
    model: str | None = None
    summary: str
    who_affected: str | None = None
    what_happens: str | None = None
    why_matters: str | None = None
    manual_test: str | None = None
    latency_ms: int | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    created_at: str
    #: True when no provider call was made for this response (stored or cached).
    cached: bool = False


class IssueScanContext(BaseModel):
    """The scan facts the issue page needs, so one request fills the screen."""

    id: str
    target_type: Literal["url", "demo"]
    target_input: str
    page_title: str | None = None
    final_url: str | None = None
    score: int | None = None
    wcag_level: str


class IssueDetailRead(IssueRead):
    scan: IssueScanContext
    explanation: ExplanationRead | None = None
    repairs: list[RepairRead] = Field(default_factory=list)


__all__ = [
    "ExplainOptions",
    "ExplainProvider",
    "ExplanationRead",
    "IssueDetailRead",
    "IssueScanContext",
]
