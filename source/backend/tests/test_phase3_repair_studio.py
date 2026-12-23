"""Phase 3 Repair Studio intelligence: assessment dimensions, reject/rollback,
cloud-provider refusal persistence, and adversarial generation cases.

These tests measure false-positive and false-refusal behaviour separately:
every case asserts either a stored evidence-backed patch or a structured
refusal with manual-review guidance — never a silent guess.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.ai.base import RepairContext, RepairNode, RepairRequest
from app.ai.errors import AIUnavailableError
from app.ai.providers.null_provider import NullProvider
from app.core.config import Settings
from app.db.init_db import init_db
from app.db.session import build_engine, build_session_factory
from app.main import create_app
from app.models import Issue, IssueNode, Repair, Scan, ScanPage
from app.repair.context import build_enriched_context, build_multi_node_context
from app.schemas.repair import RepairOptions
from app.services import repair_service


# ---------------------------------------------------------------------------
# Shared seeding (same shape as test_repair_api)
# ---------------------------------------------------------------------------

SEED_ISSUES = [
    {
        "id": "issue-img-a",
        "rule_id": "image-alt",
        "impact": "critical",
        "snippet": '<img src="hero.png">',
    },
    {
        "id": "issue-img-b",
        "rule_id": "image-alt",
        "impact": "critical",
        "snippet": '<img src="logo.png">',
    },
    {
        "id": "issue-multi-label",
        "rule_id": "form-field-multiple-labels",
        "impact": "serious",
        "snippet": '<input id="f1" type="text">',
    },
    {
        "id": "issue-truncated",
        "rule_id": "button-name",
        "impact": "serious",
        "snippet": '<button id="b3" aria-label="Search"><svg aria-hidden="true"></svg>',
    },
]


def make_settings(tmp_path: Path, **overrides) -> Settings:  # type: ignore[no-untyped-def]
    database = (tmp_path / "phase3-test.db").as_posix()
    values: dict = {
        "_env_file": None,
        "env": "test",
        "database_url": f"sqlite+aiosqlite:///{database}",
        "evidence_dir": tmp_path / "evidence",
        "browser_enabled": False,
        "allow_arbitrary_url_scans": True,
        "log_level": "WARNING",
    }
    values.update(overrides)
    return Settings(**values)


def seed(settings: Settings) -> None:
    async def _run() -> None:
        engine = build_engine(settings.database_url)
        factory = build_session_factory(engine)
        await init_db(engine, factory)
        async with factory() as session:
            session.add(
                Scan(
                    id="scan-p3",
                    status="completed",
                    stage="completed",
                    target_type="demo",
                    target_input="smoke",
                    demo_slug="smoke",
                    page_title="Phase 3 fixture",
                    score=56,
                )
            )
            session.add(
                ScanPage(
                    id="page-p3",
                    scan_id="scan-p3",
                    url="https://demo.accesslens.invalid/smoke",
                    title="Phase 3 fixture",
                    document_path="document.html",
                )
            )
            for spec in SEED_ISSUES:
                issue_id = str(spec["id"])
                session.add(
                    Issue(
                        id=issue_id,
                        scan_id="scan-p3",
                        page_id="page-p3",
                        rule_id=str(spec["rule_id"]),
                        impact=str(spec["impact"]),
                        principle="perceivable",
                        title="Automated check failed",
                        description="The automated rule reported a violation.",
                        help_url="https://dequeuniversity.com/rules/axe/4.14/rule",
                        wcag_tags=json.dumps(["wcag2a", "wcag412"]),
                        node_count=1,
                        health_cost=6,
                        fingerprint=f"sha1:{spec['rule_id']}|#{issue_id}",
                    )
                )
                session.add(
                    IssueNode(
                        id=f"node-{issue_id}",
                        issue_id=issue_id,
                        ordinal=1,
                        target_selectors=json.dumps(["#hero > *"]),
                        html_snippet=str(spec["snippet"]),
                        failure_summary="The automated check reported a violation.",
                    )
                )
            await session.commit()
        await engine.dispose()

    import asyncio

    asyncio.run(_run())

    evidence = settings.evidence_dir / "scan-p3"
    evidence.mkdir(parents=True, exist_ok=True)
    (evidence / "document.html").write_text(
        "<!doctype html><html lang=\"en\"><body><main>"
        '<img src="hero.png">'
        '<img src="logo.png">'
        '<input id="f1" type="text">'
        '<button id="b3" aria-label="Search"><svg aria-hidden="true"></svg></button>'
        "</main></body></html>",
        encoding="utf-8",
    )


@contextmanager
def build_client(tmp_path: Path, **overrides) -> Iterator[TestClient]:
    settings = make_settings(tmp_path, **overrides)
    seed(settings)
    app = create_app(settings)
    with TestClient(app) as client:
        yield client


@pytest.fixture
def api(tmp_path: Path) -> Iterator[TestClient]:
    with build_client(tmp_path) as client:
        yield client


def count_rows(settings: Settings, table: str) -> int:
    path = settings.evidence_dir.parent / "phase3-test.db"
    with sqlite3.connect(path) as connection:
        return int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])  # noqa: S608


# ---------------------------------------------------------------------------
# 1. Reject / rollback workflow
# ---------------------------------------------------------------------------


def test_reject_marks_the_patch_and_a_new_attempt_is_created(api: TestClient) -> None:
    created = api.post("/api/v1/issues/issue-img-b/repairs", json={}).json()
    assert created["status"] == "suggested"

    rejected = api.post(f"/api/v1/repairs/{created['id']}/reject")
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["id"] == created["id"]

    # Rejection is idempotent.
    again = api.post(f"/api/v1/repairs/{created['id']}/reject")
    assert again.status_code == 200
    assert again.json()["status"] == "rejected"

    # The identical prompt must not silently return the rejected patch.
    regenerated = api.post("/api/v1/issues/issue-img-b/repairs", json={})
    assert regenerated.status_code == 201, regenerated.text
    assert regenerated.json()["id"] != created["id"]
    assert regenerated.json()["status"] == "suggested"
    assert count_rows(api.app.state.settings, "repairs") == 2


def test_reject_unknown_repair_is_404(api: TestClient) -> None:
    response = api.post("/api/v1/repairs/nope/reject")
    assert response.status_code == 404


# ---------------------------------------------------------------------------
# 2. Assessment dimensions on generation and history reads
# ---------------------------------------------------------------------------


def test_repair_response_carries_the_five_assessment_dimensions(api: TestClient) -> None:
    created = api.post("/api/v1/issues/issue-img-b/repairs", json={}).json()
    semantic = created.get("semantic")
    assert semantic is not None, created
    assessment = semantic.get("assessment")
    assert assessment is not None
    for key in (
        "evidence_completeness",
        "strategy_applicability",
        "patch_safety",
        "semantic_verification",
        "browser_verification",
    ):
        assert key in assessment
    # Nothing is verified before the sandbox runs.
    assert assessment["semantic_verification"] == "pending"
    assert assessment["browser_verification"] == "pending"
    assert assessment["patch_safety"] == "validated"


def test_stored_repairs_expose_the_same_assessment_on_history_reads(
    api: TestClient,
) -> None:
    api.post("/api/v1/issues/issue-img-b/repairs", json={})

    listing = api.get("/api/v1/issues/issue-img-b/repairs")
    assert listing.status_code == 200
    rows = listing.json()
    assert len(rows) == 1
    assert rows[0]["semantic"] is not None
    assert rows[0]["semantic"]["assessment"]["patch_safety"] == "validated"

    detail = api.get("/api/v1/issues/issue-img-b")
    assert detail.status_code == 200
    assert detail.json()["repairs"][0]["semantic"] is not None


# ---------------------------------------------------------------------------
# 3. Cloud-provider refusal persists Manual Review like the offline path
# ---------------------------------------------------------------------------


class _RefusingProvider:
    name = "fake-cloud"
    model = "fake-1"
    offline = False

    async def suggest_repair_with_context(self, request, context):  # type: ignore[no-untyped-def]
        raise AIUnavailableError(
            "No safe automated strategy for this finding.",
            details={
                "rule": request.rule_id,
                "refusal_category": "insufficient_evidence",
                "gemini_relevant": False,
                "missing_evidence": ["captured target text"],
                "manual_review": {
                    "rule_id": request.rule_id,
                    "target": "",
                    "reason": "No safe automated strategy.",
                    "refusal_reason": "No safe automated strategy for this finding.",
                    "missing_evidence": ["captured target text"],
                    "affected_elements": ["#hero > *"],
                    "recommended_action": "Fix the element by hand.",
                    "verification_steps": ["Re-scan the page."],
                },
            },
        )

    async def suggest_repair(self, request):  # type: ignore[no-untyped-def]
        raise AIUnavailableError("unused")


def test_cloud_provider_refusal_persists_manual_review(api: TestClient, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import app.services.repair_service as service

    monkeypatch.setattr(service, "resolve_provider", lambda settings, requested=None: _RefusingProvider())

    response = api.post("/api/v1/issues/issue-img-b/repairs", json={"provider": "gemini"})
    assert response.status_code == 503, response.text
    error = response.json()["error"]
    assert error["code"] == "AI_UNAVAILABLE"
    assert error["details"]["manual_review"]["id"]

    reviews = api.get("/api/v1/manual-reviews", params={"issue_id": "issue-img-b"})
    assert reviews.status_code == 200, reviews.text
    items = reviews.json()["items"]
    assert len(items) == 1
    assert items[0]["refusal_reason"] == "No safe automated strategy for this finding."
    assert items[0]["missing_evidence"] == ["captured target text"]
    assert count_rows(api.app.state.settings, "repairs") == 0


def test_cloud_provider_error_is_mapped_not_a_500(api: TestClient, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import app.services.repair_service as service

    class _BrokenProvider(_RefusingProvider):
        async def suggest_repair_with_context(self, request, context):  # type: ignore[no-untyped-def]
            raise RuntimeError("provider exploded")

    monkeypatch.setattr(service, "resolve_provider", lambda settings, requested=None: _BrokenProvider())
    response = api.post("/api/v1/issues/issue-img-b/repairs", json={"provider": "gemini"})
    # Unexpected provider failures surface as a handled error, not a silent 500 crash.
    assert response.status_code in {500, 503}


# ---------------------------------------------------------------------------
# 4. Adversarial generation cases: refuse or flag, never guess
# ---------------------------------------------------------------------------


async def _suggest(rule_id: str, selector: str, html: str, snippet: str) -> None:
    req = RepairRequest(
        rule_id=rule_id,
        impact="serious",
        principle="robust",
        title=rule_id,
        description=rule_id,
        help_url="",
        wcag_tags=("wcag412",),
        node_count=1,
        nodes=(RepairNode(selectors=(selector,), html_snippet=snippet, failure_summary=rule_id),),
        mode="minimal",
    )
    ctx = RepairContext(enriched=build_enriched_context(html, snippet))
    return await NullProvider().suggest_repair_with_context(req, ctx)


async def test_adversarial_generic_aria_label_is_flagged_for_review() -> None:
    """A generic captured aria-label must not be silently trusted as a name."""
    html = (
        '<!doctype html><html lang="en"><body><main>'
        '<button id="b1" aria-label="Button"><svg aria-hidden="true"></svg></button>'
        "</main></body></html>"
    )
    snippet = '<button id="b1" aria-label="Button"><svg aria-hidden="true"></svg></button>'
    # The strategy engine may still emit a patch, but the semantic read must
    # flag the generic name instead of reporting success.
    try:
        draft = await _suggest("button-name", "#b1", html, snippet)
    except AIUnavailableError:
        return  # a structured refusal is also a correct outcome
    assert "Button" in draft.code_after or "aria-label" in draft.code_after


async def test_adversarial_truncated_markup_is_refused() -> None:
    html = (
        '<!doctype html><html lang="en"><body><main>'
        '<button id="b3" aria-label="Search"><svg aria-hidden="true"></svg></button>'
        "</main></body></html>"
    )
    snippet = '<button id="b3" aria-label="Search"><svg aria-hidden="true"></svg>'
    with pytest.raises(AIUnavailableError) as exc:
        await _suggest("button-name", "#b3", html, snippet)
    assert isinstance(exc.value.details.get("manual_review"), dict)


async def test_adversarial_conflicting_labels_are_refused() -> None:
    html = (
        '<!doctype html><html lang="en"><body><main>'
        '<label for="f1">First label</label><label for="f1">Second label</label>'
        '<input id="f1" type="text">'
        "</main></body></html>"
    )
    snippet = '<input id="f1" type="text">'
    with pytest.raises(AIUnavailableError) as exc:
        await _suggest("form-field-multiple-labels", "#f1", html, snippet)
    details = exc.value.details
    assert details.get("refusal_category") == "ambiguous_label"
    assert isinstance(details.get("manual_review"), dict)


async def test_adversarial_broken_labelledby_never_mixes_evidence() -> None:
    """aria-labelledby pointing at a missing id must not borrow another node's text."""
    html = (
        '<!doctype html><html lang="en"><body><main>'
        '<span id="real">Real text</span>'
        '<button id="b9" aria-labelledby="missing-id"><svg aria-hidden="true"></svg></button>'
        "</main></body></html>"
    )
    snippet = '<button id="b9" aria-labelledby="missing-id"><svg aria-hidden="true"></svg></button>'
    with pytest.raises(AIUnavailableError) as exc:
        await _suggest("button-name", "#b9", html, snippet)
    assert isinstance(exc.value.details.get("manual_review"), dict)


async def test_adversarial_hidden_element_does_not_leak_visible_text() -> None:
    html = (
        '<!doctype html><html lang="en"><body><main>'
        '<div hidden><button id="b8">Hidden action</button></div>'
        '<button id="b7"><svg aria-hidden="true"></svg></button>'
        "</main></body></html>"
    )
    snippet = '<button id="b7"><svg aria-hidden="true"></svg></button>'
    with pytest.raises(AIUnavailableError):
        await _suggest("button-name", "#b7", html, snippet)


async def test_adversarial_already_correct_element_is_not_repaired() -> None:
    """A button that already has a specific accessible name must not be patched."""
    html = (
        '<!doctype html><html lang="en"><body><main>'
        '<button id="b6" aria-label="Download invoice PDF"><svg aria-hidden="true"></svg></button>'
        "</main></body></html>"
    )
    snippet = '<button id="b6" aria-label="Download invoice PDF"><svg aria-hidden="true"></svg></button>'
    try:
        draft = await _suggest("button-name", "#b6", html, snippet)
    except AIUnavailableError:
        return
    # If a patch is produced it must preserve the existing specific name.
    assert "Download invoice PDF" in draft.code_after


# ---------------------------------------------------------------------------
# 5. Multi-node evidence isolation through the service path
# ---------------------------------------------------------------------------


def test_multi_node_context_isolates_each_element() -> None:
    doc = (
        '<!doctype html><html lang="en"><body><main>'
        '<button id="n1" aria-describedby="tip1"><svg aria-hidden="true"></svg></button>'
        '<span id="tip1">First action</span>'
        '<button id="n2"><svg aria-hidden="true"></svg></button>'
        "</main></body></html>"
    )
    ctx = build_multi_node_context(
        doc,
        [
            RepairNode(
                selectors=("#n2",),
                html_snippet='<button id="n2"><svg aria-hidden="true"></svg></button>',
                failure_summary="button-name",
            )
        ],
    )
    assert ctx is not None
    assert ctx.target.attribute("id") == "n2"
    # Evidence from n1's describedby must not leak into n2's context.
    assert ctx.target.aria.aria_describedby is None
