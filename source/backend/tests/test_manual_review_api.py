"""HTTP integration tests for the Phase 5C.2 Manual Review API hardening.

These tests exercise the API layer (FastAPI TestClient) so they sit above the
service/repository tests and do not duplicate their assertions. They focus on
request/response behaviour, status-code semantics, pagination boundaries,
missing-record handling, refusal round-trip, authentication when the bearer
token is enabled, persistence across database restart, and audit-history
consistency.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.init_db import init_db
from app.db.session import build_engine, build_session_factory
from app.main import create_app
from app.schemas.manual_review import ManualReviewCreate, ManualReviewUpdate
from app.models import Issue, Scan, ScanPage

# ---------------------------------------------------------------------------
# Seed data
# ---------------------------------------------------------------------------

_SCAN_ID = "scan-001"
_ISSUE_ID = "issue-001"
_PAGE_ID = "page-001"


async def _seed_issue_and_scan(session_factory):
    """Insert the scan/issue/page that the API tests reference."""
    async with session_factory() as session:
        scan = Scan(
            id=_SCAN_ID,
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

        page = ScanPage(
            id=_PAGE_ID,
            scan_id=_SCAN_ID,
            url="https://example.com/",
            title="Example Page",
        )
        session.add(page)

        issue = Issue(
            id=_ISSUE_ID,
            scan_id=_SCAN_ID,
            page_id=_PAGE_ID,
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


def _ensure_seed(app):
    """Seed the database if the scan row is absent."""
    import asyncio

    factory = app.state.session_factory

    async def _do():
        async with factory() as session:
            from sqlalchemy import select

            exists = await session.scalar(
                select(Scan).where(Scan.id == _SCAN_ID)
            )
            if exists is None:
                await _seed_issue_and_scan(factory)

    asyncio.run(_do())

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

REVIEW_BASE = "api/v1/manual-reviews"


def build_settings(tmp_path: Any, *, bearer_token: str | None = None) -> Settings:
    """Build a Settings instance for an isolated TestClient test.

    This mirrors ``conftest.build_settings`` but also supports an optional
    bearer token so the auth tests can enable ``BearerAuthMiddleware``.
    """
    database = str(tmp_path / "accesslens-test.db")
    values: dict[str, Any] = {
        "_env_file": None,
        "env": "test",
        "database_url": f"sqlite+aiosqlite:///{database}",
        "evidence_dir": tmp_path / "evidence",
        "frontend_dist": tmp_path / "frontend-dist",
        "browser_enabled": False,
        "log_level": "WARNING",
    }
    if bearer_token is not None:
        values["api_token"] = bearer_token
    return Settings(**values)


def build_test_app(settings: Settings) -> Any:
    """Build a FastAPI app for the given Settings.

    The lifespan initialises the database from ``settings.database_url``,
    so tests do not need to call ``init_db`` or override session dependencies.
    """
    return create_app(settings)


def _prepare_database(settings: Settings) -> None:
    """Create schema and seed the scan/issue/page that API tests reference.

    Called before the TestClient lifespan so the seeded rows are visible to
    every test without per-test setup.
    """
    import asyncio

    engine = build_engine(settings.database_url)
    factory = build_session_factory(engine)
    asyncio.run(init_db(engine, factory))
    asyncio.run(_seed_issue_and_scan(factory))
    asyncio.run(engine.dispose())


def _create_body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "issue_id": "issue-001",
        "scan_id": "scan-001",
        "repair_id": None,
        "rule_id": "button-name",
        "category": "refused",
        "refusal_reason": "No accessible name evidence found for icon-only button.",
        "missing_evidence": ["aria-label", "visible text", "aria-labelledby"],
        "affected_elements": ["#icon-button-1", "#icon-button-2"],
        "recommended_action": "Add visible text or aria-label to the button.",
        "verification_requirements": [
            "Check the button name in the accessibility tree",
            "Verify with screen reader in Chromium and Firefox",
        ],
    }
    body.update(overrides)
    return body


def _review_url(review_id: str) -> str:
    return f"/{REVIEW_BASE}/{review_id}"


def _status_url(review_id: str) -> str:
    return f"/{REVIEW_BASE}/{review_id}/status"


def _pending_count_url() -> str:
    return f"/{REVIEW_BASE}/pending-count"


def _issue_reviews_url(issue_id: str) -> str:
    return f"/api/v1/issues/{issue_id}/manual-reviews"


def _scan_reviews_url(scan_id: str) -> str:
    return f"/api/v1/scans/{scan_id}/manual-reviews"


def _status_transition(
    client: TestClient,
    review_id: str,
    new_status: str,
    **params: Any,
) -> dict[str, Any]:
    body: dict[str, Any] = {"note": None, "actor_id": None}
    body.update(params)
    # Merge body fields into query params so the route can extract them.
    query_params = {"new_status": new_status}
    for key in ("note", "actor_id", "closed_reason"):
        if key in body and body[key] is not None:
            query_params[key] = body[key]
    resp = client.post(
        _status_url(review_id),
        params=query_params,
        json={k: v for k, v in body.items() if k not in query_params},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _patch(
    client: TestClient,
    review_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    resp = client.patch(_review_url(review_id), json=payload)
    assert resp.status_code == 200, resp.text
    return resp.json()


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def settings(tmp_path: Any) -> Settings:
    return build_settings(tmp_path)


@pytest.fixture
def client(settings: Settings) -> TestClient:
    _prepare_database(settings)
    app = build_test_app(settings)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def token_client(tmp_path: Any) -> TestClient:
    """Client whose app has a bearer token configured so auth can be tested."""
    settings = build_settings(tmp_path, bearer_token="test-token")
    _prepare_database(settings)
    app = build_test_app(settings)
    with TestClient(app) as c:
        yield c


# ===================================================================
# TestRecordCreationAndValidation
# ===================================================================


class TestRecordCreationAndValidation:
    def test_create_returns_201_with_full_payload(self, client: TestClient) -> None:
        body = _create_body()
        resp = client.post("/api/v1/issues/issue-001/manual-reviews", json=body)
        assert resp.status_code == 201, resp.json()

        review = resp.json()
        assert review["id"]
        assert review["issue_id"] == "issue-001"
        assert review["scan_id"] == "scan-001"
        assert review["repair_id"] is None
        assert review["rule_id"] == "button-name"
        assert review["category"] == "refused"
        assert review["refusal_reason"] == body["refusal_reason"]
        assert review["status"] == "pending"
        assert review["missing_evidence"] == body["missing_evidence"]
        assert review["affected_elements"] == body["affected_elements"]
        assert review["recommended_action"] == body["recommended_action"]
        assert review["verification_requirements"] == body["verification_requirements"]
        assert review["history"]
        assert review["history"][0]["action"] == "created"
        assert review["history"][0]["to_status"] == "pending"

    def test_create_rejects_mismatched_issue_id(self, client: TestClient) -> None:
        body = _create_body()
        resp = client.post("/api/v1/issues/other-issue/manual-reviews", json=body)
        assert resp.status_code == 400
        assert "issue_id in path must match" in resp.json()["error"]["message"]

    def test_create_rejects_missing_required_fields(self, client: TestClient) -> None:
        resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json={"scan_id": "scan-001"}
        )
        assert resp.status_code == 422

    def test_create_strips_unknown_fields(self, client: TestClient) -> None:
        body = _create_body()
        body["extra_field"] = "ignored"
        body["history"] = [{"action": "fake"}]
        resp = client.post("/api/v1/issues/issue-001/manual-reviews", json=body)
        assert resp.status_code == 201
        review = resp.json()
        assert review.get("extra_field") is None
        assert review["history"][0]["action"] == "created"

    def test_create_sets_closed_reason_to_none(self, client: TestClient) -> None:
        body = _create_body()
        resp = client.post("/api/v1/issues/issue-001/manual-reviews", json=body)
        assert resp.status_code == 201
        assert resp.json()["closed_reason"] is None


# ===================================================================
# TestRecordRetrieval
# ===================================================================


class TestRecordRetrieval:
    def test_get_returns_full_history(self, client: TestClient) -> None:
        body = _create_body()
        create_resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=body
        )
        review_id = create_resp.json()["id"]

        resp = client.get(_review_url(review_id))
        assert resp.status_code == 200
        review = resp.json()
        assert review["id"] == review_id
        assert review["history"]
        assert review["history"][0]["action"] == "created"
        assert review["history"][0]["to_status"] == "pending"

    def test_get_returns_404_for_missing(self, client: TestClient) -> None:
        resp = client.get(_review_url("missing-review"))
        assert resp.status_code == 404
        assert "not found" in resp.json()["error"]["message"].lower()

    def test_get_after_transition_reports_updated_history(
        self, client: TestClient
    ) -> None:
        body = _create_body()
        create_resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=body
        )
        review_id = create_resp.json()["id"]

        _status_transition(client, review_id, "in_progress", actor_id="reviewer-1")

        resp = client.get(_review_url(review_id))
        assert resp.status_code == 200
        review = resp.json()
        assert review["status"] == "in_progress"
        assert len(review["history"]) >= 2
        last = review["history"][-1]
        assert last["from_status"] == "pending"
        assert last["to_status"] == "in_progress"


# ===================================================================
# TestIssueAndScanLinkage
# ===================================================================


class TestIssueAndScanLinkage:
    def test_list_for_issue_includes_created_review(self, client: TestClient) -> None:
        body = _create_body()
        create_resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=body
        )
        review_id = create_resp.json()["id"]

        resp = client.get(_issue_reviews_url("issue-001"))
        assert resp.status_code == 200
        payload = resp.json()
        assert payload["total"] == 1
        assert len(payload["items"]) == 1
        assert payload["items"][0]["id"] == review_id

    def test_list_for_scan_includes_created_review(self, client: TestClient) -> None:
        body = _create_body()
        create_resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=body
        )
        review_id = create_resp.json()["id"]

        resp = client.get(_scan_reviews_url("scan-001"))
        assert resp.status_code == 200
        payload = resp.json()
        assert payload["total"] == 1
        assert len(payload["items"]) == 1
        assert payload["items"][0]["id"] == review_id


# ===================================================================
# TestPartialUpdates
# ===================================================================


class TestPartialUpdates:
    def test_patch_notes_and_reviewer(self, client: TestClient) -> None:
        body = _create_body()
        create_resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=body
        )
        review_id = create_resp.json()["id"]

        updated = _patch(
            client,
            review_id,
            {"review_notes": "Reviewed manually.", "reviewer_id": "reviewer-1"},
        )
        assert updated["review_notes"] == "Reviewed manually."
        assert updated["reviewer_id"] == "reviewer-1"

    def test_patch_resolution(self, client: TestClient) -> None:
        body = _create_body()
        create_resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=body
        )
        review_id = create_resp.json()["id"]

        updated = _patch(
            client, review_id, {"resolution": "Added aria-label to button."}
        )
        assert updated["resolution"] == "Added aria-label to button."

    def test_patch_preserves_created_fields(self, client: TestClient) -> None:
        body = _create_body()
        create_resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=body
        )
        review_id = create_resp.json()["id"]

        _patch(client, review_id, {"review_notes": "Note.", "resolution": "Fixed."})
        resp = client.get(_review_url(review_id))
        assert resp.status_code == 200
        review = resp.json()
        assert review["refusal_reason"] == body["refusal_reason"]
        assert review["missing_evidence"] == body["missing_evidence"]
        assert review["review_notes"] == "Note."
        assert review["resolution"] == "Fixed."


# ===================================================================
# TestLifecycleTransitions
# ===================================================================


class TestLifecycleTransitions:
    def test_valid_transition_pending_to_in_progress(self, client: TestClient) -> None:
        body = _create_body()
        create_resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=body
        )
        review_id = create_resp.json()["id"]

        updated = _status_transition(
            client, review_id, "in_progress", actor_id="reviewer-1"
        )
        assert updated["status"] == "in_progress"
        assert updated["history"][-1]["action"] == "status_change:in_progress"

    def test_valid_transition_in_progress_to_resolved(self, client: TestClient) -> None:
        body = _create_body()
        create_resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=body
        )
        review_id = create_resp.json()["id"]

        _status_transition(client, review_id, "in_progress", actor_id="reviewer-1")
        updated = _status_transition(
            client,
            review_id,
            "resolved",
            note="Issue resolved with manual fix.",
        )
        assert updated["status"] == "resolved"
        assert updated["resolved_at"]
        assert updated["history"][-1]["action"] == "status_change:resolved"

    def test_valid_transition_pending_to_closed_creates_history(
        self, client: TestClient
    ) -> None:
        body = _create_body()
        create_resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=body
        )
        review_id = create_resp.json()["id"]

        updated = _status_transition(
            client,
            review_id,
            "closed",
            actor_id="reviewer-1",
            note="No further action.",
        )
        assert updated["status"] == "closed"
        assert updated["history"][-1]["action"] == "status_change:closed"
        assert updated["history"][-1]["from_status"] == "pending"
        assert updated["history"][-1]["to_status"] == "closed"

    def test_invalid_transition_returns_400(self, client: TestClient) -> None:
        body = _create_body()
        create_resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=body
        )
        review_id = create_resp.json()["id"]

        resp = client.post(
            _status_url(review_id),
            params={"new_status": "resolved"},
            json={"note": None, "actor_id": None},
        )
        assert resp.status_code == 400
        assert "Invalid transition" in resp.json()["error"]["message"]

    def test_invalid_status_value_returns_400(self, client: TestClient) -> None:
        body = _create_body()
        create_resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=body
        )
        review_id = create_resp.json()["id"]

        resp = client.post(
            _status_url(review_id),
            params={"new_status": "bogus_status"},
            json={"note": None, "actor_id": None},
        )
        assert resp.status_code == 400
        assert "Invalid status:" in resp.json()["error"]["message"]

    def test_closed_terminal_blocks_further_transitions(self, client: TestClient) -> None:
        body = _create_body()
        create_resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=body
        )
        review_id = create_resp.json()["id"]

        _status_transition(client, review_id, "closed", actor_id="reviewer-1")

        resp = client.post(
            _status_url(review_id),
            params={"new_status": "pending"},
            json={"note": None, "actor_id": None},
        )
        assert resp.status_code == 400
        assert "Invalid transition" in resp.json()["error"]["message"]

    def test_closed_terminal_blocks_patch_status(self, client: TestClient) -> None:
        body = _create_body()
        create_resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=body
        )
        review_id = create_resp.json()["id"]

        _status_transition(client, review_id, "closed", actor_id="reviewer-1")

        resp = client.patch(_review_url(review_id), json={"status": "pending"})
        assert resp.status_code == 400
        assert "Status changes must use" in resp.json()["error"]["message"]

    def test_history_counts_transition_chain(self, client: TestClient) -> None:
        body = _create_body()
        create_resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=body
        )
        review_id = create_resp.json()["id"]

        _status_transition(client, review_id, "in_progress", actor_id="r1")
        _status_transition(client, review_id, "awaiting_evidence", actor_id="r2")
        _status_transition(client, review_id, "in_progress", actor_id="r1")
        _status_transition(client, review_id, "resolved", actor_id="r1")

        resp = client.get(_review_url(review_id))
        assert resp.status_code == 200
        review = resp.json()
        assert review["status"] == "resolved"
        assert len(review["history"]) == 5


# ===================================================================
# TestClosedStateTerminalBehaviour
# ===================================================================


class TestClosedStateTerminalBehaviour:
    def test_closed_does_not_allow_patch_status(self, client: TestClient) -> None:
        body = _create_body()
        create_resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=body
        )
        review_id = create_resp.json()["id"]

        _status_transition(client, review_id, "closed", actor_id="reviewer-1")

        resp = client.patch(
            _review_url(review_id), json={"status": "in_progress"}
        )
        assert resp.status_code == 400
        assert "Status changes must use" in resp.json()["error"]["message"]

    def test_closed_allows_patch_notes_and_resolution(self, client: TestClient) -> None:
        body = _create_body()
        create_resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=body
        )
        review_id = create_resp.json()["id"]

        _status_transition(
            client, review_id, "closed", actor_id="reviewer-1", note="Closed."
        )

        updated = _patch(
            client, review_id, {"review_notes": "Final note.", "resolution": "Done."}
        )
        assert updated["status"] == "closed"
        assert updated["review_notes"] == "Final note."
        assert updated["resolution"] == "Done."


# ===================================================================
# TestPaginationBoundaries
# ===================================================================


class TestPaginationBoundaries:
    def test_page_and_page_size_defaults(self, client: TestClient) -> None:
        body = _create_body()
        client.post("/api/v1/issues/issue-001/manual-reviews", json=body)

        resp = client.get(_issue_reviews_url("issue-001"))
        assert resp.status_code == 200
        payload = resp.json()
        assert payload["page"] == 1
        assert payload["page_size"] == 20
        assert payload["has_more"] is False

    def test_page_below_one_rejected(self, client: TestClient) -> None:
        resp = client.get(
            _issue_reviews_url("issue-001"), params={"page": 0}
        )
        assert resp.status_code == 422

    def test_page_size_below_one_rejected(self, client: TestClient) -> None:
        resp = client.get(
            _issue_reviews_url("issue-001"), params={"page_size": 0}
        )
        assert resp.status_code == 422

    def test_page_size_above_max_rejected(self, client: TestClient) -> None:
        resp = client.get(
            _issue_reviews_url("issue-001"), params={"page_size": 101}
        )
        assert resp.status_code == 422


# ===================================================================
# TestMissingRecords
# ===================================================================


class TestMissingRecords:
    def test_patch_missing_returns_404(self, client: TestClient) -> None:
        resp = client.patch(
            _review_url("missing-review"), json={"review_notes": "x"}
        )
        assert resp.status_code == 404

    def test_status_transition_missing_returns_404(self, client: TestClient) -> None:
        resp = client.post(
            _status_url("missing-review"),
            params={"new_status": "in_progress"},
            json={"note": None, "actor_id": None},
        )
        assert resp.status_code == 404

    def test_issue_list_empty_returns_empty_items(self, client: TestClient) -> None:
        resp = client.get(_issue_reviews_url("no-issue"))
        assert resp.status_code == 200
        assert resp.json()["total"] == 0
        assert resp.json()["items"] == []


# ===================================================================
# TestRefusalInformationRoundTrip
# ===================================================================


class TestRefusalInformationRoundTrip:
    def test_refusal_fields_persist_and_return(self, client: TestClient) -> None:
        body = _create_body()
        create_resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=body
        )
        review_id = create_resp.json()["id"]

        resp = client.get(_review_url(review_id))
        assert resp.status_code == 200
        review = resp.json()
        assert review["category"] == "refused"
        assert review["refusal_reason"] == body["refusal_reason"]
        assert review["missing_evidence"] == body["missing_evidence"]
        assert review["affected_elements"] == body["affected_elements"]
        assert review["recommended_action"] == body["recommended_action"]
        assert review["verification_requirements"] == body["verification_requirements"]


# ===================================================================
# TestPendingCount
# ===================================================================


class TestPendingCount:
    def test_pending_count_reflects_open_record(self, client: TestClient) -> None:
        body = _create_body()
        client.post("/api/v1/issues/issue-001/manual-reviews", json=body)

        resp = client.get(_pending_count_url())
        assert resp.status_code == 200
        assert resp.json() == 1

    def test_pending_count_does_not_count_closed(self, client: TestClient) -> None:
        body = _create_body()
        create_resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=body
        )
        review_id = create_resp.json()["id"]

        _status_transition(client, review_id, "closed", actor_id="reviewer-1")

        resp = client.get(_pending_count_url())
        assert resp.status_code == 200
        assert resp.json() == 0


# ===================================================================
# TestUnauthorizedRequests
# ===================================================================


class TestUnauthorizedRequests:
    def test_post_requires_token_when_configured(self, token_client: TestClient) -> None:
        body = _create_body()
        resp = token_client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=body
        )
        assert resp.status_code == 401
        assert resp.headers.get("www-authenticate", "").lower().startswith("bearer")

    def test_create_with_valid_token_succeeds(self, token_client: TestClient) -> None:
        body = _create_body()
        resp = token_client.post(
            "/api/v1/issues/issue-001/manual-reviews",
            json=body,
            headers={"Authorization": "Bearer test-token"},
        )
        assert resp.status_code == 201
        review = resp.json()
        assert review["id"]

    def test_get_requires_token_when_configured(self, token_client: TestClient) -> None:
        resp = token_client.get(_review_url("some-review"))
        assert resp.status_code == 401

    def test_health_is_exempt_from_token(self, token_client: TestClient) -> None:
        resp = token_client.get("/api/v1/health")
        assert resp.status_code == 200


# ===================================================================
# TestPersistenceAcrossRestart
# ===================================================================


class TestPersistenceAcrossRestart:
    def test_review_persists_after_database_restart(self, tmp_path: Any) -> None:
        settings = build_settings(tmp_path)

        # First session: create, transition, dispose.
        _prepare_database(settings)
        app = build_test_app(settings)
        with TestClient(app) as c:
            body = _create_body()
            resp = c.post("/api/v1/issues/issue-001/manual-reviews", json=body)
            assert resp.status_code == 201
            review_id = resp.json()["id"]

            transitions = [
                ("in_progress", "r1"),
                ("awaiting_evidence", "r2"),
                ("in_progress", "r1"),
                ("resolved", "r1"),
            ]
            for status, actor in transitions:
                resp = c.post(
                    _status_url(review_id),
                    params={"new_status": status},
                    json={"note": None, "actor_id": actor},
                )
                assert resp.status_code == 200, resp.text

            final = c.get(_review_url(review_id))
            assert final.status_code == 200
            payload = final.json()
            assert payload["status"] == "resolved"
            assert len(payload["history"]) == 5

        # Second session: fresh app connects to the same SQLite file.
        settings2 = build_settings(tmp_path)
        app2 = build_test_app(settings2)
        with TestClient(app2) as c2:
            resp = c2.get(_review_url(review_id))
            assert resp.status_code == 200
            payload = resp.json()
            assert payload["status"] == "resolved"
            assert len(payload["history"]) == 5
            for h in payload["history"]:
                assert h["from_status"] is not None or h["action"] == "created"


# ===================================================================
# TestAuditHistoryConsistency
# ===================================================================


class TestAuditHistoryConsistency:
    def test_close_via_status_endpoint_creates_history_entry(
        self, client: TestClient
    ) -> None:
        body = _create_body()
        create_resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=body
        )
        review_id = create_resp.json()["id"]

        updated = _status_transition(
            client,
            review_id,
            "closed",
            actor_id="reviewer-1",
            note="Reviewed and closed.",
            closed_reason="No further action needed.",
        )

        assert updated["status"] == "closed"
        assert updated["closed_reason"] == "No further action needed."
        assert updated["history"][-1]["action"] == "status_change:closed"
        assert updated["history"][-1]["from_status"] == "pending"
        assert updated["history"][-1]["to_status"] == "closed"
        close_details = updated["history"][-1]["details"]
        assert close_details.get("closed_reason") == "No further action needed."

    def test_close_via_patch_does_not_create_history_bypass(
        self, client: TestClient
    ) -> None:
        """Setting closed_reason through PATCH does not create a status-transition
        history entry and does not change the review's status. PATCH only updates
        fields; a terminal close still records a transition only when it goes
        through the status endpoint.
        """
        body = _create_body()
        create_resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=body
        )
        review_id = create_resp.json()["id"]

        updated = _patch(
            client, review_id, {"closed_reason": "Closed via patch."}
        )
        # closed_reason is stored, but the review is not silently closed.
        assert updated["status"] == "pending"
        assert updated["closed_reason"] == "Closed via patch."

        # History still contains only the creation entry — no terminal transition
        # appended.
        history_resp = client.get(_review_url(review_id))
        assert history_resp.status_code == 200
        history_payload = history_resp.json()
        assert len(history_payload["history"]) == 1
        assert history_payload["history"][0]["action"] == "created"

    def test_status_endpoint_preserves_refusal_fields_after_close(
        self, client: TestClient
    ) -> None:
        body = _create_body()
        create_resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=body
        )
        review_id = create_resp.json()["id"]

        _status_transition(
            client,
            review_id,
            "closed",
            actor_id="reviewer-1",
            note="Closed.",
            closed_reason="Refused due to insufficient evidence.",
        )

        resp = client.get(_review_url(review_id))
        assert resp.status_code == 200
        review = resp.json()
        assert review["status"] == "closed"
        assert review["closed_reason"] == "Refused due to insufficient evidence."
        assert review["refusal_reason"] == body["refusal_reason"]
        assert review["missing_evidence"] == body["missing_evidence"]


# ===================================================================
# TestPhase5C2Regressions
# ===================================================================


class TestPhase5C2Regressions:
    def test_get_returns_populated_history(self, client: TestClient) -> None:
        create_resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=_create_body()
        )
        assert create_resp.status_code == 201
        review_id = create_resp.json()["id"]

        _status_transition(client, review_id, "in_progress", actor_id="rev-1", note="Start")

        get_resp = client.get(_review_url(review_id))
        assert get_resp.status_code == 200
        data = get_resp.json()
        assert data["status"] == "in_progress"
        assert len(data["history"]) == 2
        assert [h["action"] for h in data["history"]] == [
            "created",
            "status_change:in_progress",
        ]

    def test_multiple_sequential_transitions(self, client: TestClient) -> None:
        create_resp = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=_create_body()
        )
        review_id = create_resp.json()["id"]

        chain = [
            ("in_progress", "r1"),
            ("awaiting_evidence", "r2"),
            ("in_progress", "r1"),
            ("resolved", "r1"),
            ("closed", "r3"),
        ]
        for target_status, actor in chain:
            resp_data = _status_transition(
                client, review_id, target_status, actor_id=actor
            )
            assert resp_data["status"] == target_status

        final = client.get(_review_url(review_id)).json()
        assert final["status"] == "closed"
        assert len(final["history"]) == 6
        assert [h["to_status"] for h in final["history"]] == [
            "pending",
            "in_progress",
            "awaiting_evidence",
            "in_progress",
            "resolved",
            "closed",
        ]

    def test_history_after_reopening_database_session(self, tmp_path: Any) -> None:
        settings1 = build_settings(tmp_path)
        _prepare_database(settings1)
        app1 = build_test_app(settings1)

        with TestClient(app1) as c1:
            review_id = c1.post(
                "/api/v1/issues/issue-001/manual-reviews", json=_create_body()
            ).json()["id"]
            _status_transition(c1, review_id, "in_progress", actor_id="r1")
            _status_transition(c1, review_id, "resolved", actor_id="r2")

        settings2 = build_settings(tmp_path)
        app2 = build_test_app(settings2)
        with TestClient(app2) as c2:
            resp = c2.get(_review_url(review_id))
            assert resp.status_code == 200
            data = resp.json()
            assert data["status"] == "resolved"
            assert len(data["history"]) == 3
            assert [h["to_status"] for h in data["history"]] == [
                "pending",
                "in_progress",
                "resolved",
            ]

    def test_failed_transition_rollback_leaves_history_unchanged(
        self, client: TestClient
    ) -> None:
        review_id = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=_create_body()
        ).json()["id"]

        bad_resp = client.post(
            _status_url(review_id),
            params={"new_status": "resolved", "actor_id": "r1"},
        )
        assert bad_resp.status_code == 400

        after = client.get(_review_url(review_id)).json()
        assert after["status"] == "pending"
        assert len(after["history"]) == 1
        assert after["history"][0]["action"] == "created"

    def test_newly_created_record_history_and_unloaded_from_model(
        self, client: TestClient
    ) -> None:
        from app.models.manual_review import ManualReview
        from app.schemas.manual_review import ManualReviewRead

        created = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=_create_body()
        ).json()
        assert len(created["history"]) == 1
        assert created["history"][0]["action"] == "created"
        assert created["history"][0]["from_status"] is None

        bare_model = ManualReview(
            id="mr-bare",
            issue_id="issue-001",
            scan_id="scan-001",
            repair_id=None,
            rule_id="button-name",
            status="pending",
            category="refused",
            refusal_reason="Missing evidence",
            missing_evidence_json="[]",
            affected_elements_json="[]",
            recommended_action="Add label",
            verification_requirements_json="[]",
            created_at="2026-12-17T00:00:00+00:00",
            updated_at="2026-12-17T00:00:00+00:00",
        )
        read = ManualReviewRead.from_model(bare_model)
        assert read.history == []

    def test_response_serialization_after_updates(self, client: TestClient) -> None:
        review_id = client.post(
            "/api/v1/issues/issue-001/manual-reviews", json=_create_body()
        ).json()["id"]
        _status_transition(client, review_id, "in_progress", actor_id="rev-1")

        patched = _patch(
            client,
            review_id,
            {
                "review_notes": "Verified icon purpose",
                "reviewer_id": "rev-2",
                "resolution": "Added aria-label",
            },
        )
        assert patched["status"] == "in_progress"
        assert patched["review_notes"] == "Verified icon purpose"
        assert patched["reviewer_id"] == "rev-2"
        assert patched["resolution"] == "Added aria-label"
        assert len(patched["history"]) == 2
        assert [h["to_status"] for h in patched["history"]] == [
            "pending",
            "in_progress",
        ]

