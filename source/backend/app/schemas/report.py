"""Report payloads: stored scan, findings, repairs, verifications and coverage."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.schemas.knowledge import ExplanationRead
from app.schemas.repair import RepairRead, VerificationRead
from app.schemas.scan import IssueRead, ScanRead, Viewport

REPORT_VERSION = "1.0"


class ReportPageRead(BaseModel):
    url: str | None = None
    final_url: str | None = None
    title: str | None = None
    http_status: int | None = None
    screenshot: str | None = None
    document: str | None = None
    document_bytes: int | None = None


class ReportCoverageRead(BaseModel):
    axe_version: str | None = None
    wcag_level: str
    ruleset: str
    viewport: Viewport
    automated_coverage: str
    methodology: str
    disclaimer: str


class ReportRepairRead(RepairRead):
    verifications: list[VerificationRead] = Field(default_factory=list)


class ReportIssueRead(IssueRead):
    explanation: ExplanationRead | None = None
    repairs: list[ReportRepairRead] = Field(default_factory=list)


class ReportSummaryRead(BaseModel):
    issues: int = 0
    rule_count: int = 0
    repairs: int = 0
    verified_repairs: int = 0
    passed_verifications: int = 0
    partial_verifications: int = 0
    failed_verifications: int = 0


class ReportRead(BaseModel):
    report_version: str = REPORT_VERSION
    generated_at: str
    scan: ScanRead
    page: ReportPageRead | None = None
    coverage: ReportCoverageRead
    issues: list[ReportIssueRead] = Field(default_factory=list)
    summary: ReportSummaryRead


__all__ = [
    "REPORT_VERSION",
    "ReportCoverageRead",
    "ReportIssueRead",
    "ReportPageRead",
    "ReportRead",
    "ReportRepairRead",
    "ReportSummaryRead",
]
