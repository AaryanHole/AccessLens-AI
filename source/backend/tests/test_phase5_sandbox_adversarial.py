"""Phase 5 sandbox/verification adversarial coverage.

Extends the Phase 3/Day-5 adversarial suites with the paths that were only
exercised anecdotally: CSS patch kinds, multi-node repairs, the verification
timeout path, and rollback after a failed verification. Latency distributions
are measured separately by ``scripts/measure_sandbox_latency.py``.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.ai.base import RepairContext, RepairNode, RepairRequest
from app.ai.providers.null_provider import NullProvider
from app.core.config import Settings
from app.db.init_db import init_db
from app.db.session import build_engine, build_session_factory
from app.models import Issue, IssueNode, Scan, ScanPage
from app.repair.context import build_multi_node_context
from app.repair.verification_engine import unrelated_markup_preserved, verify_semantic_repair
from app.schemas.repair import RepairOptions
from app.services import repair_service, verify_service


SEED_ISSUES = [
    {
        "id": "issue-single",
        "rule_id": "image-alt",
        "impact": "critical",
        "node_count": 1,
        "nodes": [
            {
                "ordinal": 1,
                "selectors": ["#s1"],
                "snippet": '<img id="s1" src="single.png">',
            }
        ],
    },
    {
        "id": "issue-multi",
        "rule_id": "image-alt",
        "impact": "critical",
        "node_count": 2,
        "nodes": [
            {
                "ordinal": 1,
                "selectors": ["#m1"],
                "snippet": '<img id="m1" src="a.png">',
            },
            {
                "ordinal": 2,
                "selectors": ["#m2"],
                "snippet": '<img id="m2" src="b.png">',
            },
        ],
    },
]

DOCUMENT = (
    '<!doctype html><html lang="en"><body><main>'
    '<img id="s1" src="single.png">'
    '<img id="m1" src="a.png"><img id="m2" src="b.png">'
    '<p>Unrelated content that must survive every patch.</p>'
    "</main></body></html>"
)


def make_settings(tmp_path: Path, **overrides) -> Settings:  # type: ignore[no-untyped-def]
    database = (tmp_path / "phase5c-test.db").as_posix()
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


async def seed(settings: Settings) -> None:
    engine = build_engine(settings.database_url)
    factory = build_session_factory(engine)
    await init_db(engine, factory)
    async with factory() as session:
        session.add(
            Scan(
                id="scan-p5c",
                status="completed",
                stage="completed",
                target_type="demo",
                target_input="smoke",
                demo_slug="smoke",
                page_title="Phase 5C fixture",
                score=56,
            )
        )
        session.add(
            ScanPage(
                id="page-p5c",
                scan_id="scan-p5c",
                url="https://demo.accesslens.invalid/smoke",
                title="Phase 5C fixture",
                document_path="document.html",
            )
        )
        for spec in SEED_ISSUES:
            issue_id = str(spec["id"])
            session.add(
                Issue(
                    id=issue_id,
                    scan_id="scan-p5c",
                    page_id="page-p5c",
                    rule_id=str(spec["rule_id"]),
                    impact=str(spec["impact"]),
                    principle="perceivable",
                    title="Automated check failed",
                    description="The automated rule reported a violation.",
                    help_url="https://dequeuniversity.com/rules/axe/4.14/rule",
                    wcag_tags=json.dumps(["wcag2a", "wcag412"]),
                    node_count=int(spec["node_count"]),
                    health_cost=6,
                    fingerprint=f"sha1:{spec['rule_id']}|#{issue_id}",
                )
            )
            for node in spec["nodes"]:
                session.add(
                    IssueNode(
                        id=f"node-{issue_id}-{node['ordinal']}",
                        issue_id=issue_id,
                        ordinal=int(node["ordinal"]),
                        target_selectors=json.dumps(node["selectors"]),
                        html_snippet=str(node["snippet"]),
                        failure_summary="The automated check reported a violation.",
                    )
                )
        await session.commit()
    await engine.dispose()

    evidence = settings.evidence_dir / "scan-p5c"
    evidence.mkdir(parents=True, exist_ok=True)
    (evidence / "document.html").write_text(DOCUMENT, encoding="utf-8")


# ---------------------------------------------------------------------------
# 1. Multi-node repairs: evidence must stay per-node, never merged or invented
# ---------------------------------------------------------------------------


async def test_multi_node_repair_does_not_mix_or_invent_evidence(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    await seed(settings)
    engine = build_engine(settings.database_url)
    factory = build_session_factory(engine)
    try:
        async with factory() as session:
            read, created = await repair_service.suggest(
                session, settings, "issue-multi", RepairOptions()
            )
            assert created is True
            # The deterministic patch may only address the evidence it was given.
            # It must not borrow node m2's markup or invent content for it.
            assert "m2" not in (read.code_after or "")
            assert "alt=" in (read.code_after or "")
    finally:
        await engine.dispose()


async def test_multi_node_provider_request_keeps_nodes_separate() -> None:
    nodes = (
        RepairNode(
            selectors=("#m1",),
            html_snippet='<img id="m1" src="a.png">',
            failure_summary="image-alt",
        ),
        RepairNode(
            selectors=("#m2",),
            html_snippet='<img id="m2" src="b.png">',
            failure_summary="image-alt",
        ),
    )
    request = RepairRequest(
        rule_id="image-alt",
        impact="critical",
        principle="perceivable",
        title="image-alt",
        description="d",
        help_url="",
        wcag_tags=("wcag412",),
        node_count=2,
        nodes=nodes,
        mode="minimal",
    )
    enriched = build_multi_node_context(DOCUMENT, nodes, stylesheets=())
    assert enriched is not None
    draft = await NullProvider().suggest_repair_with_context(
        request, RepairContext(enriched=enriched)
    )
    # Whatever the strategy emits, it is validated against the real selectors and
    # cannot reference a node it was not given evidence for.
    assert draft.patch_kind in {"markup", "attribute", "structure", "css"}
    assert "m2" not in draft.code_after


# ---------------------------------------------------------------------------
# 2. Verification timeout: stored as an error, never a silent pass
# ---------------------------------------------------------------------------


async def test_verify_timeout_records_error_and_reject_rolls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = make_settings(tmp_path, verify_timeout_s=5)
    await seed(settings)
    engine = build_engine(settings.database_url)
    factory = build_session_factory(engine)
    try:
        async with factory() as session:
            read, _ = await repair_service.suggest(
                session, settings, "issue-single", RepairOptions()
            )
            repair_id = read.id

            async def _slow_trials(*args, **kwargs):  # type: ignore[no-untyped-def]
                await asyncio.sleep(settings.verify_timeout_s + 1)
                raise AssertionError("should have been cancelled by wait_for")

            monkeypatch.setattr(verify_service, "_run_trials", _slow_trials)
            stub_browser = SimpleNamespace(is_running=True)

            verification = await verify_service.verify(
                session, settings, stub_browser, repair_id
            )
            assert verification.status == "error"
            assert "budget" in (verification.notes or "")

            # The timeout failed the repair, and rejection is still allowed:
            # rollback after a failed verification must remain possible.
            rejected = await repair_service.reject(session, repair_id)
            assert rejected.status == "rejected"

            history = await repair_service.list_for_issue(session, "issue-single", settings)
            assert [r.id for r in history] == [repair_id]
            assert history[0].status == "rejected"
    finally:
        await engine.dispose()


async def test_verify_unexpected_failure_is_error_never_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = make_settings(tmp_path, verify_timeout_s=5)
    await seed(settings)
    engine = build_engine(settings.database_url)
    factory = build_session_factory(engine)
    try:
        async with factory() as session:
            read, _ = await repair_service.suggest(
                session, settings, "issue-single", RepairOptions()
            )

            async def _boom(*args, **kwargs):  # type: ignore[no-untyped-def]
                raise RuntimeError("sandbox exploded")

            monkeypatch.setattr(verify_service, "_run_trials", _boom)
            verification = await verify_service.verify(
                session, settings, SimpleNamespace(is_running=True), read.id
            )
            assert verification.status == "error"
            assert verification.nodes_resolved == 0
    finally:
        await engine.dispose()


# ---------------------------------------------------------------------------
# 3. CSS patch kind: sandbox application and semantic verification
# ---------------------------------------------------------------------------


def test_semantic_verification_accepts_css_only_change() -> None:
    before = (
        '<!doctype html><html lang="en"><head><title>t</title></head>'
        '<body><main><p id="low">Low contrast text</p></main></body></html>'
    )
    after = before.replace(
        "</head>",
        "<style>#low{color:#111111}</style></head>",
    )
    res = verify_semantic_repair(
        before_html=before,
        after_html=after,
        rule_id="color-contrast",
        target_selector="#low",
        patch_kind="css",
        axe_before_nodes=1,
        axe_after_nodes=0,
        new_violations=0,
    )
    assert res.preservation_ok is True
    assert not any("Unrelated DOM" in r for r in res.reasons)
    assert res.outcome in {"VERIFIED", "PARTIALLY_VERIFIED"}


def test_google_chrome_css_patch_cannot_break_out_of_style(tmp_path: Path) -> None:
    """A css patch is injected via textContent: a ``</style><script>`` payload
    stays literal text inside the style element and can never become markup."""
    from app.scanner.browser import BrowserManager
    from app.scanner.sandbox import SandboxPatch, apply_patch_to_document, render_and_scan

    document = (
        '<!doctype html><html lang="en"><head><title>t</title></head>'
        '<body><main><p id="low">Low contrast text</p></main></body></html>'
    )
    payload = 'p{color:#111}</style><script>window.__pwned=1</script><style>p{color:#111}'

    async def _check() -> None:
        browser = BrowserManager(headless=True, engine="chromium", channel="chrome")
        assert await browser.start(), browser.last_error
        try:
            patched = await apply_patch_to_document(
                browser,
                document=document,
                patch=SandboxPatch(kind="css", code=payload, selector=None),
            )
            # apply_patch_to_document returns the sanitised render: the breakout
            # payload must not survive as executable markup anywhere.
            assert "__pwned" not in patched
            scan = await render_and_scan(
                browser,
                document=patched,
                ruleset="wcag2a,wcag2aa",
                viewport={"width": 1280, "height": 800},
            )
            assert scan.page_errors == ()
        finally:
            await browser.stop()

    asyncio.run(_check())


# ---------------------------------------------------------------------------
# 4. Adversarial preservation / verification guardrails (deterministic)
#
# Every case below asserts the safety contract: an uncertain or unsafe repair is
# never promoted to VERIFIED. Preservation, target isolation and refusal
# classification are all exercised without a browser.
# ---------------------------------------------------------------------------


def _verify(  # type: ignore[no-untyped-def]
    before: str,
    after: str,
    *,
    rule_id: str = "button-name",
    selector: str | None = "#t",
    kind: str = "markup",
    before_nodes: int = 1,
    after_nodes: int = 0,
    new_violations: int = 0,
):
    return verify_semantic_repair(
        before_html=before,
        after_html=after,
        rule_id=rule_id,
        target_selector=selector,
        patch_kind=kind,
        axe_before_nodes=before_nodes,
        axe_after_nodes=after_nodes,
        new_violations=new_violations,
    )


def test_unrelated_attribute_change_outside_target_is_flagged() -> None:
    before = (
        '<!doctype html><html lang="en"><body><main>'
        '<button id="t">Go</button><p id="keep">Unrelated text</p>'
        "</main></body></html>"
    )
    after = before.replace('<p id="keep">', '<p id="keep" class="changed">')
    res = _verify(before, after)
    assert res.preservation_ok is False
    assert res.outcome == "FAILED"
    assert unrelated_markup_preserved(before, after, "#t") is False


def test_unrelated_element_gaining_aria_hidden_is_flagged() -> None:
    before = (
        '<!doctype html><html lang="en"><body><main>'
        '<button id="t">Go</button><div id="o">Content</div>'
        "</main></body></html>"
    )
    after = before.replace('<div id="o">', '<div id="o" aria-hidden="true">')
    res = _verify(before, after)
    assert res.preservation_ok is False
    assert unrelated_markup_preserved(before, after, "#t") is False


def test_ancestor_change_outside_target_is_flagged() -> None:
    before = (
        '<!doctype html><html lang="en"><body><main>'
        '<section><button id="t">Go</button></section>'
        "</main></body></html>"
    )
    after = before.replace("<section>", '<section class="x">')
    res = _verify(before, after)
    assert res.preservation_ok is False


def test_change_inside_target_subtree_is_allowed() -> None:
    before = (
        '<!doctype html><html lang="en"><body><main>'
        '<div id="t"><button>Go</button></div><p>keep</p>'
        "</main></body></html>"
    )
    after = before.replace("<button>Go</button>", '<button aria-label="Go">Go</button>')
    res = _verify(before, after, rule_id="button-name")
    assert res.preservation_ok is True
    assert unrelated_markup_preserved(before, after, "#t") is True


def test_multi_child_subtree_loss_is_flagged() -> None:
    before = (
        '<!doctype html><html lang="en"><body><main>'
        '<ul id="t"><li>One</li><li>Two</li></ul>'
        "</main></body></html>"
    )
    after = before.replace("<li>Two</li>", "")
    res = _verify(before, after, rule_id="list")
    assert res.outcome == "FAILED"
    assert any("lost child" in reason for reason in res.reasons)


def test_duplicate_selector_change_to_second_occurrence_is_flagged() -> None:
    before = (
        '<!doctype html><html lang="en"><body><main>'
        '<button id="dup">Go</button><button id="dup">Stop</button>'
        "</main></body></html>"
    )
    after = before.replace('<button id="dup">Stop</button>', '<button id="dup">Halt</button>')
    # The selector is ambiguous (two matches); a change to any occurrence other
    # than the resolved first target must never be silently accepted.
    res = _verify(before, after, selector="#dup")
    assert res.preservation_ok is False
    assert unrelated_markup_preserved(before, after, "#dup") is False


def test_missing_target_selector_is_never_verified() -> None:
    before = (
        '<!doctype html><html lang="en"><body><main>'
        '<button id="t">Go</button>'
        "</main></body></html>"
    )
    after = before.replace('<button id="t">', '<button id="t" aria-label="Go">')
    res = _verify(before, after, selector="#does-not-exist")
    assert res.outcome != "VERIFIED"
    assert res.outcome == "PARTIALLY_VERIFIED"


def test_malformed_target_selector_is_never_verified() -> None:
    before = (
        '<!doctype html><html lang="en"><body><main>'
        '<button id="t">Go</button>'
        "</main></body></html>"
    )
    after = before.replace("Go", "Go now")
    res = _verify(before, after, selector="meta[broken")
    assert res.outcome != "VERIFIED"


def test_hiding_the_target_does_not_verify_button_name() -> None:
    before = (
        '<!doctype html><html lang="en"><body><main>'
        '<button id="t"></button>'
        "</main></body></html>"
    )
    after = before.replace('<button id="t">', '<button id="t" aria-hidden="true">')
    res = _verify(before, after, rule_id="button-name", selector="#t")
    assert res.outcome != "VERIFIED"
    assert res.checks["accessible_name_ok"] is False


def test_broken_aria_reference_after_repair_is_failed() -> None:
    before = (
        '<!doctype html><html lang="en"><body><main>'
        '<button id="t" aria-labelledby="lbl">x</button><span id="lbl">Save</span>'
        "</main></body></html>"
    )
    after = before.replace('<span id="lbl">Save</span>', "")
    res = _verify(before, after, rule_id="button-name", selector="#t")
    assert res.checks["references_valid"] is False
    assert res.outcome == "FAILED"


def test_conflicting_aria_label_and_visible_text_is_failed() -> None:
    before = (
        '<!doctype html><html lang="en"><body><main>'
        '<button id="t">Delete</button>'
        "</main></body></html>"
    )
    after = before.replace('<button id="t">', '<button id="t" aria-label="Save">')
    res = _verify(before, after, rule_id="button-name", selector="#t")
    assert res.outcome != "VERIFIED"
    assert res.checks["accessible_name_ok"] is False


def test_non_native_widget_without_tabindex_is_manual_review() -> None:
    before = (
        '<!doctype html><html lang="en"><body><main>'
        '<span id="t">Go</span>'
        "</main></body></html>"
    )
    after = before.replace('<span id="t">', '<span id="t" role="button">')
    res = _verify(before, after, rule_id="aria-allowed-role", selector="#t")
    assert res.outcome == "MANUAL_REVIEW"
    assert res.outcome != "VERIFIED"


async def test_repeated_repair_request_reuses_single_repair(tmp_path: Path) -> None:
    """A clearly repairable issue is patched once and re-requested idempotently."""
    settings = make_settings(tmp_path)
    await seed(settings)
    engine = build_engine(settings.database_url)
    factory = build_session_factory(engine)
    try:
        async with factory() as session:
            first, created_first = await repair_service.suggest(
                session, settings, "issue-single", RepairOptions()
            )
            second, created_second = await repair_service.suggest(
                session, settings, "issue-single", RepairOptions()
            )
            # Repairable issue must not be mis-classified as a refusal, and a
            # repeat request must reuse the existing repair, not duplicate it.
            assert created_first is True
            assert created_second is False
            assert first.id == second.id
            history = await repair_service.list_for_issue(session, "issue-single", settings)
            assert len(history) == 1
    finally:
        await engine.dispose()
