"""Analytics payloads: overview, trend points and rule frequency."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class SeverityCounts(BaseModel):
    critical: int = 0
    serious: int = 0
    moderate: int = 0
    minor: int = 0


class TopRuleRead(BaseModel):
    rule_id: str
    title: str
    count: int = Field(ge=0)
    nodes: int = Field(ge=0)
    impact: str | None = None
    principle: str | None = None
    trend: Literal["up", "down", "flat"] | None = None


class TopPrincipleRead(BaseModel):
    principle: str
    count: int = Field(ge=0)


class OverviewRead(BaseModel):
    days: int = Field(ge=1)
    scans: int = Field(ge=0)
    completed: int = Field(ge=0)
    failed: int = Field(ge=0)
    avg_score: float | None = None
    score_delta: float | None = None
    resolved_issues: int = Field(ge=0, default=0)
    issues_by_severity: SeverityCounts
    top_rules: list[TopRuleRead] = Field(default_factory=list)
    top_principles: list[TopPrincipleRead] = Field(default_factory=list)
    ai_calls_saved: int = Field(ge=0, default=0)
    pending_manual_reviews: int = Field(ge=0, default=0)
    open_critical_serious: int = Field(ge=0, default=0)
    verified_repair_rate: float | None = None


class TrendPoint(BaseModel):
    date: str
    target: str | None = None
    score: float | None = None
    issues: int = Field(ge=0, default=0)
    scans: int = Field(ge=0, default=0)


class ActionReviewItem(BaseModel):
    id: str
    issue_id: str
    scan_id: str
    repair_id: str | None = None
    rule_id: str
    status: str
    category: str
    refusal_reason: str
    created_at: str


class ActionVerificationItem(BaseModel):
    id: str
    repair_id: str
    issue_id: str
    scan_id: str
    rule_id: str
    status: str
    new_violations: int = 0
    nodes_resolved: int = 0
    nodes_total: int = 0
    created_at: str


class ActionRepairItem(BaseModel):
    id: str
    issue_id: str
    scan_id: str
    rule_id: str
    provider: str
    status: str
    patch_kind: str
    language: str = "html"
    created_at: str


class ActionIssueItem(BaseModel):
    id: str
    scan_id: str
    rule_id: str
    impact: str
    title: str
    node_count: int = 0
    target_input: str = ""
    page_title: str | None = None


class ActionCenterRead(BaseModel):
    pending_manual_reviews_count: int = 0
    open_manual_reviews_count: int = 0
    failed_verifications_count: int = 0
    unverified_repairs_count: int = 0
    critical_issues_count: int = 0
    pending_manual_reviews: list[ActionReviewItem] = Field(default_factory=list)
    failed_verifications: list[ActionVerificationItem] = Field(default_factory=list)
    unverified_repairs: list[ActionRepairItem] = Field(default_factory=list)
    critical_issues: list[ActionIssueItem] = Field(default_factory=list)


__all__ = [
    "ActionCenterRead",
    "ActionIssueItem",
    "ActionRepairItem",
    "ActionReviewItem",
    "ActionVerificationItem",
    "OverviewRead",
    "SeverityCounts",
    "TopPrincipleRead",
    "TopRuleRead",
    "TrendPoint",
]