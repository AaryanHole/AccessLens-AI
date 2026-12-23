"""Phase 3 API contract: issue detail, explanations, cache and failure paths.

The fixtures seed real SQLite rows through the application's own schema, so these
tests exercise the persisted path without Chromium or a network call.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.ai.base import ExplanationDraft
from app.core.config import Settings
from app.db.init_db import init_db
from app.db.session import build_engine, build_session_factory
from app.main import create_app
from app.models import Issue, IssueNode, Scan, ScanPage

DEFAULT_ISSUES = [
    {"id": "issue-image", "rule_id": "image-alt", "impact": "critical"},
    {"id": "issue-contrast", "rule_id": "color-contrast", "impact": "serious"},
    {"id": "issue-twin-a", "rule_id": "label", "impact": "serious"},
    {"id": "issue-twin-b", "rule_id": "label", "impact": "serious"},
    {"id": "issue-lang", "rule_id": "html-has-lang", "impact": "serious"},
]

VALID_DRAFT = ExplanationDraft(
    summary="A meaningful image has no text alternative.",
    who_affected="People who use a screen reader cannot perceive the image.",
    what_happens="The image is announced without a description of its purpose.",
    why_matters="WCAG 1.1.1 requires a text alternative for meaningful images.",
    manual_test="Read the alternative text in the accessibility tree.",
)

EXPLANATION_FIELDS = ("summary", "who_affected", "what_happens", "why_matters", "manual_test")


def make_settings(tmp_path: Path, **overrides) -> Settings:  # type: ignore[no-untyped-def]
    database = (tmp_path / "explain-test.db").as_posix()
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


def seed(settings: Settings, issues: list[dict] | None = None) -> None:
    specs = DEFAULT_ISSUES if issues is None else issues

    async def _run() -> None:
        engine = build_engine(settings.database_url)
        factory = build_session_factory(engine)
        await init_db(engine, factory)
        async with factory() as session:
            session.add(
                Scan(
                    id="scan-1",
                    status="completed",
                    stage="completed",
                    target_type="demo",
                    target_input="smoke",
                    demo_slug="smoke",
                    page_title="Smoke fixture",
                    score=56,
                )
            )
            session.add(
                ScanPage(
                    id="page-1",
                    scan_id="scan-1",
                    url="https://demo.accesslens.invalid/smoke",
                    title="Smoke fixture",
                )
            )
            for spec in specs:
                issue_id = str(spec["id"])
                session.add(
                    Issue(
                        id=issue_id,
                        scan_id="scan-1",
                        page_id="page-1",
                        rule_id=str(spec["rule_id"]),
                        impact=str(spec.get("impact", "serious")),
                        principle=str(spec.get("principle", "perceivable")),
                        title=str(spec.get("title", "Automated check failed")),
                        description="The automated rule reported a violation.",
                        help_url="https://dequeuniversity.com/rules/axe/4.14/rule",
                        wcag_tags=json.dumps(["wcag2a", "wcag111"]),
                        node_count=1,
                        health_cost=6,
                        fingerprint=f"sha1:{spec['rule_id']}|#hero",
                    )
                )
                session.add(
                    IssueNode(
                        id=f"node-{issue_id}",
                        issue_id=issue_id,
                        ordinal=1,
                        target_selectors=json.dumps(["#hero > img"]),
                        html_snippet='<img src="hero.png">',
                        failure_summary="Element does not have an alt attribute",
                        bbox=json.dumps({"x": 1, "y": 2, "width": 3, "height": 4}),
                    )
                )
            await session.commit()
        await engine.dispose()

    asyncio.run(_run())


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


def count_rows(tmp_path: Path, table: str) -> int:
    with sqlite3.connect(tmp_path / "explain-test.db") as connection:
        return int(
            connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]  # noqa: S608
        )


def test_issue_detail_returns_nodes_and_scan_context(api: TestClient) -> None:
    response = api.get("/api/v1/issues/issue-image")
    assert response.status_code == 200, response.text

    body = response.json()
    assert body["rule_id"] == "image-alt"
    assert body["impact"] == "critical"
    assert body["scan"]["id"] == "scan-1"
    assert body["scan"]["page_title"] == "Smoke fixture"
    assert body["scan"]["score"] == 56
    assert body["explanation"] is None
    assert len(body["nodes"]) == 1
    assert body["nodes"][0]["target_selectors"] == ["#hero > img"]
    assert body["nodes"][0]["bbox"] == {"x": 1, "y": 2, "width": 3, "height": 4}


def test_unknown_issue_is_404(api: TestClient) -> None:
    response = api.get("/api/v1/issues/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"

    explain = api.post("/api/v1/issues/does-not-exist/explain")
    assert explain.status_code == 404
    assert explain.json()["error"]["code"] == "NOT_FOUND"


def test_null_provider_explains_every_issue_and_stores_one_row(api: TestClient) -> None:
    ids = ["issue-image", "issue-contrast", "issue-twin-a", "issue-lang"]

    for issue_id in ids:
        first = api.post(f"/api/v1/issues/{issue_id}/explain")
        assert first.status_code == 200, first.text
        body = first.json()
        assert body["provider"] == "null"
        assert body["model"] == "rulebook-v1"
        assert body["cached"] is False
        assert body["issue_id"] == issue_id
        assert body["latency_ms"] is not None
        for field in EXPLANATION_FIELDS:
            assert isinstance(body[field], str) and body[field].strip()

        second = api.post(f"/api/v1/issues/{issue_id}/explain", json={})
        assert second.status_code == 200
        assert second.json()["cached"] is True
        assert second.json()["id"] == body["id"]

    assert count_rows(api.app.state.settings.evidence_dir.parent, "explanations") == len(ids)


def test_regeneration_replaces_the_explanation_without_duplicating(api: TestClient) -> None:
    first = api.post("/api/v1/issues/issue-image/explain", json={"force": False}).json()
    second = api.post("/api/v1/issues/issue-image/explain", json={"force": True})

    assert second.status_code == 200
    body = second.json()
    assert body["cached"] is False
    assert body["id"] == first["id"], "one issue must keep one explanation row"
    assert count_rows(api.app.state.settings.evidence_dir.parent, "explanations") == 1


def test_gemini_without_a_key_is_unavailable_and_stores_nothing(api: TestClient) -> None:
    response = api.post("/api/v1/issues/issue-lang/explain", json={"provider": "gemini"})
    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "AI_UNAVAILABLE"
    assert "GEMINI_API_KEY" in error["details"]["setting"]
    assert count_rows(api.app.state.settings.evidence_dir.parent, "explanations") == 0


def test_invalid_provider_reply_is_422_and_not_stored(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import explain_service

    class UnsafeProvider:
        name = "gemini"
        model = "fake"
        offline = False

        async def explain(self, request):  # type: ignore[no-untyped-def]
            return ExplanationDraft(
                summary="<script>alert(1)</script>",
                who_affected=VALID_DRAFT.who_affected,
                what_happens=VALID_DRAFT.what_happens,
                why_matters=VALID_DRAFT.why_matters,
                manual_test=VALID_DRAFT.manual_test,
            )

    monkeypatch.setattr(
        explain_service, "resolve_provider", lambda settings, requested=None: UnsafeProvider()
    )

    response = api.post("/api/v1/issues/issue-lang/explain", json={"provider": "gemini"})
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "AI_INVALID_OUTPUT"
    assert "script_tag" in error["details"]["forbidden"]["summary"]
    assert count_rows(api.app.state.settings.evidence_dir.parent, "explanations") == 0


def test_identical_issue_is_served_from_the_ai_cache(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import explain_service

    class CountingProvider:
        name = "gemini"
        model = "fake-model"
        offline = False
        calls = 0

        async def explain(self, request):  # type: ignore[no-untyped-def]
            type(self).calls += 1
            return VALID_DRAFT

    monkeypatch.setattr(
        explain_service, "resolve_provider", lambda settings, requested=None: CountingProvider()
    )

    first = api.post("/api/v1/issues/issue-twin-a/explain", json={"provider": "gemini"})
    assert first.status_code == 200, first.text
    assert first.json()["cached"] is False

    second = api.post("/api/v1/issues/issue-twin-b/explain", json={"provider": "gemini"})
    assert second.status_code == 200, second.text
    assert second.json()["cached"] is True
    assert second.json()["issue_id"] == "issue-twin-b", "the cache serves a different issue"

    assert CountingProvider.calls == 1, "the second identical prompt must not reach the provider"
    root = api.app.state.settings.evidence_dir.parent
    assert count_rows(root, "ai_cache") == 1
    with sqlite3.connect(root / "explain-test.db") as connection:
        hits = connection.execute("SELECT hits FROM ai_cache").fetchone()[0]
    assert hits == 1


def test_daily_limit_blocks_cloud_calls_but_not_the_offline_provider(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import explain_service

    class CountingProvider:
        name = "gemini"
        model = "fake-model"
        offline = False
        calls = 0

        async def explain(self, request):  # type: ignore[no-untyped-def]
            type(self).calls += 1
            return VALID_DRAFT

    real_resolve = explain_service.resolve_provider

    def fake_resolve(settings, requested=None):  # type: ignore[no-untyped-def]
        if requested == "null":
            return real_resolve(settings, "null")
        return CountingProvider()

    monkeypatch.setattr(explain_service, "resolve_provider", fake_resolve)

    with build_client(tmp_path, ai_daily_call_limit=0) as client:
        blocked = client.post(
            "/api/v1/issues/issue-twin-a/explain", json={"provider": "gemini"}
        )
        assert blocked.status_code == 503
        assert blocked.json()["error"]["code"] == "AI_UNAVAILABLE"
        assert blocked.json()["error"]["details"]["limit"] == 0
        assert CountingProvider.calls == 0

        offline = client.post(
            "/api/v1/issues/issue-twin-a/explain", json={"provider": "null"}
        )
        assert offline.status_code == 200
        assert offline.json()["provider"] == "null"
