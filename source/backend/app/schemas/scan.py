"""Scan payloads: create options, the polled read model and issue responses."""

from __future__ import annotations

from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, Field, model_validator

ScanStatus = Literal["queued", "running", "completed", "failed", "cancelled"]
Impact = Literal["critical", "serious", "moderate", "minor"]
Principle = Literal["perceivable", "operable", "understandable", "robust"]

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class Viewport(BaseModel):
    width: int = Field(default=1280, ge=320, le=3840)
    height: int = Field(default=800, ge=240, le=2160)


class ScanCreate(BaseModel):
    """Exactly one target: a URL or a bundled demo fixture slug."""

    url: str | None = Field(default=None, max_length=2048)
    demo_slug: str | None = Field(default=None, min_length=1, max_length=64, pattern=r"^[a-z0-9-]+$")
    wcag_level: Literal["A", "AA", "AAA"] = "AA"
    viewport: Viewport | None = None
    max_pages: int = Field(default=1, ge=1, le=3)
    include_best_practices: bool = False

    @model_validator(mode="after")
    def _exactly_one_target(self) -> ScanCreate:
        if bool(self.url) == bool(self.demo_slug):
            raise ValueError("Provide exactly one of url or demo_slug.")
        return self


class ScanCounts(BaseModel):
    critical: int = 0
    serious: int = 0
    moderate: int = 0
    minor: int = 0
    total: int = 0


class ScanError(BaseModel):
    code: str
    message: str


class ScanRead(BaseModel):
    id: str
    status: ScanStatus
    stage: str | None = None
    target_type: Literal["url", "demo"]
    target_input: str
    requested_url: str | None = None
    final_url: str | None = None
    demo_slug: str | None = None
    page_title: str | None = None
    http_status: int | None = None
    wcag_level: str
    ruleset: str
    viewport: Viewport
    axe_version: str | None = None
    app_version: str | None = None
    score: int | None = None
    counts: ScanCounts
    page_count: int = 1
    duration_ms: int | None = None
    error: ScanError | None = None
    created_at: str
    updated_at: str
    started_at: str | None = None
    finished_at: str | None = None


class ScanListItem(BaseModel):
    id: str
    status: ScanStatus
    target_type: Literal["url", "demo"]
    target_input: str
    page_title: str | None = None
    score: int | None = None
    counts: ScanCounts
    duration_ms: int | None = None
    created_at: str
    finished_at: str | None = None


class IssueNodeRead(BaseModel):
    id: str
    ordinal: int
    target_selectors: list[str]
    xpath: str | None = None
    html_snippet: str | None = None
    failure_summary: str | None = None
    bbox: dict[str, float] | None = None
    screenshot_path: str | None = None
    is_hidden: bool = False


class IssueRead(BaseModel):
    id: str
    scan_id: str
    page_id: str
    rule_id: str
    impact: Impact
    principle: str | None = None
    title: str
    description: str | None = None
    help_url: str | None = None
    wcag_tags: list[str] = Field(default_factory=list)
    node_count: int = 0
    health_cost: int = 0
    fingerprint: str
    nodes: list[IssueNodeRead] = Field(default_factory=list)


class ScanEventRead(BaseModel):
    id: int
    ts: str
    level: str
    stage: str | None = None
    message: str


class ScanCreateResponse(BaseModel):
    """202 body: the accepted scan, ready to poll."""

    scan: ScanRead


__all__ = [
    "Impact",
    "IssueNodeRead",
    "IssueRead",
    "Page",
    "ScanCounts",
    "ScanCreate",
    "ScanCreateResponse",
    "ScanError",
    "ScanEventRead",
    "ScanListItem",
    "ScanRead",
    "ScanStatus",
    "Viewport",
]
