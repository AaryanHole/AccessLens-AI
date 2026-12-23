"""Phase 4 API contract: generation, idempotency, history and safe failures.

These tests use the real service, provider and database without Chromium. The
actual axe before/after runs live in ``test_verify_acceptance.py``.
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

from app.core.config import Settings
from app.db.init_db import init_db
from app.db.session import build_engine, build_session_factory
from app.main import create_app
from app.models import Issue, IssueNode, Repair, Scan, ScanPage

MISMATCH_BUTTON = (
    '<button type="button" class="model-selector" aria-expanded="false" '
    'aria-haspopup="listbox" aria-label="Change AI model" data-testid="chat.model">'
    '<span class="min-w-0 truncate">AI Chatbot</span>'
    '<svg aria-hidden="true" focusable="false"><path d="M6 7 12 13 17 7"></path></svg>'
    "</button>"
)

#: axe copies only part of a long start tag, so the stored snippet has no children.
MISMATCH_SNIPPET = (
    '<button type="button" class="model-sele..." aria-expanded="false" '
    'aria-haspopup="listbox" aria-label="Change AI model" data-testid="chat.mod...">'
)

ISSUES = [
    {"id": "issue-image", "rule_id": "image-alt", "impact": "critical", "snippet": '<img src="hero.png">'},
    {
        "id": "issue-mismatch",
        "rule_id": "label-content-name-mismatch",
        "impact": "serious",
        "snippet": MISMATCH_SNIPPET,
    },
    {
        "id": "issue-contrast",
        "rule_id": "color-contrast",
        "impact": "serious",
        "snippet": '<p class="muted">Low contrast</p>',
    },
    {"id": "issue-lang", "rule_id": "html-has-lang", "impact": "serious", "snippet": "<html>"},
    {"id": "issue-region", "rule_id": "region", "impact": "moderate", "snippet": "<div>Outside</div>"},
]


def make_settings(tmp_path: Path, **overrides) -> Settings:  # type: ignore[no-untyped-def]
    database = (tmp_path / "repair-test.db").as_posix()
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
                    document_path="document.html",
                )
            )
            for spec in ISSUES:
                issue_id = str(spec["id"])
                session.add(
                    Issue(
                        id=issue_id,
                        scan_id="scan-1",
                        page_id="page-1",
                        rule_id=str(spec["rule_id"]),
                        impact=str(spec["impact"]),
                        principle="perceivable",
                        title="Automated check failed",
                        description="The automated rule reported a violation.",
                        help_url="https://dequeuniversity.com/rules/axe/4.14/rule",
                        wcag_tags=json.dumps(["wcag2a", "wcag111", "wcag143"]),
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
                        target_selectors=json.dumps(["#hero > *"]),
                        html_snippet=str(spec["snippet"]),
                        failure_summary=(
                            "Element has insufficient color contrast of 1.6 "
                            "(foreground color: #cccccc, background color: #ffffff)."
                            if spec["rule_id"] == "color-contrast"
                            else "The automated check reported a violation."
                        ),
                    )
                )
            await session.commit()
        await engine.dispose()

    asyncio.run(_run())

    evidence = settings.evidence_dir / "scan-1"
    evidence.mkdir(parents=True, exist_ok=True)
    (evidence / "document.html").write_text(
        f"<html><body><main><div>{MISMATCH_BUTTON}</div></main></body></html>",
        encoding="utf-8",
    )


def insert_repair(settings: Settings, **overrides) -> str:
    values: dict = {
        "id": "repair-unsafe",
        "issue_id": "issue-image",
        "provider": "null",
        "model": "rulebook-v1",
        "prompt_hash": "unsafe-prompt",
        "patch_kind": "markup",
        "language": "html",
        "code_before": None,
        "code_after": "<script>alert(1)</script>",
        "diff": "",
        "rationale": "Unsafe test row.",
        "caveats": json.dumps(["test"]),
        "wcag_refs": json.dumps(["1.1.1"]),
        "status": "suggested",
    }
    values.update(overrides)

    async def _run() -> None:
        engine = build_engine(settings.database_url)
        factory = build_session_factory(engine)
        async with factory() as session:
            session.add(Repair(**values))
            await session.commit()
        await engine.dispose()

    asyncio.run(_run())
    return str(values["id"])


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
    path = settings.evidence_dir.parent / "repair-test.db"
    with sqlite3.connect(path) as connection:
        return int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])  # noqa: S608


def test_minimal_repair_is_stored_with_a_diff_and_caveats(api: TestClient) -> None:
    response = api.post("/api/v1/issues/issue-image/repairs", json={"mode": "minimal"})
    assert response.status_code == 201, response.text

    body = response.json()
    assert body["provider"] == "null"
    assert body["model"] == "rulebook-v1"
    assert body["patch_kind"] == "markup"
    assert body["language"] == "html"
    assert body["code_before"] == '<img src="hero.png">'
    assert 'alt=""' in body["code_after"]
    assert body["diff"].startswith("--- captured")
    assert "+++ patched" in body["diff"]
    assert body["rationale"]
    assert body["caveats"]
    assert "1.1.1" in body["wcag_refs"]
    assert body["status"] == "suggested"
    assert count_rows(api.app.state.settings, "repairs") == 1


def test_identical_prompt_returns_the_stored_repair_instead_of_duplicating(api: TestClient) -> None:
    first = api.post("/api/v1/issues/issue-image/repairs", json={"mode": "minimal"})
    assert first.status_code == 201
    second = api.post("/api/v1/issues/issue-image/repairs", json={"mode": "minimal"})

    assert second.status_code == 200, second.text
    assert second.json()["id"] == first.json()["id"]
    assert count_rows(api.app.state.settings, "repairs") == 1


def test_recommended_mode_is_a_separate_repair(api: TestClient) -> None:
    minimal = api.post("/api/v1/issues/issue-image/repairs", json={"mode": "minimal"}).json()
    recommended = api.post(
        "/api/v1/issues/issue-image/repairs", json={"mode": "recommended"}
    )
    assert recommended.status_code == 201, recommended.text

    body = recommended.json()
    assert body["id"] != minimal["id"]
    assert 'role="presentation"' in body["code_after"]
    assert count_rows(api.app.state.settings, "repairs") == 2


def test_a_shortened_snippet_is_rebuilt_from_the_captured_document(api: TestClient) -> None:
    response = api.post("/api/v1/issues/issue-mismatch/repairs", json={})
    assert response.status_code == 201, response.text

    body = response.json()
    assert body["provider"] == "null"
    assert body["patch_kind"] == "markup"
    assert body["code_before"] == MISMATCH_BUTTON
    assert 'aria-label="AI Chatbot"' in body["code_after"]
    assert "AI Chatbot</span>" in body["code_after"]
    assert "label-content-name-mismatch" not in body["rationale"]
    assert body["diff"].startswith("--- captured")


def test_a_shortened_snippet_without_a_document_is_unavailable(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    seed(settings)
    (settings.evidence_dir / "scan-1" / "document.html").unlink()

    app = create_app(settings)
    with TestClient(app) as client:
        response = client.post("/api/v1/issues/issue-mismatch/repairs", json={})

    assert response.status_code == 503, response.text
    assert response.json()["error"]["code"] == "AI_UNAVAILABLE"


def test_contrast_repair_is_a_css_patch_from_the_stored_failure_summary(api: TestClient) -> None:
    response = api.post("/api/v1/issues/issue-contrast/repairs", json={})
    assert response.status_code == 201, response.text

    body = response.json()
    assert body["language"] == "css"
    assert body["patch_kind"] == "css"
    assert "#hero > *" in body["code_after"]
    assert "#000000" in body["code_after"]
    assert "contrast" in body["rationale"].lower()


def test_repair_history_and_issue_detail_share_the_same_rows(api: TestClient) -> None:
    api.post("/api/v1/issues/issue-image/repairs", json={"mode": "minimal"})
    api.post("/api/v1/issues/issue-image/repairs", json={"mode": "recommended"})

    listing = api.get("/api/v1/issues/issue-image/repairs")
    assert listing.status_code == 200
    assert len(listing.json()) == 2

    detail = api.get("/api/v1/issues/issue-image").json()
    assert len(detail["repairs"]) == 2
    assert {item["status"] for item in detail["repairs"]} == {"suggested"}


def test_rules_outside_the_offline_rulebook_are_unavailable(api: TestClient) -> None:
    response = api.post("/api/v1/issues/issue-region/repairs", json={})
    assert response.status_code == 503, response.text
    error = response.json()["error"]
    assert error["code"] == "AI_UNAVAILABLE"
    assert "human review" in error["message"].lower()
    assert error["details"]["refusal_category"] == "unsafe_automatic_repair"
    assert error["details"]["gemini_relevant"] is False
    assert count_rows(api.app.state.settings, "repairs") == 0


def test_gemini_without_a_key_is_unavailable_and_stores_nothing(api: TestClient) -> None:
    response = api.post(
        "/api/v1/issues/issue-image/repairs",
        json={"provider": "gemini"},
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "AI_UNAVAILABLE"
    assert count_rows(api.app.state.settings, "repairs") == 0


def test_unknown_issue_and_repair_are_404(api: TestClient) -> None:
    missing_issue = api.post("/api/v1/issues/nope/repairs", json={})
    assert missing_issue.status_code == 404

    missing_repair = api.get("/api/v1/repairs/nope/verifications")
    assert missing_repair.status_code == 404


def test_verify_without_chromium_is_503_and_stores_no_attempt(api: TestClient) -> None:
    created = api.post("/api/v1/issues/issue-image/repairs", json={}).json()
    response = api.post(f"/api/v1/repairs/{created['id']}/verify")

    assert response.status_code == 503, response.text
    assert response.json()["error"]["code"] == "VERIFY_FAILED"
    assert count_rows(api.app.state.settings, "verifications") == 0


def test_sandbox_preview_without_chromium_is_503_and_applies_nothing(api: TestClient) -> None:
    created = api.post("/api/v1/issues/issue-image/repairs", json={}).json()
    response = api.post(f"/api/v1/repairs/{created['id']}/sandbox-preview")

    assert response.status_code == 503, response.text
    assert response.json()["error"]["code"] == "VERIFY_FAILED"
    assert "Chromium is not running" in response.json()["error"]["message"]
    assert count_rows(api.app.state.settings, "verifications") == 0


def test_sandbox_preview_rejects_an_unsafe_stored_patch(api: TestClient) -> None:
    repair_id = insert_repair(api.app.state.settings)
    response = api.post(f"/api/v1/repairs/{repair_id}/sandbox-preview")

    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "AI_INVALID_OUTPUT"


def test_sandbox_preview_of_an_unknown_repair_is_404(api: TestClient) -> None:
    response = api.post("/api/v1/repairs/nope/sandbox-preview")
    assert response.status_code == 404


# ---------------------------------------------------------------------------
# html-has-lang: the user confirms the language, the root tag is patched
# ---------------------------------------------------------------------------


def test_a_language_repair_requires_the_confirmed_language(api: TestClient) -> None:
    response = api.post("/api/v1/issues/issue-lang/repairs", json={})

    assert response.status_code == 400, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert error["details"]["reason"] == "language_required"
    assert "language" in error["message"].lower()
    assert count_rows(api.app.state.settings, "repairs") == 0


def test_a_language_repair_adds_the_confirmed_tag_to_the_root_element(
    api: TestClient,
) -> None:
    response = api.post(
        "/api/v1/issues/issue-lang/repairs", json={"language_tag": "pt-BR"}
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["patch_kind"] == "attribute"
    assert body["language"] == "html"
    assert body["code_before"] == "<html>"
    assert body["code_after"] == '<html lang="pt-BR">'
    assert body["diff"].startswith("--- captured")
    assert "+++ patched" in body["diff"]
    assert "pt-BR" in body["rationale"]
    assert body["caveats"]
    assert body["status"] == "suggested"
    assert count_rows(api.app.state.settings, "repairs") == 1


def test_each_confirmed_language_is_its_own_attempt(api: TestClient) -> None:
    english = api.post(
        "/api/v1/issues/issue-lang/repairs", json={"language_tag": "en"}
    )
    assert english.status_code == 201, english.text

    french = api.post(
        "/api/v1/issues/issue-lang/repairs", json={"language_tag": "fr"}
    )
    assert french.status_code == 201, french.text
    assert french.json()["id"] != english.json()["id"]
    assert french.json()["code_after"] == '<html lang="fr">'

    # The same confirmed language returns the stored patch instead of a duplicate.
    again = api.post("/api/v1/issues/issue-lang/repairs", json={"language_tag": "EN"})
    assert again.status_code == 200, again.text
    assert again.json()["id"] == english.json()["id"]
    assert count_rows(api.app.state.settings, "repairs") == 2


@pytest.mark.parametrize(
    ("tag", "status", "reason"),
    [
        ("", 400, "language_required"),
        ("   ", 400, "language_required"),
        ("english language", 422, "language_invalid"),
        ("en_US", 422, "language_invalid"),
        ("en--GB", 422, "language_invalid"),
        ("und", 422, "language_invalid"),
    ],
)
def test_an_invalid_or_empty_language_tag_is_rejected(
    api: TestClient, tag: str, status: int, reason: str
) -> None:
    response = api.post(
        "/api/v1/issues/issue-lang/repairs", json={"language_tag": tag}
    )

    assert response.status_code == status, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert error["details"]["reason"] == reason
    assert error["details"]["rule"] == "html-has-lang"
    assert count_rows(api.app.state.settings, "repairs") == 0


def test_the_captured_root_attributes_are_preserved(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    seed(settings)
    (settings.evidence_dir / "scan-1" / "document.html").write_text(
        '<!doctype html><html class="no-js" data-theme="dark">'
        "<body><main><p>Text</p></main></body></html>",
        encoding="utf-8",
    )

    app = create_app(settings)
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/issues/issue-lang/repairs", json={"language_tag": "es-419"}
        )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["code_before"] == '<html class="no-js" data-theme="dark">'
    assert body["code_after"] == (
        '<html class="no-js" data-theme="dark" lang="es-419">'
    )


def test_without_a_captured_document_the_stored_root_tag_is_used(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    seed(settings)
    (settings.evidence_dir / "scan-1" / "document.html").unlink()

    app = create_app(settings)
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/issues/issue-lang/repairs", json={"language_tag": "en"}
        )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["code_before"] == "<html>"
    assert body["code_after"] == '<html lang="en">'


def test_the_language_patch_passes_validation_before_the_sandbox(
    api: TestClient,
) -> None:
    created = api.post(
        "/api/v1/issues/issue-lang/repairs", json={"language_tag": "fr"}
    ).json()

    preview = api.post(f"/api/v1/repairs/{created['id']}/sandbox-preview")
    assert preview.status_code == 503, preview.text
    # A 503 means Chromium is off, not that the stored patch failed validation.
    assert preview.json()["error"]["code"] == "VERIFY_FAILED"


def test_a_stored_unsafe_patch_is_rejected_before_the_sandbox(api: TestClient) -> None:
    settings = api.app.state.settings
    repair_id = insert_repair(settings)
    response = api.post(f"/api/v1/repairs/{repair_id}/verify")

    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "AI_INVALID_OUTPUT"
    assert count_rows(settings, "verifications") == 0
