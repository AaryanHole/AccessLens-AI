"""Repair and verification payloads (Phase 4: REPAIR + VERIFY)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.repair.confidence import Confidence, ConfidenceLevel

ExplainProvider = Literal["null", "gemini"]

RepairMode = Literal["minimal", "recommended"]
RepairStatus = Literal["suggested", "verified", "partial", "failed", "rejected"]
VerificationStatus = Literal["pass", "partial", "fail", "error"]


class RepairOptions(BaseModel):
    """Body of ``POST /issues/{id}/repairs``.

    ``language_tag`` is the BCP 47 tag a person confirmed as the page's primary
    language. It is required for ``html-has-lang`` and never guessed.
    """

    mode: RepairMode = "minimal"
    provider: ExplainProvider | None = None
    language_tag: str | None = Field(default=None, max_length=35)


class ManualReviewRead(BaseModel):
    """Phase 4B: structured guidance for a refused or ambiguous repair."""

    rule_id: str
    target: str = ""
    reason: str = ""
    refusal_reason: str = ""
    missing_evidence: list[str] = Field(default_factory=list)
    affected_elements: list[str] = Field(default_factory=list)
    recommended_action: str = ""
    verification_steps: list[str] = Field(default_factory=list)


class RepairAssessmentRead(BaseModel):
    """Phase 3: the independent checks behind one repair suggestion.

    These are descriptive dimensions, never a combined "AI confidence" score.
    ``semantic_verification`` and ``browser_verification`` stay ``pending``
    until ``POST /repairs/{id}/verify`` measures them; only that stored result
    is authoritative.
    """

    evidence_completeness: str
    strategy_applicability: str
    patch_safety: str
    semantic_verification: str
    browser_verification: str
    notes: dict[str, str] = Field(default_factory=dict)


class RepairSemanticRead(BaseModel):
    """Phase 4: semantic intelligence attached to a repair.

    This is the continuation of the baseline contract. It is returned alongside
    RepairRead when confidence and semantic name quality are available.
    """

    level: ConfidenceLevel | None = None
    reasons: list[str] = Field(default_factory=list)
    semantic_name: SemanticNameRead | None = None
    manual_review_reason: str | None = None
    manual_review_guidance: ManualReviewRead | None = None
    assessment: RepairAssessmentRead | None = None


class SemanticNameRead(BaseModel):
    """Phase 4: semantic read on the generated accessible name."""

    name: str | None = None
    is_generic: bool = False
    is_duplicated: bool = False
    is_misleading: bool = False
    is_contextually_incorrect: bool = False
    issues: list[str] = Field(default_factory=list)


from app.repair.confidence_integration import (
    RepairOutcome,
    to_semantic_read,
    verification_is_authoritative,
)

RepairSemanticRead.model_rebuild()


class RepairRead(BaseModel):
    """API read shape for a repair.

    For Phase 4, the optional ``semantic`` field adds evidence-based confidence and
    semantic name quality without changing the existing baseline fields.
    """

    id: str
    issue_id: str
    provider: str
    model: str | None = None
    patch_kind: str
    language: str
    code_before: str | None = None
    code_after: str
    diff: str | None = None
    rationale: str | None = None
    caveats: list[str] = Field(default_factory=list)
    wcag_refs: list[str] = Field(default_factory=list)
    status: RepairStatus
    created_at: str
    semantic: RepairSemanticRead | None = Field(default=None)

    def with_semantic(self, semantic: RepairSemanticRead) -> RepairRead:
        return self.model_copy(update={"semantic": semantic})





class SandboxPreviewConfidence(BaseModel):
    """Phase 4: confidence and manual-review metadata attached to a sandbox preview.

    This is descriptive only. The preview itself is not a verification result; counts
    come from ``POST /repairs/{id}/verify`` only.
    """

    level: ConfidenceLevel | None = None
    reasons: list[str] = Field(default_factory=list)
    suggested_review_before_apply: bool = Field(default=False)
    review_reason: str | None = None
    manual_review_guidance: ManualReviewRead | None = None


class DomAttributeChange(BaseModel):
    """One attribute that differs between the before and after documents."""

    name: str
    before: str | None = None
    after: str | None = None


class DomNodeChange(BaseModel):
    """One node in the DOM comparison (changed, added or removed)."""

    path: str
    tag: str
    attributes: list[DomAttributeChange] = Field(default_factory=list)
    text_before: str = ""
    text_after: str = ""


class DomComparisonRead(BaseModel):
    """The exact structural difference between the previewed documents.

    This is what makes the preview auditable: a patch that only changes an
    attribute (``lang``, ``aria-*``) cannot change the rendered pixels, so the two
    screenshots look identical while the DOM underneath genuinely differs.
    """

    changed_nodes: list[DomNodeChange] = Field(default_factory=list)
    added_nodes: list[DomNodeChange] = Field(default_factory=list)
    removed_nodes: list[DomNodeChange] = Field(default_factory=list)
    total_changes: int = 0
    truncated: bool = False


class SandboxPreviewRead(BaseModel):
    """The patched page as the sandbox renders it, for the Preview/Apply steps.

    ``before_html`` and ``after_html`` are complete local documents. They are not a
    verification result: counts come from ``POST /repairs/{id}/verify`` only. The
    metadata (ids, hashes, browser version, timestamps) and ``dom_comparison``
    exist so the preview can be independently checked rather than trusted.
    """

    repair_id: str
    issue_id: str
    rule_id: str
    patch_id: str
    scan_id: str
    patch_kind: str
    language: str
    selector: str | None = None
    before_html: str
    after_html: str
    before_bytes: int
    after_bytes: int
    before_hash: str
    after_hash: str
    browser_version: str | None = None
    preview_at: str
    patch_applied: bool = True
    document_changed: bool = False
    visual_change_expected: bool = False
    dom_comparison: DomComparisonRead = Field(default_factory=DomComparisonRead)
    notes: str
    confidence: SandboxPreviewConfidence | None = Field(default=None)


class RegressionRead(BaseModel):
    rule_id: str
    title: str
    nodes: int


class VerificationEvidence(BaseModel):
    before: str | None = None
    after: str | None = None
    regressions: list[RegressionRead] = Field(default_factory=list)
    target_before: int = 0
    target_after: int = 0
    semantic_outcome: str | None = None
    semantic_checks: dict[str, object] | None = None


class VerificationConfidence(BaseModel):
    """Phase 4: confidence and manual-review metadata attached to a verification.

    This is descriptive only. The verification ``status`` is the authoritative result.
    """

    level: ConfidenceLevel | None = None
    expected_outcome: str | None = None
    reasons: list[str] = Field(default_factory=list)
    suggested_review_before_apply: bool = Field(default=False)
    review_reason: str | None = None


class VerificationRead(BaseModel):
    id: str
    repair_id: str
    status: VerificationStatus
    rule_id: str
    violations_before: int
    violations_after: int
    new_violations: int
    nodes_total: int
    nodes_resolved: int
    notes: str | None = None
    duration_ms: int | None = None
    evidence: VerificationEvidence | None = None
    created_at: str
    confidence: VerificationConfidence | None = None


__all__ = [
    "DomAttributeChange",
    "DomComparisonRead",
    "DomNodeChange",
    "ExplainProvider",
    "RegressionRead",
    "RepairAssessmentRead",
    "RepairMode",
    "RepairOptions",
    "RepairRead",
    "RepairStatus",
    "SandboxPreviewRead",
    "VerificationEvidence",
    "VerificationRead",
    "VerificationStatus",
]
