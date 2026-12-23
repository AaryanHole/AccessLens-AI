"""Shared response models: health, capabilities and the honesty disclaimer."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

DISCLAIMER = (
    "The AccessLens Health Score is an internal indicator, not an official WCAG "
    "compliance score or certification. Automated checks cover part of WCAG 2.1 A/AA "
    "and are not a substitute for manual accessibility testing."
)


class BrowserHealth(BaseModel):
    status: Literal["running", "stopped", "error", "disabled"]
    error: str | None = None


class HealthRead(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    environment: str
    uptime_s: float = Field(ge=0)
    db: Literal["ok", "error"]
    db_error: str | None = None
    browser: BrowserHealth
    provider: str
    axe_version: str
    axe_vendored: bool
    arbitrary_url_scans: bool


class LimitsRead(BaseModel):
    scan_timeout_s: int
    max_pages: int
    concurrency: int
    queue_max: int
    viewport: dict[str, int]


class FeaturesRead(BaseModel):
    """What this build can actually do. False is a promise, not a bug."""

    arbitrary_url_scans: bool
    demo_scans: bool
    explanations: bool
    repairs: bool
    verification: bool


class MetaRead(BaseModel):
    name: str
    version: str
    api_base: str
    axe_version: str
    axe_vendored: bool
    scoring_version: str
    active_provider: str
    providers: list[str]
    limits: LimitsRead
    features: FeaturesRead
    disclaimer: str


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict = Field(default_factory=dict)
    request_id: str


class ErrorEnvelope(BaseModel):
    error: ErrorDetail
