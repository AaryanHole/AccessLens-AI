"""Day 3 tests: independent semantic verification, name/widget/focus/preservation checks, and Chrome E2E."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.init_db import init_db
from app.db.session import build_engine, build_session_factory
from app.main import create_app
from app.models import Issue, IssueNode, Repair, Scan, ScanPage
from app.repair.verification_engine import verify_semantic_repair
from app.scanner.browser import BrowserManager
from app.scanner.sandbox import SandboxPatch, apply_patch_to_document, render_and_scan
from app.services import verify_service


def test_generic_name_fails_semantic_verification_even_when_axe_passes() -> None:
    before = '<!doctype html><html lang="en"><body><main><button id="b1"><svg aria-hidden="true"></svg></button></main></body></html>'
    after = '<!doctype html><html lang="en"><body><main><button id="b1" aria-label="button"><svg aria-hidden="true"></svg></button></main></body></html>'
    res = verify_semantic_repair(
        before_html=before,
        after_html=after,
        rule_id="button-name",
        target_selector="#b1",
        patch_kind="markup",
        axe_before_nodes=1,
        axe_after_nodes=0,
        new_violations=0,
    )
    assert res.outcome == "FAILED"
    assert res.checks["accessible_name_ok"] is False
    assert any("generic" in r.lower() for r in res.reasons)


def test_broken_aria_reference_and_label_mismatch_fail() -> None:
    before = '<!doctype html><html lang="en"><body><main><button id="b1">Publish</button></main></body></html>'
    after_broken = '<!doctype html><html lang="en"><body><main><button id="b1" aria-labelledby="missing-ref">Publish</button></main></body></html>'
    res1 = verify_semantic_repair(
        before_html=before,
        after_html=after_broken,
        rule_id="button-name",
        target_selector="#b1",
        patch_kind="markup",
        axe_before_nodes=1,
        axe_after_nodes=0,
        new_violations=0,
    )
    assert res1.outcome == "FAILED"
    assert res1.checks["references_valid"] is False

    after_mismatch = '<!doctype html><html lang="en"><body><main><button id="b1" aria-label="Save draft">Publish</button></main></body></html>'
    res2 = verify_semantic_repair(
        before_html=before,
        after_html=after_mismatch,
        rule_id="label-content-name-mismatch",
        target_selector="#b1",
        patch_kind="markup",
        axe_before_nodes=1,
        axe_after_nodes=0,
        new_violations=0,
    )
    assert res2.outcome == "FAILED"
    assert res2.checks["accessible_name_ok"] is False


def test_custom_widget_without_tabindex_routes_to_manual_review() -> None:
    before = '<!doctype html><html lang="en"><body><main><div id="w1">Toggle</div></main></body></html>'
    after = '<!doctype html><html lang="en"><body><main><div id="w1" role="button">Toggle</div></main></body></html>'
    res = verify_semantic_repair(
        before_html=before,
        after_html=after,
        rule_id="button-name",
        target_selector="#w1",
        patch_kind="markup",
        axe_before_nodes=1,
        axe_after_nodes=0,
        new_violations=0,
    )
    assert res.outcome == "MANUAL_REVIEW"
    assert any("tabindex='0'" in k for k in res.keyboard_issues)


def test_focus_regression_positive_tabindex_fails() -> None:
    before = '<!doctype html><html lang="en"><body><main><button id="b1">Next</button></main></body></html>'
    after = '<!doctype html><html lang="en"><body><main><button id="b1" tabindex="3" aria-label="Next">Next</button></main></body></html>'
    res = verify_semantic_repair(
        before_html=before,
        after_html=after,
        rule_id="button-name",
        target_selector="#b1",
        patch_kind="markup",
        axe_before_nodes=1,
        axe_after_nodes=0,
        new_violations=0,
    )
    assert res.outcome == "FAILED"
    assert res.checks["widget_and_keyboard_ok"] is False


def test_dialog_focus_behaviour_verified_vs_manual_review() -> None:
    before = '<!doctype html><html lang="en"><body><main><div id="d1" role="dialog" aria-modal="true"><h2 id="h2">Confirm</h2><button type="button">OK</button></div></main></body></html>'
    after_good = '<!doctype html><html lang="en"><body><main><div id="d1" role="dialog" aria-modal="true" aria-labelledby="h2"><h2 id="h2">Confirm</h2><button type="button">OK</button></div></main></body></html>'
    res_good = verify_semantic_repair(
        before_html=before,
        after_html=after_good,
        rule_id="aria-dialog-name",
        target_selector="#d1",
        patch_kind="markup",
        axe_before_nodes=1,
        axe_after_nodes=0,
        new_violations=0,
    )
    assert res_good.outcome == "VERIFIED"

    before_nofocus = '<!doctype html><html lang="en"><body><main><div id="d2" role="dialog" aria-modal="true"><h2 id="h2b">Notice</h2><p>Read only</p></div></main></body></html>'
    after_nofocus = '<!doctype html><html lang="en"><body><main><div id="d2" role="dialog" aria-modal="true" aria-labelledby="h2b"><h2 id="h2b">Notice</h2><p>Read only</p></div></main></body></html>'
    res_nofocus = verify_semantic_repair(
        before_html=before_nofocus,
        after_html=after_nofocus,
        rule_id="aria-dialog-name",
        target_selector="#d2",
        patch_kind="markup",
        axe_before_nodes=1,
        axe_after_nodes=0,
        new_violations=0,
    )
    assert res_nofocus.outcome == "MANUAL_REVIEW"
    assert any("focusable" in k.lower() for k in res_nofocus.keyboard_issues)


def test_tablist_children_preservation_vs_unrelated_dom_modification() -> None:
    before = (
        '<!doctype html><html lang="en"><body><main>'
        '<div id="tl" role="tablist" aria-label="Tabs">'
        '<button id="t1" type="button">One</button><button id="t2" type="button">Two</button>'
        "</div>"
        '<p id="unrelated">Keep intact</p>'
        "</main></body></html>"
    )
    after_clean = (
        '<!doctype html><html lang="en"><body><main>'
        '<div id="tl" role="tablist" aria-label="Tabs">'
        '<button id="t1" role="tab" type="button">One</button><button id="t2" role="tab" type="button">Two</button>'
        "</div>"
        '<p id="unrelated">Keep intact</p>'
        "</main></body></html>"
    )
    res_ok = verify_semantic_repair(
        before_html=before,
        after_html=after_clean,
        rule_id="aria-required-children",
        target_selector="#tl",
        patch_kind="markup",
        axe_before_nodes=1,
        axe_after_nodes=0,
        new_violations=0,
    )
    assert res_ok.outcome == "VERIFIED"
    assert res_ok.preservation_ok is True

    after_dirty = after_clean.replace("Keep intact", "Changed!")
    res_bad = verify_semantic_repair(
        before_html=before,
        after_html=after_dirty,
        rule_id="aria-required-children",
        target_selector="#tl",
        patch_kind="markup",
        axe_before_nodes=1,
        axe_after_nodes=0,
        new_violations=0,
    )
    assert res_bad.outcome == "FAILED"
    assert res_bad.preservation_ok is False


def test_partial_and_unreproduced_outcomes() -> None:
    before = '<!doctype html><html lang="en"><body><main><button id="b1"><svg aria-hidden="true"></svg></button></main></body></html>'
    after = '<!doctype html><html lang="en"><body><main><button id="b1" aria-label="Save"><svg aria-hidden="true"></svg></button></main></body></html>'
    res_partial = verify_semantic_repair(
        before_html=before,
        after_html=after,
        rule_id="button-name",
        target_selector="#b1",
        patch_kind="markup",
        axe_before_nodes=2,
        axe_after_nodes=1,
        new_violations=0,
    )
    assert res_partial.outcome == "PARTIALLY_VERIFIED"

    res_mr = verify_semantic_repair(
        before_html=before,
        after_html=after,
        rule_id="button-name",
        target_selector="#b1",
        patch_kind="markup",
        axe_before_nodes=0,
        axe_after_nodes=0,
        new_violations=0,
    )
    assert res_mr.outcome == "MANUAL_REVIEW"


async def test_chrome_verify_service_rejects_generic_name_and_verifies_valid_fix(tmp_path: Path) -> None:
    doc = (
        '<!doctype html><html lang="en"><head><title>Verify E2E</title></head><body><main>'
        '<label>Account email</label><input id="email" type="email">'
        '<button id="icon-btn" type="button"><svg aria-hidden="true"></svg></button>'
        "</main></body></html>"
    )
    ev_dir = tmp_path / "evidence"
    scan_ev = ev_dir / "scan-d3"
    scan_ev.mkdir(parents=True, exist_ok=True)
    doc_path = scan_ev / "page.html"
    doc_path.write_text(doc, encoding="utf-8")

    settings = Settings(
        _env_file=None,
        env="test",
        database_url=f"sqlite+aiosqlite:///{tmp_path}/d3.db",
        evidence_dir=ev_dir,
        frontend_dist=tmp_path / "fd",
        browser_enabled=True,
        log_level="WARNING",
    )
    engine = build_engine(settings.database_url)
    factory = build_session_factory(engine)
    await init_db(engine, factory)
    browser = BrowserManager(headless=True, engine="chromium", channel="chrome")
    assert await browser.start(), browser.last_error

    try:
        async with factory() as session:
            session.add(
                Scan(
                    id="scan-d3",
                    status="completed",
                    target_type="url",
                    target_input="https://example.com/",
                    wcag_level="AA",
                    ruleset="wcag2a,wcag2aa",
                    viewport_json='{"width":1280,"height":800}',
                    total_issues=2,
                )
            )
            session.add(
                ScanPage(
                    id="page-d3",
                    scan_id="scan-d3",
                    url="https://example.com/",
                    document_path="page.html",
                )
            )
            session.add(
                Issue(
                    id="issue-good",
                    scan_id="scan-d3",
                    page_id="page-d3",
                    rule_id="label",
                    impact="critical",
                    principle="perceivable",
                    title="Form elements must have labels",
                    wcag_tags='["wcag412"]',
                    node_count=1,
                    fingerprint="fp-good",
                )
            )
            session.add(
                IssueNode(
                    id="node-good",
                    issue_id="issue-good",
                    ordinal=0,
                    target_selectors='["#email"]',
                    html_snippet='<input id="email" type="email">',
                    failure_summary="No label",
                )
            )
            session.add(
                Repair(
                    id="rep-good",
                    issue_id="issue-good",
                    provider="null",
                    prompt_hash="ph-good",
                    patch_kind="markup",
                    language="html",
                    code_before='<input id="email" type="email">',
                    code_after='<input id="email" type="email" aria-label="Account email">',
                    status="suggested",
                )
            )
            session.add(
                Issue(
                    id="issue-bad",
                    scan_id="scan-d3",
                    page_id="page-d3",
                    rule_id="button-name",
                    impact="serious",
                    principle="robust",
                    title="Buttons must have discernible text",
                    wcag_tags='["wcag412"]',
                    node_count=1,
                    fingerprint="fp-bad",
                )
            )
            session.add(
                IssueNode(
                    id="node-bad",
                    issue_id="issue-bad",
                    ordinal=0,
                    target_selectors='["#icon-btn"]',
                    html_snippet='<button id="icon-btn" type="button"><svg aria-hidden="true"></svg></button>',
                    failure_summary="No name",
                )
            )
            session.add(
                Repair(
                    id="rep-bad",
                    issue_id="issue-bad",
                    provider="null",
                    prompt_hash="ph-bad",
                    patch_kind="markup",
                    language="html",
                    code_before='<button id="icon-btn" type="button"><svg aria-hidden="true"></svg></button>',
                    code_after='<button id="icon-btn" type="button" aria-label="button"><svg aria-hidden="true"></svg></button>',
                    status="suggested",
                )
            )
            await session.commit()

            v_good = await verify_service.verify(session, settings, browser, "rep-good")
            assert v_good.status == "pass", f"notes={v_good.notes} checks={v_good.evidence.semantic_checks if v_good.evidence else None}"
            assert v_good.evidence is not None
            assert v_good.evidence.semantic_outcome == "VERIFIED"

            v_bad = await verify_service.verify(session, settings, browser, "rep-bad")
            assert v_bad.status == "fail"
            assert v_bad.evidence is not None
            assert v_bad.evidence.semantic_outcome == "FAILED"
    finally:
        await browser.stop()
        await engine.dispose()


def test_unrelated_markup_preserved_allows_target_tag_change() -> None:
    """Regression: heading-order h4 -> h2 must count as preserved.

    The previous benchmark oracle diffed flat (tag, id, class) tuples, so any
    tag change on the target produced two diff entries and always failed.
    """
    from app.repair.verification_engine import unrelated_markup_preserved

    before = (
        '<!doctype html><html lang="en"><body><main>'
        '<h1>Release Notes</h1><h4 id="t">Security Fixes</h4>'
        '<p>Updated TLS defaults.</p></main></body></html>'
    )
    after = before.replace("<h4 id=\"t\">", "<h2 id=\"t\">").replace("</h4>", "</h2>")
    assert unrelated_markup_preserved(before, after, "#t") is True


def test_unrelated_markup_preserved_flags_outside_changes() -> None:
    from app.repair.verification_engine import unrelated_markup_preserved

    before = (
        '<!doctype html><html lang="en"><body><main>'
        '<h1>Release Notes</h1><h4 id="t">Security Fixes</h4>'
        '<p>Updated TLS defaults.</p><button id="other">Go</button></main></body></html>'
    )
    after_target_only = before.replace("<h4 id=\"t\">", "<h2 id=\"t\">").replace("</h4>", "</h2>")
    assert unrelated_markup_preserved(before, after_target_only, "#t") is True

    # Unrelated sibling attribute changed -> not preserved
    after_sibling = after_target_only.replace('<button id="other">', '<button id="other" class="x">')
    assert unrelated_markup_preserved(before, after_sibling, "#t") is False

    # Element added outside the target subtree -> not preserved
    after_added = after_target_only.replace("</main>", "<div id=\"injected\"></div></main>")
    assert unrelated_markup_preserved(before, after_added, "#t") is False

    # Element added inside the target subtree -> still preserved
    after_inner = after_target_only.replace("Security Fixes</h2>", "Security Fixes<span>!</span></h2>")
    assert unrelated_markup_preserved(before, after_inner, "#t") is True


def test_unrelated_markup_preserved_unknown_target() -> None:
    from app.repair.verification_engine import unrelated_markup_preserved

    doc = '<!doctype html><html><body><p id="x">hi</p></body></html>'
    assert unrelated_markup_preserved(doc, doc, "#missing") is None
    assert unrelated_markup_preserved(doc, doc, None) is None


def test_unrelated_markup_preserved_nested_multi_child_target() -> None:
    """A nested, multi-child target may change internally but nothing outside it."""
    from app.repair.verification_engine import unrelated_markup_preserved

    before = (
        '<!doctype html><html lang="en"><body><main>'
        '<nav><a href="/a">A</a></nav>'
        '<section id="t"><h2>Title</h2><p>Keep me</p><span>Tail</span></section>'
        '<footer><p>Footer text</p></footer></main></body></html>'
    )
    # Two separate descendants of the target change -> still preserved.
    after_inner = before.replace("<h2>Title</h2>", "<h3>Title</h3>").replace(
        "<span>Tail</span>", "<span>Tail!</span>"
    )
    assert unrelated_markup_preserved(before, after_inner, "#t") is True

    # An element before the target changes -> not preserved.
    after_nav = before.replace('<a href="/a">A</a>', '<a href="/b">B</a>')
    assert unrelated_markup_preserved(before, after_nav, "#t") is False

    # An element after the target changes -> not preserved.
    after_footer = before.replace("<p>Footer text</p>", "<p>Changed</p>")
    assert unrelated_markup_preserved(before, after_footer, "#t") is False


def test_unrelated_markup_preserved_ignores_sandbox_meta_only() -> None:
    """Sandbox-injected charset/CSP metas must not fail preservation, but a real
    author ``meta`` change outside the target must still be detected."""
    from app.repair.verification_engine import unrelated_markup_preserved

    before = (
        '<!doctype html><html lang="en"><head><title>t</title>'
        '<meta name="description" content="original"></head>'
        '<body><main><h4 id="t">Heading</h4></main></body></html>'
    )
    after_injected = before.replace(
        "<head>",
        '<head><meta charset="utf-8">'
        '<meta http-equiv="Content-Security-Policy" content="x">',
    ).replace('<h4 id="t">', '<h2 id="t">').replace("</h4>", "</h2>")
    assert unrelated_markup_preserved(before, after_injected, "#t") is True

    after_meta = before.replace('content="original"', 'content="hijacked"')
    assert unrelated_markup_preserved(before, after_meta, "#t") is False


def test_unrelated_markup_preserved_malformed_html_is_conservative() -> None:
    """Malformed markup must not crash and must never fabricate a pass."""
    from app.repair.verification_engine import unrelated_markup_preserved

    # Unclosed container: the unclosed ancestor is still collected, so a change
    # to it cannot slip through as a false preservation pass.
    before = '<html lang="en"><body><div><p id="t">stays</p>'
    after = '<html lang="en"><body><div><p id="t">stays</p>'
    assert unrelated_markup_preserved(before, after, "#t") is True

    after_bad = '<html lang="en"><body class="x"><div><p id="t">stays</p>'
    assert unrelated_markup_preserved(before, after_bad, "#t") is False

    # A selector that cannot be resolved is unknown, never a silent pass.
    assert unrelated_markup_preserved(before, after, "#no-such-id") is None


def test_verify_engine_and_shared_oracle_agree_on_preservation() -> None:
    """WS-A: the semantic engine uses the same contract as the shared oracle."""
    from app.repair.verification_engine import unrelated_markup_preserved, verify_semantic_repair

    before = (
        '<!doctype html><html lang="en"><body><main>'
        '<h1>Title</h1><h4 id="t">Section</h4>'
        '<p>Unrelated paragraph.</p></main></body></html>'
    )
    after_ok = before.replace('<h4 id="t">', '<h2 id="t">').replace("</h4>", "</h2>")
    after_bad = after_ok.replace("<p>Unrelated paragraph.</p>", "<p>Altered paragraph.</p>")

    assert unrelated_markup_preserved(before, after_ok, "#t") is True
    assert unrelated_markup_preserved(before, after_bad, "#t") is False

    ok = verify_semantic_repair(
        before_html=before,
        after_html=after_ok,
        rule_id="heading-order",
        target_selector="#t",
        patch_kind="markup",
        axe_before_nodes=1,
        axe_after_nodes=0,
        new_violations=0,
    )
    bad = verify_semantic_repair(
        before_html=before,
        after_html=after_bad,
        rule_id="heading-order",
        target_selector="#t",
        patch_kind="markup",
        axe_before_nodes=1,
        axe_after_nodes=0,
        new_violations=0,
    )
    assert ok.preservation_ok is True
    assert bad.preservation_ok is False
    assert "Unrelated DOM elements outside the target subtree were modified." in bad.reasons
