"""Phase 4 exit gate: real Chromium, real axe 4.14.1, three honest outcomes.

A. a CSS contrast repair resolves 3 of 3 nodes with zero regressions (pass);
B. a patch that changes nothing still fails 3 of 3 (fail);
C. a patch that fixes contrast but drops ``lang`` introduces html-has-lang and is
   reported as partial, with the new rule named.

No outcome is hard-coded: every count comes from the two sandbox axe runs.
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

FIXTURE = (Path(__file__).parent / "fixtures" / "contrast_page.html").read_text(encoding="utf-8")
SCAN_ID = "scan-contrast"
ISSUE_ID = "issue-contrast"
NODE_IDS = ("one", "two", "three")
FAILURE = (
    "Element has insufficient color contrast of 1.6 (foreground color: #cccccc, "
    "background color: #ffffff, font size: 12.0pt (16px), font weight: normal). "
    "Expected contrast ratio of 4.5:1 for normal text."
)


def seed(settings: Settings) -> None:
    directory = settings.evidence_dir / SCAN_ID
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "document.html").write_text(FIXTURE, encoding="utf-8")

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
                    target_input="contrast-fixture",
                    demo_slug="contrast-fixture",
                    final_url="https://demo.accesslens.invalid/contrast-fixture",
                    page_title="AccessLens contrast fixture",
                    wcag_level="AA",
                    ruleset="wcag2a,wcag2aa,wcag21a,wcag21aa",
                    viewport_json='{"width":1280,"height":800}',
                    axe_version="4.14.1",
                    score=60,
                )
            )
            session.add(
                ScanPage(
                    id="page-contrast",
                    scan_id=SCAN_ID,
                    url="https://demo.accesslens.invalid/contrast-fixture",
                    final_url="https://demo.accesslens.invalid/contrast-fixture",
                    title="AccessLens contrast fixture",
                    document_path="document.html",
                    document_bytes=len(FIXTURE.encode("utf-8")),
                )
            )
            session.add(
                Issue(
                    id=ISSUE_ID,
                    scan_id=SCAN_ID,
                    page_id="page-contrast",
                    rule_id="color-contrast",
                    impact="serious",
                    principle="perceivable",
                    title="Elements must meet minimum color contrast ratio thresholds",
                    description="Ensure the contrast between foreground and background colours meets WCAG 2.1 AA.",
                    help_url="https://dequeuniversity.com/rules/axe/4.14/color-contrast",
                    wcag_tags=json.dumps(["wcag2aa", "wcag143"]),
                    node_count=3,
                    health_cost=18,
                    fingerprint="sha1:color-contrast|#one|#two|#three",
                )
            )
            for ordinal, node_id in enumerate(NODE_IDS, start=1):
                session.add(
                    IssueNode(
                        id=f"node-{node_id}",
                        issue_id=ISSUE_ID,
                        ordinal=ordinal,
                        target_selectors=json.dumps([f"#{node_id}"]),
                        html_snippet=(
                            f'<p id="{node_id}" class="low">'
                            f"{node_id.capitalize()} low-contrast paragraph.</p>"
                        ),
                        failure_summary=FAILURE,
                    )
                )
            await session.commit()
        await engine.dispose()

    asyncio.run(_run())


def insert_repair(settings: Settings, **overrides) -> str:
    values: dict = {
        "id": "repair-test",
        "issue_id": ISSUE_ID,
        "provider": "null",
        "model": "rulebook-v1",
        "prompt_hash": "manual-test",
        "patch_kind": "markup",
        "language": "html",
        "code_before": None,
        "code_after": "",
        "diff": "",
        "rationale": "A manually seeded trial patch.",
        "caveats": json.dumps(["Test only."]),
        "wcag_refs": json.dumps(["1.4.3"]),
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
    directory = tmp_path_factory.mktemp("phase4-verify")
    settings = Settings(
        _env_file=None,
        env="test",
        database_url=f"sqlite+aiosqlite:///{(directory / 'verify.db').as_posix()}",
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


def test_acceptance_a_contrast_fix_resolves_three_of_three(live_client: TestClient) -> None:
    created = live_client.post(f"/api/v1/issues/{ISSUE_ID}/repairs", json={"mode": "minimal"})
    assert created.status_code == 201, created.text
    repair = created.json()
    assert repair["language"] == "css"

    verification = _verify(live_client, repair["id"])

    assert verification["status"] == "pass", verification
    assert verification["rule_id"] == "color-contrast"
    assert verification["nodes_total"] == 3
    assert verification["nodes_resolved"] == 3
    assert verification["new_violations"] == 0
    assert verification["violations_before"] == 1
    assert verification["violations_after"] == 0
    assert verification["evidence"]["target_before"] == 3
    assert verification["evidence"]["target_after"] == 0
    assert verification["evidence"]["regressions"] == []
    assert "3 of 3" in (verification["notes"] or "")

    for side in ("before", "after"):
        filename = verification["evidence"][side]
        assert filename
        image = live_client.get(f"/api/v1/scans/{SCAN_ID}/evidence/{filename}")
        assert image.status_code == 200
        assert image.headers["content-type"] == "image/png"
        assert len(image.content) > 100


def test_sandbox_preview_shows_the_real_patched_document(live_client: TestClient) -> None:
    created = live_client.post(f"/api/v1/issues/{ISSUE_ID}/repairs", json={"mode": "minimal"})
    assert created.status_code in {200, 201}, created.text
    repair = created.json()
    history_before = live_client.get(
        f"/api/v1/repairs/{repair['id']}/verifications"
    ).json()

    response = live_client.post(f"/api/v1/repairs/{repair['id']}/sandbox-preview")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["patch_kind"] == "css"
    assert body["language"] == "css"
    assert "#000000" in body["after_html"]
    assert "#000000" not in body["before_html"]
    assert "First low-contrast paragraph" in body["after_html"]
    assert body["before_bytes"] > 0
    assert body["after_bytes"] > 0
    assert "live website was not contacted" in body["notes"]

    # The preview stores no verification: counts still come from the trial only.
    history = live_client.get(f"/api/v1/repairs/{repair['id']}/verifications").json()
    assert len(history) == len(history_before)


def test_sandbox_preview_of_a_structural_patch_returns_the_patched_document(
    live_client: TestClient,
) -> None:
    patched = FIXTURE.replace('<html lang="en">', "<html>").replace(
        "</style>",
        "      #one, #two, #three { color: #000000 !important; }\n    </style>",
    )
    repair_id = insert_repair(
        live_client.app.state.settings,
        id="repair-structure-preview",
        prompt_hash="structure-preview",
        patch_kind="structure",
        code_before=FIXTURE,
        code_after=patched,
        rationale="Fixes contrast while dropping the document language.",
    )

    response = live_client.post(f"/api/v1/repairs/{repair_id}/sandbox-preview")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["patch_kind"] == "structure"
    assert "#000000" in body["after_html"]
    assert "<html lang=\"en\">" in body["before_html"]
    assert "<html lang=\"en\">" not in body["after_html"]


def test_acceptance_b_an_incorrect_patch_fails(live_client: TestClient) -> None:
    noop = '<p id="one" class="low">One low-contrast paragraph.</p>'
    repair_id = insert_repair(
        live_client.app.state.settings,
        id="repair-noop",
        prompt_hash="noop",
        code_before=noop,
        code_after=noop,
    )

    verification = _verify(live_client, repair_id)

    assert verification["status"] == "fail", verification
    assert verification["nodes_total"] == 3
    assert verification["nodes_resolved"] == 0
    assert verification["violations_after"] == 1
    assert verification["new_violations"] == 0


def test_acceptance_c_a_lang_regression_is_partial_and_named(live_client: TestClient) -> None:
    patched = FIXTURE.replace('<html lang="en">', "<html>").replace(
        "</style>",
        "      #one, #two, #three { color: #000000 !important; }\n    </style>",
    )
    repair_id = insert_repair(
        live_client.app.state.settings,
        id="repair-regression",
        prompt_hash="regression",
        patch_kind="structure",
        code_before=FIXTURE,
        code_after=patched,
        rationale="Fixes contrast while dropping the document language.",
    )

    verification = _verify(live_client, repair_id)

    assert verification["status"] == "partial", verification
    assert verification["nodes_total"] == 3
    assert verification["nodes_resolved"] == 3
    assert verification["new_violations"] == 1
    assert "html-has-lang" in (verification["notes"] or "")
    regression_ids = {item["rule_id"] for item in verification["evidence"]["regressions"]}
    assert regression_ids == {"html-has-lang"}

    latest = live_client.get(f"/api/v1/repairs/{repair_id}/verifications").json()
    assert latest[0]["id"] == verification["id"]
    repair = live_client.get(f"/api/v1/issues/{ISSUE_ID}/repairs").json()
    row = next(item for item in repair if item["id"] == repair_id)
    assert row["status"] == "partial"
