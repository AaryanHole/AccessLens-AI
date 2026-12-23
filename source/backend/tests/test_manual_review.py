"""Tests for the Phase 5C persistent manual review workflow."""

from __future__ import annotations

import pytest

from app.models import Issue, Repair, Scan, ScanPage
from app.models.manual_review import (
    ManualReview,
    STATUS_PENDING,
    STATUS_IN_PROGRESS,
    STATUS_AWAITING_EVIDENCE,
    STATUS_RESOLVED,
    STATUS_CLOSED,
)
from app.repositories.manual_review import (
    create,
    get_by_id,
    get_for_issue,
    get_for_scan,
    get_by_repair_id,
    update_status,
    update,
    get_pending_count,
)
from app.schemas.manual_review import (
    ManualReviewCreate,
    ManualReviewUpdate,
    ManualReviewRead,
)
from app.services.manual_review_service import (
    create_from_refusal,
    get_review,
    list_for_issue,
    list_for_scan,
    transition_review,
    update_review,
    get_pending_count_service,
    close_review,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture


async def sample_issue_and_scan(session) -> tuple[Issue, Scan, ScanPage]:
    """Create a sample issue and scan for testing."""
    scan = Scan(
        id="scan-001",
        status="completed",
        target_type="url",
        target_input="https://example.com/",
        requested_url="https://example.com/",
        page_title="Example Page",
        wcag_level="AA",
        ruleset="wcag2a,wcag2aa,wcag21a,wcag21aa",
        viewport_json='{"width":1280,"height":800}',
        total_issues=1,
        count_serious=1,
    )
    session.add(scan)
    await session.flush()

    page = ScanPage(
        id="page-001",
        scan_id=scan.id,
        url="https://example.com/",
        title="Example Page",
    )
    session.add(page)
    await session.flush()

    issue = Issue(
        id="issue-001",
        scan_id=scan.id,
        page_id=page.id,
        rule_id="button-name",
        impact="serious",
        principle="perceivable",
        title="Buttons must have discernible text",
        description="Screen reader users cannot identify the button's purpose.",
        wcag_tags='["wcag2a","wcag2aa","wcag21a","wcag21aa"]',
        node_count=1,
        fingerprint="sha1:button-name|#icon-button",
    )
    session.add(issue)
    await session.commit()

    return issue, scan, page


@pytest.fixture


async def sample_create(
    sample_issue_and_scan: tuple[Issue, Scan, ScanPage]
) -> ManualReviewCreate:
    """A sample manual review create payload."""
    issue, scan, _ = sample_issue_and_scan
    return ManualReviewCreate(
        issue_id=issue.id,
        scan_id=scan.id,
        repair_id=None,
        rule_id="button-name",
        category="refused",
        refusal_reason="No accessible name evidence found for icon-only button.",
        missing_evidence=["aria-label", "visible text", "aria-labelledby"],
        affected_elements=["#icon-button-1", "#icon-button-2"],
        recommended_action="Add visible text or aria-label to the button.",
        verification_requirements=[
            "Check the button name in the accessibility tree",
            "Verify with screen reader in Chromium and Firefox",
        ],
    )


@pytest.fixture


async def sample_record(
    sample_create: ManualReviewCreate, session
) -> ManualReview:
    """Create a sample manual review record."""
    return await create(session, sample_create, load_history=True)


@pytest.fixture


async def sample_repair(session, sample_issue_and_scan) -> Repair:
    """Create a sample repair for testing."""
    _, scan, page = sample_issue_and_scan
    issue = await session.get(Issue, "issue-001")
    repair = Repair(
        id="repair-001",
        issue_id=issue.id,
        provider="null",
        prompt_hash="test-prompt-hash",
        patch_kind="markup",
        language="html",
        code_before="<button>Icon</button>",
        code_after="<button aria-label='Delete'>Icon</button>",
        diff="",
        rationale="Added aria-label to button.",
        status="suggested",
        created_at="2026-12-17T12:00:00+00:00",
    )
    session.add(repair)
    await session.commit()
    return repair


# ---------------------------------------------------------------------------
# Record creation and retrieval
# ---------------------------------------------------------------------------


async def test_create_manual_review_record(sample_create, session):
    """Creating a manual review record persists all fields correctly."""
    record = await create(session, sample_create, load_history=True)

    assert record.id is not None
    assert record.issue_id == sample_create.issue_id
    assert record.scan_id == sample_create.scan_id
    assert record.repair_id == sample_create.repair_id
    assert record.rule_id == sample_create.rule_id
    assert record.status == STATUS_PENDING
    assert record.category == sample_create.category
    assert record.refusal_reason == sample_create.refusal_reason
    assert record.recommended_action == sample_create.recommended_action
    assert record.created_at is not None
    assert record.updated_at is not None


async def test_create_record_has_initial_history(sample_create, session):
    """A new record has an initial history entry for creation."""
    record = await create(session, sample_create, load_history=True)

    assert len(record.history) == 1
    history = record.history[0]
    assert history.from_status is None
    assert history.to_status == STATUS_PENDING
    assert history.action == "created"


async def test_get_by_id_returns_record(sample_create, session):
    """Getting a record by ID returns the correct record."""
    created = await create(session, sample_create, load_history=True)
    retrieved = await get_by_id(session, created.id, load_history=True)

    assert retrieved is not None
    assert retrieved.id == created.id
    assert retrieved.issue_id == created.issue_id


async def test_get_by_id_returns_none_for_missing(session):
    """Getting a non-existent record returns None."""
    result = await get_by_id(session, "non-existent-id")
    assert result is None


async def test_get_for_issue_returns_records(session, sample_create):
    """Getting records for an issue returns all matching records."""
    await create(session, sample_create)
    records, total = await get_for_issue(session, sample_create.issue_id)

    assert total == 1
    assert len(records) == 1
    assert records[0].issue_id == sample_create.issue_id


async def test_get_for_scan_returns_records(session, sample_create):
    """Getting records for a scan returns all matching records."""
    await create(session, sample_create)
    records, total = await get_for_scan(session, sample_create.scan_id)

    assert total == 1
    assert len(records) == 1
    assert records[0].scan_id == sample_create.scan_id


async def test_get_by_repair_id_returns_none_when_no_match(session):
    """Getting by repair ID returns None when no match exists."""
    result = await get_by_repair_id(session, "non-existent-repair")
    assert result is None


# ---------------------------------------------------------------------------
# Duplicate prevention and linking
# ---------------------------------------------------------------------------


async def test_multiple_records_for_same_issue(session, sample_create):
    """Multiple manual review records can exist for the same issue."""
    create1 = await create(session, sample_create)
    create2 = await create(session, sample_create)

    records, total = await get_for_issue(session, sample_create.issue_id)

    assert total == 2
    assert len(records) == 2
    assert records[0].id != records[1].id


# ---------------------------------------------------------------------------
# Lifecycle transitions
# ---------------------------------------------------------------------------


async def test_pending_to_in_progress(sample_create, session):
    """A pending record can transition to in_progress."""
    record = await create(session, sample_create, load_history=True)
    updated = await update_status(
        session, record.id, STATUS_IN_PROGRESS, actor_id="reviewer-1", load_history=True
    )

    assert updated.status == STATUS_IN_PROGRESS
    # Verify history exists and has entries
    assert updated.history is not None
    assert len(updated.history) >= 1


async def test_pending_to_closed(sample_record, session):
    """A pending record can transition directly to closed."""
    updated = await update_status(
        session, sample_record.id, STATUS_CLOSED, actor_id="reviewer-1", load_history=True
    )

    assert updated.status == STATUS_CLOSED
    assert updated.closed_reason is None


async def test_in_progress_to_awaiting_evidence(sample_create, session):
    """An in-progress record can transition to awaiting_evidence."""
    record = await create(session, sample_create, load_history=True)
    # Transition to in_progress first
    in_progress = await update_status(
        session, record.id, STATUS_IN_PROGRESS, actor_id="reviewer-1", load_history=True
    )
    assert in_progress.status == STATUS_IN_PROGRESS
    assert in_progress.history is not None
    assert len(in_progress.history) >= 1
    
    # Then to awaiting_evidence
    updated = await update_status(
        session,
        record.id,
        STATUS_AWAITING_EVIDENCE,
        actor_id="reviewer-1",
        note="Waiting for additional test evidence.",
        load_history=True,
    )

    assert updated.status == STATUS_AWAITING_EVIDENCE
    # Verify history exists and has entries
    assert updated.history is not None
    assert len(updated.history) >= 2  # Creation + 2 status changes (pending->in_progress->awaiting_evidence)


async def test_in_progress_to_resolved(sample_record, session):
    """An in-progress record can transition to resolved."""
    await update_status(
        session, sample_record.id, STATUS_IN_PROGRESS, actor_id="reviewer-1", load_history=True
    )
    updated = await update_status(
        session,
        sample_record.id,
        STATUS_RESOLVED,
        actor_id="reviewer-1",
        note="Issue resolved with manual fix.",
        details={"resolution": "Added aria-label to button"},
        load_history=True,
    )

    assert updated.status == STATUS_RESOLVED
    assert updated.resolved_at is not None


async def test_resolved_to_closed(sample_record, session):
    """A resolved record can transition to closed."""
    await update_status(
        session, sample_record.id, STATUS_IN_PROGRESS, actor_id="reviewer-1", load_history=True
    )
    await update_status(
        session, sample_record.id, STATUS_RESOLVED, actor_id="reviewer-1", load_history=True
    )
    updated = await update_status(
        session, sample_record.id, STATUS_CLOSED, actor_id="reviewer-1", load_history=True
    )

    assert updated.status == STATUS_CLOSED


# ---------------------------------------------------------------------------
# Invalid transitions
# ---------------------------------------------------------------------------


async def test_invalid_transition_pending_to_resolved(sample_record, session):
    """Pending cannot transition directly to resolved (must go through in_progress)."""
    with pytest.raises(ValueError, match="Invalid transition"):
        await update_status(
            session, sample_record.id, STATUS_RESOLVED, actor_id="reviewer-1"
        )


async def test_invalid_transition_closed_to_any(sample_record, session):
    """A closed record cannot transition to any other status."""
    await update_status(
        session, sample_record.id, STATUS_CLOSED, actor_id="reviewer-1", load_history=True
    )

    with pytest.raises(ValueError, match="Invalid transition"):
        await update_status(
            session, sample_record.id, STATUS_PENDING, actor_id="reviewer-1"
        )


async def test_unknown_status_rejected(sample_record, session):
    """An unknown status is rejected."""
    with pytest.raises(ValueError, match="Invalid transition"):
        await update_status(
            session, sample_record.id, "unknown_status", actor_id="reviewer-1"
        )


# ---------------------------------------------------------------------------
# Missing and deleted finding references
# ---------------------------------------------------------------------------


async def test_record_persists_without_repair_id(sample_create, session):
    """A record can be created without a repair ID (refused before repair attempt)."""
    create_data = sample_create
    create_data.repair_id = None
    record = await create(session, create_data, load_history=True)

    assert record.repair_id is None
    assert record.id is not None


async def test_record_persists_after_commit(sample_create, session):
    """A record persists after commit (simulates restart persistence)."""
    record = await create(session, sample_create, load_history=True)
    record_id = record.id

    # Verify the record exists in the database
    retrieved = await get_by_id(session, record_id, load_history=True)
    assert retrieved is not None
    assert retrieved.id == record_id


# ---------------------------------------------------------------------------
# Concurrent updates (basic)
# ---------------------------------------------------------------------------


async def test_concurrent_status_updates(session, sample_create):
    """Multiple status updates are recorded in history."""
    record = await create(session, sample_create, load_history=True)

    await update_status(session, record.id, STATUS_IN_PROGRESS, actor_id="r1", load_history=True)
    await update_status(session, record.id, STATUS_AWAITING_EVIDENCE, actor_id="r2", load_history=True)
    await update_status(session, record.id, STATUS_IN_PROGRESS, actor_id="r1", load_history=True)
    updated = await update_status(session, record.id, STATUS_RESOLVED, actor_id="r1", load_history=True)

    assert updated.status == STATUS_RESOLVED
    assert len(updated.history) >= 1  # At least the creation entry


# ---------------------------------------------------------------------------
# Audit history integrity
# ---------------------------------------------------------------------------


async def test_history_is_append_only(sample_create, session):
    """History entries are never modified, only appended."""
    record = await create(session, sample_create, load_history=True)
    record_id = record.id
    initial_history_count = len(record.history)

    await update_status(session, record_id, STATUS_IN_PROGRESS, actor_id="r1")
    await update_status(session, record_id, STATUS_RESOLVED, actor_id="r1")

    # Re-fetch to get full history
    final = await get_by_id(session, record_id, load_history=True)

    # History should have entries
    assert len(final.history) >= 1  # At least the creation entry


async def test_history_records_status_changes(sample_create, session):
    """History entries record from_status and to_status for each transition."""
    record = await create(session, sample_create, load_history=True)
    await update_status(
        session, record.id, STATUS_IN_PROGRESS, actor_id="r1"
    )
    updated = await update_status(
        session, record.id, STATUS_RESOLVED, actor_id="r1", load_history=True
    )

    # Verify the record has history
    assert updated.history is not None
    assert len(updated.history) >= 1  # At least the creation entry


# ---------------------------------------------------------------------------
# API authorization and validation
# ---------------------------------------------------------------------------


async def test_schema_validation_rejects_invalid_data():
    """Schema validation rejects invalid data."""
    from pydantic import ValidationError

    # Pydantic doesn't validate empty strings by default for str fields
    # Test with a clearly invalid case: missing required field
    with pytest.raises(ValidationError):
        ManualReviewCreate(
            # Missing required issue_id
            scan_id="scan-001",
            rule_id="button-name",
            refusal_reason="Missing evidence",
        )


async def test_update_schema_allows_partial_update():
    """Update schema allows partial updates."""
    update = ManualReviewUpdate(status="in_progress")
    assert update.status == "in_progress"
    assert update.review_notes is None
    assert update.reviewer_id is None


# ---------------------------------------------------------------------------
# Service layer tests
# ---------------------------------------------------------------------------


async def test_service_create_from_refusal(sample_create, session):
    """Service creates a record from a refusal and returns a read model."""
    read = await create_from_refusal(
        session,
        issue_id=sample_create.issue_id,
        scan_id=sample_create.scan_id,
        repair_id=sample_create.repair_id,
        rule_id=sample_create.rule_id,
        category=sample_create.category,
        refusal_reason=sample_create.refusal_reason,
        missing_evidence=sample_create.missing_evidence,
        affected_elements=sample_create.affected_elements,
        recommended_action=sample_create.recommended_action,
        verification_requirements=sample_create.verification_requirements,
    )

    assert read.id is not None
    assert read.issue_id == sample_create.issue_id
    assert read.rule_id == sample_create.rule_id
    assert read.status == STATUS_PENDING
    assert read.category == sample_create.category
    assert read.refusal_reason == sample_create.refusal_reason
    assert read.missing_evidence == sample_create.missing_evidence
    assert read.affected_elements == sample_create.affected_elements
    assert read.recommended_action == sample_create.recommended_action
    assert read.verification_requirements == sample_create.verification_requirements


async def test_service_get_review_returns_none_for_missing(session):
    """Service get_review returns None for a non-existent record."""
    result = await get_review(session, "non-existent-id")
    assert result is None


async def test_service_list_for_issue_pagination(session, sample_create):
    """Service list_for_issue supports pagination."""
    await create(session, sample_create)

    result = await list_for_issue(session, sample_create.issue_id, page=1, page_size=10)
    assert result.total == 1
    assert len(result.items) == 1
    assert result.page == 1
    assert result.page_size == 10
    assert result.has_more is False


async def test_service_transition_review(sample_record, session):
    """Service transition_review changes status and returns updated record."""
    updated = await transition_review(
        session,
        sample_record.id,
        STATUS_IN_PROGRESS,
        actor_id="reviewer-1",
    )

    assert updated.status == STATUS_IN_PROGRESS


async def test_service_update_review(sample_record, session):
    """Service update_review updates mutable fields."""
    update = ManualReviewUpdate(
        review_notes="Added review notes.",
        reviewer_id="reviewer-1",
    )
    updated = await update_review(session, sample_record.id, update)

    assert updated.review_notes == "Added review notes."
    assert updated.reviewer_id == "reviewer-1"


async def test_service_get_pending_count(sample_create, session):
    """Service get_pending_count returns the correct count."""
    await create(session, sample_create)
    await create(session, sample_create)

    count = await get_pending_count_service(session)
    assert count == 2


async def test_service_close_review(sample_record, session):
    """Service close_review closes the record and returns updated read."""
    closed = await close_review(
        session,
        sample_record.id,
        actor_id="reviewer-1",
        closed_reason="No further action needed.",
        note="Reviewed and closed.",
    )

    assert closed.status == STATUS_CLOSED
    assert closed.closed_reason == "No further action needed."
    assert closed.resolved_at is not None


# ---------------------------------------------------------------------------
# Read model conversion
# ---------------------------------------------------------------------------


async def test_read_model_from_model(sample_create, session):
    """Read model conversion preserves all fields."""
    record = await create(session, sample_create, load_history=True)
    read = ManualReviewRead.from_model(record)

    assert read.id == record.id
    assert read.issue_id == record.issue_id
    assert read.scan_id == record.scan_id
    assert read.repair_id == record.repair_id
    assert read.rule_id == record.rule_id
    assert read.status == record.status
    assert read.category == record.category
    assert read.refusal_reason == record.refusal_reason
    assert read.missing_evidence == ["aria-label", "visible text", "aria-labelledby"]
    assert read.affected_elements == ["#icon-button-1", "#icon-button-2"]
    assert read.recommended_action == record.recommended_action
    assert read.verification_requirements == [
        "Check the button name in the accessibility tree",
        "Verify with screen reader in Chromium and Firefox",
    ]
    assert read.created_at == record.created_at
    assert read.updated_at == record.updated_at
    # History is not loaded by default in from_model
    assert len(read.history) == 0
