"""Exit gate for the html-has-lang repair: real Chromium, real axe 4.14.1.

A. the confirmed language on the root element resolves the finding (pass);
B. a language axe does not recognise resolves the finding but introduces
   ``html-lang-valid``, which is reported as partial, never as a pass;
C. a finding whose captured page already declares a language cannot be
   reproduced in the sandbox, so the result is ``error``, never a pass.

No count is hard-coded: every number comes from the two sandbox runs.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.init_db import init_db
from app.db.session import build_engine, build_session_factory
from app.main import create_app
from app.models import Issue, IssueNode, Repair, Scan, ScanPage

PAGE = """<!doctype html>
<html>
  <head>
    <title>AccessLens language fixture</title>
    <style>
      body { font-family: system-ui, sans-serif; margin: 2rem; color: #111; background: #fff; }
    </style>
  </head>
  <body>
    <main>
      <h1>Internal review board</h1>
      <p>Prepared for the internal review board.</p>
    </main>
  </body>
</html>
"""

#: The same page, but the root element already declares its language. A finding
#: stored for this page is stale, and the sandbox must say so.
PAGE_WITH_LANG = PAGE.replace("<html>", '<html lang="en">', 1)

RULESET = "wcag2a,wcag2aa,wcag21a,wcag21aa"


def seed(settings: Settings) -> None:
    evidence = settings.evidence_dir
    for scan_id, document in (("scan-lang", PAGE), ("scan-lang-stale", PAGE_WITH_LANG)):
        directory = evidence / scan_id
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "document.html").write_text(document, encoding="utf-8")

    async def _run() -> None:
        engine = build_engine(settings.database_url)
        factory = build_session_factory(engine)
        await init_db(engine, factory)
        async with factory() as session:
            for scan_id, page_id in (
                ("scan-lang", "page-lang"),
                ("scan-lang-stale", "page-lang-stale"),
            ):
                session.add(
                    Scan(
                        id=scan_id,
                        status="completed",
                        stage="completed",
                        target_type="demo",
                        target_input="language-fixture",
                        demo_slug="language-fixture",
                        final_url="https://demo.accesslens.invalid/language-fixture",
                        page_title="AccessLens language fixture",
                        wcag_level="AA",
                        ruleset=RULESET,
                        viewport_json='{"width":1280,"height":800}',
                        axe_version="4.14.1",
                        score=90,
                    )
                )
                session.add(
                    ScanPage(
                        id=page_id,
                        scan_id=scan_id,
                        url="https://demo.accesslens.invalid/language-fixture",
                        final_url="https://demo.accesslens.invalid/language-fixture",
                        title="AccessLens language fixture",
                        document_path="document.html",
                    )
                )
                issue_id = f"issue-{scan_id}"
                session.add(
                    Issue(
                        id=issue_id,
                        scan_id=scan_id,
                        page_id=page_id,
                        rule_id="html-has-lang",
                        impact="serious",
                        principle="understandable",
                        title="<html> element must have a lang attribute",
                        description="The html element must have a lang attribute.",
                        help_url="https://dequeuniversity.com/rules/axe/4.14/html-has-lang",
                        wcag_tags=json.dumps(["wcag2a", "wcag311"]),
                        node_count=1,
                        health_cost=6,
                        fingerprint=f"sha1:html-has-lang|html|{scan_id}",
                    )
                )
                session.add(
                    IssueNode(
                        id=f"node-{scan_id}",
                        issue_id=issue_id,
                        ordinal=1,
                        target_selectors=json.dumps(["html"]),
                        html_snippet="<html>",
                        failure_summary=(
                            "The <html> element does not have a lang attribute."
                        ),
                    )
                )
            await session.commit()
        await engine.dispose()

    asyncio.run(_run())


def insert_repair(settings: Settings, **overrides) -> str:
    values: dict = {
        "id": "repair-lang",
        "issue_id": "issue-scan-lang",
        "provider": "null",
        "model": "rulebook-v1",
        "prompt_hash": "lang-acceptance",
        "patch_kind": "attribute",
        "language": "html",
        "code_before": "<html>",
        "code_after": '<html lang="en">',
        "diff": "",
        "rationale": "A manually seeded language patch.",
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


@pytest.fixture(scope="module")
def live_client(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    directory = tmp_path_factory.mktemp("lang-verify")
    settings = Settings(
        _env_file=None,
        env="test",
        database_url=f"sqlite+aiosqlite:///{(directory / 'lang.db').as_posix()}",
        evidence_dir=directory / "evidence",
        browser_enabled=True,
        allow_arbitrary_url_scans=True,
        scan_timeout_s=90,
        verify_timeout_s=60,
        log_level="WARNING",
    )
    seed(settings)
    app = create_app(settings)
    with TestClient(app) as client:
        health = client.get("/api/v1/health").json()
        if health["browser"]["status"] != "running":
            pytest.skip(f"Chromium unavailable: {health['browser']['error']}")
        yield client


def _verify(client: TestClient, repair_id: str) -> dict:
    response = client.post(f"/api/v1/repairs/{repair_id}/verify")
    assert response.status_code == 201, response.text
    return response.json()


def test_the_confirmed_language_resolves_the_finding(live_client: TestClient) -> None:
    created = live_client.post(
        "/api/v1/issues/issue-scan-lang/repairs", json={"language_tag": "en-GB"}
    )
    assert created.status_code == 201, created.text
    repair = created.json()
    assert repair["patch_kind"] == "attribute"
    assert repair["code_after"] == '<html lang="en-GB">'

    verification = _verify(live_client, repair["id"])

    assert verification["status"] == "pass", verification
    assert verification["rule_id"] == "html-has-lang"
    assert verification["nodes_total"] == 1
    assert verification["nodes_resolved"] == 1
    assert verification["new_violations"] == 0
    assert verification["evidence"]["target_before"] == 1
    assert verification["evidence"]["target_after"] == 0
    assert verification["evidence"]["regressions"] == []
    assert "1 of 1" in (verification["notes"] or "")

    stored = live_client.get(f"/api/v1/issues/issue-scan-lang/repairs").json()
    row = next(item for item in stored if item["id"] == repair["id"])
    assert row["status"] == "verified"


def test_the_preview_shows_the_root_tag_and_keeps_the_page(live_client: TestClient) -> None:
    created = live_client.post(
        "/api/v1/issues/issue-scan-lang/repairs", json={"language_tag": "fr"}
    )
    assert created.status_code in {200, 201}, created.text
    repair = created.json()

    history_before = live_client.get(
        f"/api/v1/repairs/{repair['id']}/verifications"
    ).json()
    response = live_client.post(f"/api/v1/repairs/{repair['id']}/sandbox-preview")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["patch_kind"] == "attribute"
    assert body["selector"] is None
    assert 'lang="fr"' in body["after_html"]
    assert 'lang="fr"' not in body["before_html"]
    # The patch replaces no content: the page itself is untouched.
    assert "<h1>Internal review board</h1>" in body["after_html"]
    assert "Prepared for the internal review board." in body["after_html"]
    assert "live website was not contacted" in body["notes"]

    history = live_client.get(
        f"/api/v1/repairs/{repair['id']}/verifications"
    ).json()
    assert len(history) == len(history_before)


def test_an_unrecognised_language_is_partial_and_named(live_client: TestClient) -> None:
    repair_id = insert_repair(
        live_client.app.state.settings,
        id="repair-lang-unknown",
        prompt_hash="lang-unknown",
        code_after='<html lang="qq">',
        rationale="Declares a language axe does not recognise.",
    )

    verification = _verify(live_client, repair_id)

    assert verification["status"] == "partial", verification
    assert verification["nodes_total"] == 1
    assert verification["nodes_resolved"] == 1
    assert verification["new_violations"] >= 1
    regression_ids = {item["rule_id"] for item in verification["evidence"]["regressions"]}
    assert "html-lang-valid" in regression_ids
    assert "html-lang-valid" in (verification["notes"] or "")


def test_a_page_that_already_declares_a_language_is_not_reported_as_a_pass(
    live_client: TestClient,
) -> None:
    repair_id = insert_repair(
        live_client.app.state.settings,
        id="repair-lang-stale",
        issue_id="issue-scan-lang-stale",
        prompt_hash="lang-stale",
        code_after='<html lang="de">',
        rationale="A patch for a stale finding.",
    )

    verification = _verify(live_client, repair_id)

    assert verification["status"] == "error", verification
    assert verification["nodes_total"] == 0
    assert verification["nodes_resolved"] == 0
    assert "could not be reproduced" in (verification["notes"] or "")

    repair = live_client.get("/api/v1/issues/issue-scan-lang-stale/repairs").json()
    row = next(item for item in repair if item["id"] == repair_id)
    assert row["status"] == "failed"


def test_the_stale_page_refuses_a_new_language_patch(live_client: TestClient) -> None:
    response = live_client.post(
        "/api/v1/issues/issue-scan-lang-stale/repairs", json={"language_tag": "de"}
    )

    assert response.status_code == 503, response.text
    error = response.json()["error"]
    assert error["code"] == "AI_UNAVAILABLE"
    assert error["details"]["reason"] == "language_already_declared"
    assert "re-scan" in error["message"].lower()
