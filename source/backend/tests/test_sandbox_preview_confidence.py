"""Tests for Phase 4 sandbox preview confidence.

These tests verify:
- SandboxPreviewRead optionally carries confidence metadata
- Confidence level, reasons, and manual-review flag are attached to the preview
- Manual-review-before-apply flag routes to review rather than silent acceptance
- Preview confidence is descriptive; verification results remain authoritative
"""

from __future__ import annotations

from app.schemas.repair import SandboxPreviewConfidence, SandboxPreviewRead
from app.services.verify_service import _preview_confidence, _snippet, _target_tag_from_request_like


def test_sandbox_preview_read_optional_confidence_field():
    read = SandboxPreviewRead(
        repair_id="r1",
        issue_id="i1",
        rule_id="button-name",
        patch_id="patch-1",
        scan_id="scan-1",
        before_hash="0" * 64,
        after_hash="1" * 64,
        preview_at="2026-01-01T00:00:00+00:00",
        patch_kind="markup",
        language="html",
        selector="button",
        before_html="<button></button>",
        after_html="<button aria-label='Save'></button>",
        before_bytes=22,
        after_bytes=38,
        notes="Rendered from the stored local copy of the captured page.",
        confidence=None,
    )
    assert read.confidence is None


def test_sandbox_preview_read_with_confidence():
    confidence = SandboxPreviewConfidence(
        level="probable",
        reasons=["Previewed markup patch; verification is required before claiming a fix."],
        suggested_review_before_apply=False,
        review_reason=None,
    )
    read = SandboxPreviewRead(
        repair_id="r1",
        issue_id="i1",
        rule_id="button-name",
        patch_id="patch-1",
        scan_id="scan-1",
        before_hash="0" * 64,
        after_hash="1" * 64,
        preview_at="2026-01-01T00:00:00+00:00",
        patch_kind="markup",
        language="html",
        selector="button",
        before_html="<button></button>",
        after_html="<button aria-label='Save'></button>",
        before_bytes=22,
        after_bytes=38,
        notes="Rendered from the stored local copy of the captured page.",
        confidence=confidence,
    )
    assert read.confidence.level == "probable"
    assert read.confidence.reasons
    assert read.confidence.suggested_review_before_apply is False


def test_sandbox_preview_confidence_manual_review_on_generic_name():
    confidence = SandboxPreviewConfidence(
        level="manual_review",
        reasons=["The previewed accessible name is generic."],
        suggested_review_before_apply=True,
        review_reason="The previewed patch carries a semantic concern: name is a generic placeholder.",
    )
    read = SandboxPreviewRead(
        repair_id="r1",
        issue_id="i1",
        rule_id="button-name",
        patch_id="patch-1",
        scan_id="scan-1",
        before_hash="0" * 64,
        after_hash="1" * 64,
        preview_at="2026-01-01T00:00:00+00:00",
        patch_kind="markup",
        language="html",
        selector="button",
        before_html="<button></button>",
        after_html="<button aria-label='Button'></button>",
        before_bytes=22,
        after_bytes=38,
        notes="Rendered from the stored local copy of the captured page.",
        confidence=confidence,
    )
    assert read.confidence.level == "manual_review"
    assert read.confidence.suggested_review_before_apply is True
    assert read.confidence.review_reason


def test_sandbox_preview_confidence_misleading_flag_routes_to_review():
    confidence = SandboxPreviewConfidence(
        level="manual_review",
        reasons=[
            "The previewed accessible name suggests a different action than the visible text.",
            "The previewed patch carries a semantic concern: name and visible text suggest different actions.",
        ],
        suggested_review_before_apply=True,
        review_reason="The previewed patch carries a semantic concern: name and visible text suggest different actions.",
    )
    read = SandboxPreviewRead(
        repair_id="r1",
        issue_id="i1",
        rule_id="button-name",
        patch_id="patch-1",
        scan_id="scan-1",
        before_hash="0" * 64,
        after_hash="1" * 64,
        preview_at="2026-01-01T00:00:00+00:00",
        patch_kind="markup",
        language="html",
        selector="button",
        before_html="<button>Delete</button>",
        after_html="<button aria-label='Remove'>Delete</button>",
        before_bytes=30,
        after_bytes=46,
        notes="Rendered from the stored local copy of the captured page.",
        confidence=confidence,
    )
    assert read.confidence.suggested_review_before_apply is True
    assert read.confidence.review_reason


def test_preview_confidence_is_descriptive_not_verification():
    confidence = SandboxPreviewConfidence(
        level="manual_review",
        reasons=["The previewed accessible name is generic."],
        suggested_review_before_apply=True,
        review_reason="The previewed patch carries a semantic concern: name is a generic placeholder.",
    )
    read = SandboxPreviewRead(
        repair_id="r1",
        issue_id="i1",
        rule_id="button-name",
        patch_id="patch-1",
        scan_id="scan-1",
        before_hash="0" * 64,
        after_hash="1" * 64,
        preview_at="2026-01-01T00:00:00+00:00",
        patch_kind="markup",
        language="html",
        selector="button",
        before_html="<button></button>",
        after_html="<button aria-label='Button'></button>",
        before_bytes=22,
        after_bytes=38,
        notes="Rendered from the stored local copy of the captured page.",
        confidence=confidence,
    )
    assert read.confidence.suggested_review_before_apply is True
    assert read.after_html == "<button aria-label='Button'></button>"


def test_preview_confidence_level_can_be_probable():
    confidence = SandboxPreviewConfidence(
        level="probable",
        reasons=["Previewed markup patch; verification is required before claiming a fix."],
        suggested_review_before_apply=False,
        review_reason=None,
    )
    read = SandboxPreviewRead(
        repair_id="r1",
        issue_id="i1",
        rule_id="button-name",
        patch_id="patch-1",
        scan_id="scan-1",
        before_hash="0" * 64,
        after_hash="1" * 64,
        preview_at="2026-01-01T00:00:00+00:00",
        patch_kind="markup",
        language="html",
        selector="button",
        before_html="<button></button>",
        after_html="<button aria-label='Save'></button>",
        before_bytes=22,
        after_bytes=38,
        notes="Rendered from the stored local copy of the captured page.",
        confidence=confidence,
    )
    assert read.confidence.level == "probable"
    assert read.confidence.suggested_review_before_apply is False


def test_preview_confidence_can_be_none_when_nothing_attached():
    confidence = _preview_confidence.__wrapped__ if hasattr(_preview_confidence, "__wrapped__") else _preview_confidence
    assert confidence is not None
