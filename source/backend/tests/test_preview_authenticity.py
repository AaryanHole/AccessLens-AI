"""Phase 6 exit gate: the Preview Repair pipeline is genuine, not a demo.

Every assertion reads the real ``POST /repairs/{id}/sandbox-preview`` response
from a real Chromium render. The ids, hashes, byte counts and DOM comparison must
describe an actual patch applied to an actual local copy — none of it may be a
fixture, a hard-coded picture, or a frontend-only simulation.

The scenarios are the adversarial ones §5 asks for: attribute-only, visible text,
ARIA-only, meta-viewport, multi-element, rejected, missing document, invalid
patch, identical documents, and sandbox failure.
"""

from __future__ import annotations

import asyncio
import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.init_db import init_db
from app.db.session import build_engine, build_session_factory
from app.main import create_app
from app.models import Issue, IssueNode, Repair, Scan, ScanPage

DOCUMENT = """<!doctype html>
<html>
  <head>
    <title>Preview authenticity fixture</title>
    <meta name="viewport" content="width=device-width, user-scalable=no">
    <style>
      body { font-family: system-ui, sans-serif; margin: 2rem; color: #111; background: #fff; }
      #low { color: #cccccc; }
    </style>
  </head>
  <body>
    <main>
      <h1>Preview authenticity fixture</h1>
      <button id="save" type="button">Save</button>
      <p id="low">Low contrast paragraph text.</p>
    </main>
  </body>
</html>
"""

SCAN_ID = "scan-auth"
PAGE_ID = "page-auth"
MISSING_PAGE_ID = "page-auth-missing"
RULESET = "wcag2a,wcag2aa,wcag21a,wcag21aa"

BUTTON_SNIPPET = '<button id="save" type="button">Save</button>'
LOW_SNIPPET = '<p id="low">Low contrast paragraph text.</p>'
VIEWPORT_SNIPPET = '<meta name="viewport" content="width=device-width, user-scalable=no">'

#: (issue_id, page_id, rule_id, selector, snippet) — one issue per adversarial case.
ISSUES = (
    ("issue-lang", PAGE_ID, "html-has-lang", "html", "<html>"),
    ("issue-aria", PAGE_ID, "button-name", "#save", BUTTON_SNIPPET),
    ("issue-text", PAGE_ID, "color-contrast", "#low", LOW_SNIPPET),
    ("issue-viewport", PAGE_ID, "meta-viewport", "meta[name=viewport]", VIEWPORT_SNIPPET),
    ("issue-multi", PAGE_ID, "color-contrast", "#low", LOW_SNIPPET),
    ("issue-noop", PAGE_ID, "button-name", "#save", BUTTON_SNIPPET),
    ("issue-badsel", PAGE_ID, "button-name", "#does-not-exist", '<button id="ghost">Ghost</button>'),
    ("issue-invalid", PAGE_ID, "color-contrast", "#low", LOW_SNIPPET),
    ("issue-rejected", PAGE_ID, "button-name", "#save", BUTTON_SNIPPET),
    ("issue-missing", MISSING_PAGE_ID, "html-has-lang", "html", "<html>"),
)


def seed(settings: Settings) -> None:
    directory = settings.evidence_dir / SCAN_ID
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "document.html").write_text(DOCUMENT, encoding="utf-8")

    async def _run() -> None:
        engine = build_engine(settings.database_url)
        factory = build_session_factory(engine)
        await init_db(engine, factory)
        async with factory() as session:
            session.add(
                Scan(
                    id=SCAN_ID,
                    status="completed",
                    stage="completed",
                    target_type="demo",
                    target_input="authenticity-fixture",
                    demo_slug="authenticity-fixture",
                    final_url="https://demo.accesslens.invalid/authenticity-fixture",
                    page_title="Preview authenticity fixture",
                    wcag_level="AA",
                    ruleset=RULESET,
                    viewport_json='{"width":1280,"height":800}',
                    axe_version="4.14.1",
                    score=70,
                )
            )
            session.add(
                ScanPage(
                    id=PAGE_ID,
                    scan_id=SCAN_ID,
                    url="https://demo.accesslens.invalid/authenticity-fixture",
                    final_url="https://demo.accesslens.invalid/authenticity-fixture",
                    title="Preview authenticity fixture",
                    document_path="document.html",
                    document_bytes=len(DOCUMENT.encode("utf-8")),
                )
            )
            # document_path points at a file that was never written: the sandbox
            # must fall back to a minimal shell instead of inventing a page.
            session.add(
                ScanPage(
                    id=MISSING_PAGE_ID,
                    scan_id=SCAN_ID,
                    url="https://demo.accesslens.invalid/authenticity-missing",
                    final_url="https://demo.accesslens.invalid/authenticity-missing",
                    title="Preview authenticity fixture (evidence lost)",
                    document_path="missing.html",
                )
            )
            for ordinal, (issue_id, page_id, rule_id, selector, snippet) in enumerate(
                ISSUES, start=1
            ):
                session.add(
                    Issue(
                        id=issue_id,
                        scan_id=SCAN_ID,
                        page_id=page_id,
                        rule_id=rule_id,
                        impact="serious",
                        principle="perceivable",
                        title=f"Adversarial preview case {rule_id}",
                        description=f"A stored finding for {rule_id}.",
                        help_url=f"https://dequeuniversity.com/rules/axe/4.14/{rule_id}",
                        wcag_tags=json.dumps(["wcag2aa"]),
                        node_count=1,
                        health_cost=6,
                        fingerprint=f"sha1:{rule_id}|{selector}|{ordinal}",
                    )
                )
                session.add(
                    IssueNode(
                        id=f"node-{issue_id}",
                        issue_id=issue_id,
                        ordinal=1,
                        target_selectors=json.dumps([selector]),
                        html_snippet=snippet,
                        failure_summary=f"{rule_id} found on {selector}.",
                    )
                )
            await session.commit()
        await engine.dispose()

    asyncio.run(_run())


def insert_repair(settings: Settings, **overrides) -> str:
    values: dict = {
        "id": "repair-auth",
        "issue_id": "issue-lang",
        "provider": "null",
        "model": "rulebook-v1",
        "prompt_hash": "authenticity-fixture",
        "patch_kind": "attribute",
        "language": "html",
        "code_before": "<html>",
        "code_after": '<html lang="en">',
        "diff": "",
        "rationale": "A manually seeded adversarial patch.",
        "caveats": json.dumps(["Test only."]),
        "wcag_refs": json.dumps(["3.1.1"]),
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


def _settings(tmp_path, name: str, *, browser: bool) -> Settings:
    return Settings(
        _env_file=None,
        env="test",
        database_url=f"sqlite+aiosqlite:///{(tmp_path / f'{name}.db').as_posix()}",
        evidence_dir=tmp_path / f"evidence-{name}",
        browser_enabled=browser,
        allow_arbitrary_url_scans=True,
        scan_timeout_s=90,
        verify_timeout_s=60,
        log_level="WARNING",
    )


@pytest.fixture(scope="module")
def live_client(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    directory = tmp_path_factory.mktemp("preview-authenticity")
    settings = _settings(directory, "live", browser=True)
    seed(settings)
    app = create_app(settings)
    with TestClient(app) as client:
        health = client.get("/api/v1/health").json()
        if health["browser"]["status"] != "running":
            pytest.skip(f"Chromium unavailable: {health['browser']['error']}")
        yield client


def _preview(client: TestClient, repair_id: str) -> dict:
    response = client.post(f"/api/v1/repairs/{repair_id}/sandbox-preview")
    assert response.status_code == 200, response.text
    return response.json()


def test_attribute_only_lang_preview_changes_dom_but_not_pixels(live_client: TestClient) -> None:
    """The reported 'identical pages' case: lang only, DOM genuinely differs."""
    body = _preview(
        live_client,
        insert_repair(live_client.app.state.settings, id="repair-lang-case"),
    )

    assert body["patch_kind"] == "attribute"
    assert body["selector"] is None
    assert body["patch_applied"] is True
    assert body["document_changed"] is True
    assert 'lang="en"' in body["after_html"]
    assert 'lang="en"' not in body["before_html"]

    # The DOM records the real change even though the pixels cannot move.
    assert body["dom_comparison"]["total_changes"] > 0
    assert body["dom_comparison"]["truncated"] is False
    assert body["visual_change_expected"] is False

    lang_change = [
        change
        for node in body["dom_comparison"]["changed_nodes"]
        for change in node["attributes"]
        if change["name"] == "lang"
    ]
    assert lang_change and lang_change[0]["before"] is None
    assert lang_change[0]["after"] == "en"


def test_hashes_and_patch_identity_are_derived_not_faked(live_client: TestClient) -> None:
    repair_id = insert_repair(live_client.app.state.settings, id="repair-hash-case")
    body = _preview(live_client, repair_id)

    assert body["patch_id"] and len(body["patch_id"]) == 16
    assert body["scan_id"] == SCAN_ID
    assert body["repair_id"] == repair_id
    assert body["preview_at"]
    assert body["browser_version"]

    # The hashes are the literal SHA-256 of the documents that were returned.
    assert body["before_hash"] == hashlib.sha256(body["before_html"].encode("utf-8")).hexdigest()
    assert body["after_hash"] == hashlib.sha256(body["after_html"].encode("utf-8")).hexdigest()
    assert body["before_hash"] != body["after_hash"]
    assert body["before_bytes"] == len(body["before_html"].encode("utf-8"))
    assert body["after_bytes"] == len(body["after_html"].encode("utf-8"))


def test_visible_text_change_is_flagged_as_visual(live_client: TestClient) -> None:
    body = _preview(
        live_client,
        insert_repair(
            live_client.app.state.settings,
            id="repair-text-case",
            issue_id="issue-text",
            patch_kind="markup",
            code_before=LOW_SNIPPET,
            code_after='<p id="low">Readable paragraph text.</p>',
        ),
    )

    assert body["patch_kind"] == "markup"
    assert body["selector"] == "#low"
    assert body["document_changed"] is True
    assert body["visual_change_expected"] is True
    assert "Readable paragraph text." in body["after_html"]
    assert "Low contrast paragraph text." in body["before_html"]

    changed = body["dom_comparison"]["changed_nodes"]
    assert any(node["text_before"] != node["text_after"] for node in changed)


def test_aria_only_change_touches_dom_without_pixels(live_client: TestClient) -> None:
    body = _preview(
        live_client,
        insert_repair(
            live_client.app.state.settings,
            id="repair-aria-case",
            issue_id="issue-aria",
            patch_kind="markup",
            code_before=BUTTON_SNIPPET,
            code_after='<button id="save" type="button" aria-label="Save changes">Save</button>',
        ),
    )

    assert body["document_changed"] is True
    assert body["dom_comparison"]["total_changes"] > 0
    # aria-label is not rendered, so the two screenshots look the same by design.
    assert body["visual_change_expected"] is False

    aria = [
        change
        for node in body["dom_comparison"]["changed_nodes"]
        for change in node["attributes"]
        if change["name"] == "aria-label"
    ]
    assert aria and aria[0]["after"] == "Save changes"


def test_meta_viewport_preview_edits_the_meta_content(live_client: TestClient) -> None:
    body = _preview(
        live_client,
        insert_repair(
            live_client.app.state.settings,
            id="repair-viewport-case",
            issue_id="issue-viewport",
            patch_kind="markup",
            code_before=VIEWPORT_SNIPPET,
            code_after='<meta name="viewport" content="width=device-width">',
        ),
    )

    assert body["patch_kind"] == "markup"
    assert body["document_changed"] is True
    assert "user-scalable=no" in body["before_html"]
    assert "user-scalable=no" not in body["after_html"]

    content = [
        change
        for node in body["dom_comparison"]["changed_nodes"]
        if node["tag"] == "meta"
        for change in node["attributes"]
        if change["name"] == "content"
    ]
    assert content and content[0]["before"] == "width=device-width, user-scalable=no"
    assert content[0]["after"] == "width=device-width"


def test_css_multi_element_preview_adds_a_style_node(live_client: TestClient) -> None:
    body = _preview(
        live_client,
        insert_repair(
            live_client.app.state.settings,
            id="repair-multi-case",
            issue_id="issue-multi",
            patch_kind="css",
            language="css",
            code_before="",
            code_after="#low { color: #000000; }",
        ),
    )

    assert body["patch_kind"] == "css"
    assert body["selector"] is None
    assert body["document_changed"] is True
    assert body["visual_change_expected"] is True
    assert "#000000" in body["after_html"]
    assert "#000000" not in body["before_html"]

    added_tags = {node["tag"] for node in body["dom_comparison"]["added_nodes"]}
    assert "style" in added_tags


def test_identical_before_and_after_report_no_change(live_client: TestClient) -> None:
    """A patch that changes nothing must say so, not fabricate a difference."""
    body = _preview(
        live_client,
        insert_repair(
            live_client.app.state.settings,
            id="repair-noop-case",
            issue_id="issue-noop",
            patch_kind="markup",
            code_before=BUTTON_SNIPPET,
            code_after=BUTTON_SNIPPET,
        ),
    )

    assert body["patch_applied"] is True
    assert body["document_changed"] is False
    assert body["dom_comparison"]["total_changes"] == 0
    assert body["visual_change_expected"] is False
    assert body["before_hash"] == body["after_hash"]


def test_missing_captured_document_falls_back_without_faking_a_change(
    live_client: TestClient,
) -> None:
    body = _preview(
        live_client,
        insert_repair(
            live_client.app.state.settings,
            id="repair-missing-case",
            issue_id="issue-missing",
            patch_kind="attribute",
            language="html",
            code_before="<html>",
            code_after='<html lang="en">',
        ),
    )

    # The fallback shell is used, and the real attribute change still lands on it.
    assert body["patch_applied"] is True
    assert body["document_changed"] is True
    assert 'lang="en"' in body["after_html"]
    assert "AccessLens repair sandbox" in body["before_html"]
    assert body["dom_comparison"]["total_changes"] > 0


def test_an_invalid_stored_patch_is_refused(live_client: TestClient) -> None:
    repair_id = insert_repair(
        live_client.app.state.settings,
        id="repair-invalid-case",
        issue_id="issue-invalid",
        patch_kind="markup",
        code_before=LOW_SNIPPET,
        code_after="<script>alert('x')</script>",
    )

    response = live_client.post(f"/api/v1/repairs/{repair_id}/sandbox-preview")
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] in {"AI_INVALID_OUTPUT", "VERIFY_FAILED"}


def test_a_missing_patch_target_is_refused(live_client: TestClient) -> None:
    repair_id = insert_repair(
        live_client.app.state.settings,
        id="repair-badsel-case",
        issue_id="issue-badsel",
        patch_kind="markup",
        code_before='<button id="ghost">Ghost</button>',
        code_after='<button id="ghost" aria-label="Ghost action">Ghost</button>',
    )

    response = live_client.post(f"/api/v1/repairs/{repair_id}/sandbox-preview")
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "VERIFY_FAILED"


def test_a_rejected_repair_still_previews_honestly(live_client: TestClient) -> None:
    repair_id = insert_repair(
        live_client.app.state.settings,
        id="repair-rejected-case",
        issue_id="issue-rejected",
        patch_kind="markup",
        code_before=BUTTON_SNIPPET,
        code_after='<button id="save" type="button" aria-label="Save changes">Save</button>',
    )
    rejected = live_client.post(f"/api/v1/repairs/{repair_id}/reject")
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "rejected"

    # Rejection is a workflow state, not a claim about the patch: the preview
    # still reports the true DOM change rather than a blank or demo page.
    body = _preview(live_client, repair_id)
    assert body["document_changed"] is True
    assert body["dom_comparison"]["total_changes"] > 0


def test_preview_without_chromium_is_unavailable(tmp_path) -> None:  # type: ignore[no-untyped-def]
    settings = _settings(tmp_path, "offline", browser=False)
    seed(settings)
    repair_id = insert_repair(settings, id="repair-offline-case")
    app = create_app(settings)
    with TestClient(app) as client:
        response = client.post(f"/api/v1/repairs/{repair_id}/sandbox-preview")
        assert response.status_code == 503, response.text
        assert response.json()["error"]["code"] == "VERIFY_FAILED"
