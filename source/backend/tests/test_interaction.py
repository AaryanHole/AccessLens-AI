"""Playwright interaction intelligence tests and live-path wiring checks."""

from __future__ import annotations

from typing import Any, Awaitable, Callable

import pytest

from app.scanner.deterministic import Finding
from app.scanner.interaction import (
    INTERACTION_SOURCE,
    detect_keyboard_trap,
    dynamic_changes,
    form_feedback_associated,
    form_feedback_changed,
    interaction_equivalent_axe_rules,
    make_interaction_finding,
)
from app.scanner.interaction_pipeline import (
    InteractionScanResult,
    collect_interaction_scan,
    interaction_finding_to_benchmark_finding,
    interaction_issue_drafts,
    interaction_manual_review_summary,
    visual_focus_issue_drafts,
)


async def _with_page(
    html: str,
    callback: Callable[[Any], Awaitable[Any]],
) -> Any:
    from app.scanner.browser import BrowserManager

    browser = BrowserManager(headless=True)
    started = await browser.start()
    if not started:
        pytest.skip("Chromium unavailable")
    try:
        context = await browser.new_context(viewport={"width": 1280, "height": 800})
        page = await context.new_page()
        try:
            await page.set_content(html, wait_until="load")
            return await callback(page)
        finally:
            await context.close()
    finally:
        await browser.stop()


async def _browser_info() -> dict[str, Any] | None:
    from app.scanner.browser import BrowserManager

    browser = BrowserManager(headless=True)
    started = await browser.start()
    if not started:
        return None
    try:
        return {
            "driver": "Playwright Python",
            "driver_version": "1.65.3",
            "chromium_version": "159.0.8154.6",
            "headless": True,
            "note": "Playwright Chromium only; live Firefox is not installed in this environment.",
        }
    finally:
        await browser.stop()


# ---------------------------------------------------------------------------
# Focus order
# ---------------------------------------------------------------------------

FOCUS_ORDER_HTML = """<!doctype html><html lang="en"><body>
<button id="first">First</button>
<button id="positive" tabindex="2">Positive</button>
<button id="third">Third</button>
</body></html>"""


@pytest.mark.asyncio
async def test_interaction_focus_order_confirmed_and_mapped_to_tabindex() -> None:
    async def run(page: Any) -> InteractionScanResult:
        return await collect_interaction_scan(page, FOCUS_ORDER_HTML, axe_findings=[])

    result = await _with_page(FOCUS_ORDER_HTML, run)
    focus_findings = [
        finding for finding in result.findings if finding.rule_id == "interaction-focus-order"
    ]
    assert len(focus_findings) == 1
    finding = focus_findings[0]
    assert finding.source == INTERACTION_SOURCE
    assert finding.confirmed_failure is True
    assert finding.manual_review_required is False
    assert finding.confidence == "high"
    assert finding.scored_rule_id == "tabindex"
    assert finding.wcag_criterion == "2.4.3 Focus Order"
    assert finding.dom_evidence["selector"] == "#positive"
    assert finding.dom_evidence["tabindex"] == 2
    assert finding.dom_evidence["preceding_normal_selectors"] == ["#first"]
    assert result.checks["interaction-focus-order"]["status"] == "ran"


@pytest.mark.asyncio
async def test_interaction_focus_order_suppresses_axe_duplicate() -> None:
    axe = [{"rule_id": "tabindex", "node_id": "positive", "selector": "#positive"}]

    async def run(page: Any) -> InteractionScanResult:
        return await collect_interaction_scan(page, FOCUS_ORDER_HTML, axe_findings=axe)

    result = await _with_page(FOCUS_ORDER_HTML, run)
    assert not [
        finding for finding in result.findings if finding.rule_id == "interaction-focus-order"
    ]
    suppressed = [
        finding
        for finding in result.suppressed_duplicates
        if finding.rule_id == "interaction-focus-order"
    ]
    assert len(suppressed) == 1
    assert suppressed[0].duplicate_of == ["axe::tabindex::positive"]


# ---------------------------------------------------------------------------
# Keyboard trap
# ---------------------------------------------------------------------------

TRAP_HTML = """<!doctype html><html lang="en"><body>
<button id="a">A</button><button id="b">B</button><button id="out">Out</button>
<script>
document.addEventListener('keydown', function (event) {
  if (event.key !== 'Tab') return;
  var active = document.activeElement;
  if (!active || (active.id !== 'a' && active.id !== 'b')) return;
  event.preventDefault();
  var next = active.id === 'a' ? 'b' : 'a';
  document.getElementById(next).focus();
});
</script>
</body></html>"""

ACCESSIBLE_KEYBOARD_HTML = """<!doctype html><html lang="en"><body>
<button id="a">A</button><button id="b">B</button><button id="out">Out</button>
</body></html>"""


@pytest.mark.asyncio
async def test_interaction_keyboard_trap_confirmed() -> None:
    async def run(page: Any) -> InteractionScanResult:
        return await collect_interaction_scan(page, TRAP_HTML, axe_findings=[])

    result = await _with_page(TRAP_HTML, run)
    traps = [
        finding for finding in result.findings if finding.rule_id == "interaction-keyboard-trap"
    ]
    assert len(traps) == 1
    finding = traps[0]
    assert finding.confirmed_failure is True
    assert finding.manual_review_required is False
    assert finding.confidence == "high"
    assert finding.wcag_criterion == "2.1.2 No Keyboard Trap"
    assert finding.dom_evidence["cycle"] == ["#a", "#b"]
    assert "#out" in finding.dom_evidence["unreachable_tabbables"]
    assert result.checks["interaction-keyboard-trap"]["probe_count"] == 1


@pytest.mark.asyncio
async def test_interaction_keyboard_trap_accessible_has_no_finding() -> None:
    async def run(page: Any) -> InteractionScanResult:
        return await collect_interaction_scan(page, ACCESSIBLE_KEYBOARD_HTML, axe_findings=[])

    result = await _with_page(ACCESSIBLE_KEYBOARD_HTML, run)
    assert not [
        finding for finding in result.findings if finding.rule_id == "interaction-keyboard-trap"
    ]
    assert result.checks["interaction-keyboard-trap"]["status"] == "ran"


def test_detect_keyboard_trap_ignores_dialog_containment() -> None:
    tabbables = [
        {"selector": "#a"},
        {"selector": "#b"},
        {"selector": "#out"},
    ]
    sequence = [
        {"selector": "#a", "in_dialog": True},
        {"selector": "#b", "in_dialog": True},
        {"selector": "#a", "in_dialog": True},
    ]
    assert detect_keyboard_trap(sequence, tabbables) is None
    sequence[0]["in_dialog"] = False
    sequence[1]["in_dialog"] = False
    sequence[2]["in_dialog"] = False
    trap = detect_keyboard_trap(sequence, tabbables)
    assert trap is not None
    assert trap["cycle"] == ["#a", "#b"]
    assert trap["unreachable"] == ["#out"]


# ---------------------------------------------------------------------------
# Dialog focus, Escape and restoration
# ---------------------------------------------------------------------------

DIALOG_FOCUS_FAIL_HTML = """<!doctype html><html lang="en"><body>
<button id="open" aria-haspopup="dialog">Open</button>
<div id="dlg" role="dialog" aria-modal="true" aria-labelledby="title" style="display:none">
  <h2 id="title">Dialog</h2><button id="confirm">Confirm</button>
</div>
<script>
document.getElementById('open').addEventListener('click', function () {
  document.getElementById('dlg').style.display = 'block';
});
document.addEventListener('keydown', function (event) {
  if (event.key === 'Escape') document.getElementById('dlg').style.display = 'none';
});
</script>
</body></html>"""

DIALOG_RESTORE_FAIL_HTML = """<!doctype html><html lang="en"><body>
<button id="open" aria-haspopup="dialog">Open</button>
<div id="dlg" role="dialog" aria-label="Dialog" style="display:none">
  <button id="confirm">Confirm</button>
</div>
<script>
document.getElementById('open').addEventListener('click', function () {
  document.getElementById('dlg').style.display = 'block';
  document.getElementById('confirm').focus();
});
document.addEventListener('keydown', function (event) {
  if (event.key === 'Escape') {
    document.getElementById('dlg').style.display = 'none';
    document.getElementById('confirm').blur();
  }
});
</script>
</body></html>"""

DIALOG_ESCAPE_FAIL_HTML = """<!doctype html><html lang="en"><body>
<button id="open" aria-haspopup="dialog">Open</button>
<div id="dlg" role="dialog" aria-label="Dialog" style="display:none">
  <button id="confirm">Confirm</button>
  <button id="close">Close</button>
</div>
<script>
document.getElementById('open').addEventListener('click', function () {
  document.getElementById('dlg').style.display = 'block';
  document.getElementById('confirm').focus();
});
</script>
</body></html>"""

STATIC_DIALOG_HTML = """<!doctype html><html lang="en"><body>
<div id="static-dlg" role="dialog" aria-label="Static dialog"><p>Visible on load.</p></div>
</body></html>"""

ACCESSIBLE_DIALOG_HTML = """<!doctype html><html lang="en"><body>
<button id="open" aria-haspopup="dialog">Open</button>
<div id="dlg" role="dialog" aria-label="Dialog" style="display:none">
  <button id="confirm">Confirm</button>
</div>
<script>
document.getElementById('open').addEventListener('click', function () {
  document.getElementById('dlg').style.display = 'block';
  document.getElementById('confirm').focus();
});
document.addEventListener('keydown', function (event) {
  if (event.key === 'Escape') {
    document.getElementById('dlg').style.display = 'none';
    document.getElementById('open').focus();
  }
});
</script>
</body></html>"""


@pytest.mark.asyncio
async def test_dialog_focus_not_moved_is_confirmed() -> None:
    async def run(page: Any) -> InteractionScanResult:
        return await collect_interaction_scan(page, DIALOG_FOCUS_FAIL_HTML, axe_findings=[])

    result = await _with_page(DIALOG_FOCUS_FAIL_HTML, run)
    focus_findings = [
        finding for finding in result.findings if finding.rule_id == "interaction-dialog-focus"
    ]
    assert len(focus_findings) == 1
    finding = focus_findings[0]
    assert finding.confirmed_failure is True
    assert finding.manual_review_required is False
    assert finding.dom_evidence["selector"] == "#dlg"
    assert finding.dom_evidence["trigger_selector"] == "#open"
    assert finding.dom_evidence["focus_inside_dialog"] is False


@pytest.mark.asyncio
async def test_dialog_focus_restoration_failure_is_confirmed() -> None:
    async def run(page: Any) -> InteractionScanResult:
        return await collect_interaction_scan(page, DIALOG_RESTORE_FAIL_HTML, axe_findings=[])

    result = await _with_page(DIALOG_RESTORE_FAIL_HTML, run)
    assert not [
        finding for finding in result.findings if finding.rule_id == "interaction-dialog-focus"
    ]
    restore = [
        finding
        for finding in result.findings
        if finding.rule_id == "interaction-focus-restoration"
    ]
    assert len(restore) == 1
    finding = restore[0]
    assert finding.confirmed_failure is True
    assert finding.manual_review_required is False
    assert finding.dom_evidence["trigger_selector"] == "#open"
    assert finding.dom_evidence["dialog_selector"] == "#dlg"
    assert finding.dom_evidence["close_method"] == "escape"


@pytest.mark.asyncio
async def test_dialog_escape_not_closing_is_manual_review() -> None:
    async def run(page: Any) -> InteractionScanResult:
        return await collect_interaction_scan(page, DIALOG_ESCAPE_FAIL_HTML, axe_findings=[])

    result = await _with_page(DIALOG_ESCAPE_FAIL_HTML, run)
    escape = [
        finding for finding in result.findings if finding.rule_id == "interaction-escape-close"
    ]
    assert len(escape) == 1
    finding = escape[0]
    assert finding.manual_review_required is True
    assert finding.confirmed_failure is False
    assert finding.confidence == "medium"
    assert finding.uncertainty
    assert not [
        finding
        for finding in result.findings
        if finding.rule_id == "interaction-focus-restoration"
    ]


@pytest.mark.asyncio
async def test_dialog_escape_ignored_without_keyboard_close_is_confirmed() -> None:
    html = """<!doctype html><html lang="en"><body>
<button id="open" aria-haspopup="dialog" aria-controls="dlg">Open</button>
<div id="dlg" role="dialog" aria-label="Dialog" style="display:none">
  <div id="fake-close" role="button">Close</div>
</div>
<script>
document.getElementById('open').addEventListener('click', function () {
  document.getElementById('dlg').style.display = 'block';
});
</script></body></html>"""

    async def run(page: Any) -> InteractionScanResult:
        return await collect_interaction_scan(page, html, axe_findings=[])

    result = await _with_page(html, run)
    escape = [
        finding for finding in result.findings if finding.rule_id == "interaction-escape-close"
    ]
    assert len(escape) == 1
    assert escape[0].confirmed_failure is True
    assert escape[0].manual_review_required is False
    assert escape[0].dom_evidence["keyboard_close_control_found"] is False


@pytest.mark.asyncio
async def test_visible_static_dialog_is_manual_review_not_confirmed() -> None:
    async def run(page: Any) -> InteractionScanResult:
        return await collect_interaction_scan(page, STATIC_DIALOG_HTML, axe_findings=[])

    result = await _with_page(STATIC_DIALOG_HTML, run)
    dialogs = [
        finding for finding in result.findings if finding.rule_id == "interaction-dialog-focus"
    ]
    assert len(dialogs) == 1
    finding = dialogs[0]
    assert finding.manual_review_required is True
    assert finding.confirmed_failure is False
    assert finding.confidence == "low"
    assert finding.dom_evidence["visible_on_load"] is True
    assert finding.dom_evidence["observed_open_transition"] is False


@pytest.mark.asyncio
async def test_accessible_dialog_has_no_interaction_findings() -> None:
    async def run(page: Any) -> InteractionScanResult:
        return await collect_interaction_scan(page, ACCESSIBLE_DIALOG_HTML, axe_findings=[])

    result = await _with_page(ACCESSIBLE_DIALOG_HTML, run)
    assert result.findings == []
    assert result.checks["interaction-dialog-focus"]["probe_count"] == 1
    assert result.checks["interaction-focus-restoration"]["probe_count"] == 1


# ---------------------------------------------------------------------------
# Form validation
# ---------------------------------------------------------------------------

FORM_UNASSOCIATED_HTML = """<!doctype html><html lang="en"><body>
<form id="signup" novalidate>
  <label for="email">Email</label>
  <input id="email" name="email">
  <button id="submit" type="submit">Send</button>
  <div id="feedback"></div>
</form>
<script>
document.getElementById('signup').addEventListener('submit', function (event) {
  event.preventDefault();
  document.getElementById('feedback').textContent = 'Email is required';
});
</script>
</body></html>"""

FORM_ASSOCIATED_HTML = """<!doctype html><html lang="en"><body>
<form id="signup" novalidate>
  <label for="email">Email</label>
  <input id="email" name="email" aria-describedby="feedback">
  <button id="submit" type="submit">Send</button>
  <div id="feedback"></div>
</form>
<script>
document.getElementById('signup').addEventListener('submit', function (event) {
  event.preventDefault();
  document.getElementById('email').setAttribute('aria-invalid', 'true');
  document.getElementById('feedback').textContent = 'Email is required';
});
</script>
</body></html>"""


@pytest.mark.asyncio
async def test_form_validation_unassociated_feedback_is_manual_review() -> None:
    async def run(page: Any) -> InteractionScanResult:
        return await collect_interaction_scan(page, FORM_UNASSOCIATED_HTML, axe_findings=[])

    result = await _with_page(FORM_UNASSOCIATED_HTML, run)
    forms = [
        finding
        for finding in result.findings
        if finding.rule_id == "interaction-form-validation"
    ]
    assert len(forms) == 1
    finding = forms[0]
    assert finding.manual_review_required is True
    assert finding.confirmed_failure is False
    assert finding.confidence == "medium"
    assert finding.dom_evidence["feedback_observed"] is True
    assert finding.dom_evidence["programmatic_association"] is False
    assert result.checks["interaction-form-validation"]["status"] == "ran"


@pytest.mark.asyncio
async def test_form_validation_associated_feedback_has_no_finding() -> None:
    async def run(page: Any) -> InteractionScanResult:
        return await collect_interaction_scan(page, FORM_ASSOCIATED_HTML, axe_findings=[])

    result = await _with_page(FORM_ASSOCIATED_HTML, run)
    assert not [
        finding
        for finding in result.findings
        if finding.rule_id == "interaction-form-validation"
    ]
    assert result.checks["interaction-form-validation"]["probe_count"] == 1


def test_form_feedback_helpers() -> None:
    before = {
        "form_text": "Email Send",
        "body_text": "Email Send",
        "alerts_text": "",
        "controls": [
            {
                "selector": "#email",
                "aria_invalid": "",
                "described_text": "",
                "errormessage_text": "",
            }
        ],
    }
    after = {
        "form_text": "Email Send Email is required",
        "body_text": "Email Send Email is required",
        "alerts_text": "",
        "controls": [
            {
                "selector": "#email",
                "aria_invalid": "true",
                "described_text": "Email is required",
                "errormessage_text": "",
            }
        ],
    }
    assert form_feedback_changed(before, after) is True
    assert form_feedback_associated(before, after) is True
    unassociated = {
        **after,
        "controls": [
            {
                "selector": "#email",
                "aria_invalid": "",
                "described_text": "",
                "errormessage_text": "",
            }
        ],
    }
    assert form_feedback_associated(before, unassociated) is False


# ---------------------------------------------------------------------------
# Dynamic updates
# ---------------------------------------------------------------------------

DYNAMIC_OUTSIDE_LIVE_HTML = """<!doctype html><html lang="en"><body>
<button id="refresh" type="button" data-safe-interaction>Refresh</button>
<div id="content">Initial</div>
<script>
document.getElementById('refresh').addEventListener('click', function () {
  document.getElementById('content').textContent = 'Updated content';
});
</script>
</body></html>"""

DYNAMIC_LIVE_HTML = """<!doctype html><html lang="en"><body>
<button id="refresh" type="button" data-safe-interaction>Refresh</button>
<div id="content" aria-live="polite">Initial</div>
<script>
document.getElementById('refresh').addEventListener('click', function () {
  document.getElementById('content').textContent = 'Updated content';
});
</script>
</body></html>"""


@pytest.mark.asyncio
async def test_dynamic_update_outside_live_region_is_manual_review() -> None:
    async def run(page: Any) -> InteractionScanResult:
        return await collect_interaction_scan(page, DYNAMIC_OUTSIDE_LIVE_HTML, axe_findings=[])

    result = await _with_page(DYNAMIC_OUTSIDE_LIVE_HTML, run)
    updates = [
        finding
        for finding in result.findings
        if finding.rule_id == "interaction-dynamic-update"
    ]
    assert len(updates) == 1
    finding = updates[0]
    assert finding.manual_review_required is True
    assert finding.confirmed_failure is False
    assert finding.confidence == "medium"
    assert finding.dom_evidence["outside_live_region"] is True
    assert finding.dom_evidence["changed_elements"][0]["selector"] == "#content"


@pytest.mark.asyncio
async def test_dynamic_update_inside_live_region_has_no_finding() -> None:
    async def run(page: Any) -> InteractionScanResult:
        return await collect_interaction_scan(page, DYNAMIC_LIVE_HTML, axe_findings=[])

    result = await _with_page(DYNAMIC_LIVE_HTML, run)
    assert not [
        finding
        for finding in result.findings
        if finding.rule_id == "interaction-dynamic-update"
    ]
    assert result.checks["interaction-dynamic-update"]["probe_count"] == 1


def test_dynamic_changes_excludes_live_and_clicked_control() -> None:
    before = {"#button": "Refresh", "#content": "Initial"}
    after = {"#button": "Refreshing", "#content": "Updated"}
    changed = dynamic_changes(before, after, exclude=["#button"])
    assert list(changed) == ["#content"]
    assert changed["#content"]["before"] == "Initial"
    assert changed["#content"]["after"] == "Updated"


# ---------------------------------------------------------------------------
# Missing page, unified model, drafts and evaluator
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_interaction_scan_without_page_records_uncertainty() -> None:
    result = await collect_interaction_scan(None, "<html></html>")
    assert result.page_used is False
    assert result.findings == []
    assert result.uncertainties
    assert all(entry["status"] == "skipped" for entry in result.checks.values())


def test_interaction_finding_model_drafts_and_manual_summary() -> None:
    confirmed = make_interaction_finding(
        rule_id="interaction-keyboard-trap",
        selector="#trap",
        target_id="trap",
        dom_evidence={"cycle": ["#trap"], "unreachable_tabbables": ["#out"]},
        supporting_observations=["Focus cycled."],
    )
    manual = make_interaction_finding(
        rule_id="interaction-escape-close",
        selector="#dialog",
        target_id="dialog",
        dom_evidence={"escape_closed_dialog": False},
        supporting_observations=["Escape left the dialog open."],
        confidence="medium",
        uncertainty="Escape may not be the intended close method.",
        manual_review_required=True,
    )
    assert confirmed.source == INTERACTION_SOURCE
    assert confirmed.confirmed_failure is True
    assert confirmed.dom_evidence["rule"] == "interaction-keyboard-trap"
    assert confirmed.wcag_criterion == "2.1.2 No Keyboard Trap"
    assert manual.manual_review_required is True
    assert manual.confirmed_failure is False

    result = InteractionScanResult(
        findings=[confirmed, manual],
        page_used=True,
        checks={"interaction-keyboard-trap": {"status": "ran", "note": None, "probe_count": 1}},
    )
    drafts = interaction_issue_drafts(result)
    assert [draft.rule_id for draft in drafts] == ["interaction-keyboard-trap"]
    draft = drafts[0]
    assert draft.nodes[0].target == ["#trap"]
    assert draft.fingerprint.startswith("sha1:")
    assert INTERACTION_SOURCE in draft.description
    assert "4.1.3" not in draft.description
    assert draft.wcag_tags == ["wcag212"]
    lines = interaction_manual_review_summary(result)
    assert len(lines) == 1
    assert "interaction-escape-close" in lines[0]
    assert "manual review" in lines[0]

    converted = interaction_finding_to_benchmark_finding(confirmed)
    assert converted["rule_id"] == "interaction-keyboard-trap"
    assert converted["interaction_rule_id"] == "interaction-keyboard-trap"
    assert converted["kind"] == "violation"
    assert converted["source"] == INTERACTION_SOURCE
    assert converted["wcag_criterion"] == "2.1.2 No Keyboard Trap"

    payload = result.to_run_payload()
    serialized = payload["findings"][0]
    for field in (
        "source",
        "rule_id",
        "dom_evidence",
        "wcag_criterion",
        "supporting_observations",
        "confidence",
        "uncertainty",
        "duplicate_of",
        "manual_review_required",
    ):
        assert field in serialized
    assert payload["checks"]
    assert interaction_equivalent_axe_rules("interaction-focus-order") == {"tabindex"}
    assert interaction_equivalent_axe_rules("interaction-keyboard-trap") == set()


def test_evaluator_reports_interaction_separately_and_zero_duplicates() -> None:
    from benchmark.evaluator import score_detection

    dataset = {"cases": [{"id": "c", "checks": []}]}
    interaction_payload = {
        "page_used": True,
        "checks": {
            "interaction-focus-order": {"status": "ran", "note": None, "probe_count": 1}
        },
        "uncertainties": [],
        "counts_by_rule": {"interaction-focus-order": {}, "interaction-form-validation": {}},
        "findings": [
            {
                "rule_id": "interaction-focus-order",
                "source": INTERACTION_SOURCE,
                "node_key": "positive",
                "selector": "#positive",
                "dom_evidence": {"selector": "#positive", "target_id": "positive"},
                "confidence": "high",
                "manual_review_required": False,
                "confirmed_failure": True,
                "scored_rule_id": "tabindex",
                "wcag_criterion": "2.4.3 Focus Order",
                "supporting_observations": ["Positive tabindex."],
                "uncertainty": None,
                "duplicate_of": [],
            },
            {
                "rule_id": "interaction-form-validation",
                "source": INTERACTION_SOURCE,
                "node_key": "signup",
                "selector": "#signup",
                "dom_evidence": {"selector": "#signup", "target_id": "signup"},
                "confidence": "medium",
                "manual_review_required": True,
                "confirmed_failure": False,
                "scored_rule_id": None,
                "wcag_criterion": "3.3.1 Error Identification",
                "supporting_observations": ["Feedback appeared."],
                "uncertainty": "Manual review is required.",
                "duplicate_of": [],
            },
        ],
        "duplicates_suppressed": [
            {
                "rule_id": "interaction-focus-order",
                "source": INTERACTION_SOURCE,
                "selector": "#other",
                "duplicate_of": ["axe::tabindex::other"],
            }
        ],
    }
    runs = [
        {
            "case_id": "c",
            "repeat": 1,
            "error": None,
            "findings": [],
            "interaction": interaction_payload,
        }
    ]
    result = score_detection(dataset, runs)
    interaction = result["interaction"]
    assert interaction["active"] is True
    assert interaction["cases_with_payload"] == 1
    assert interaction["page_used_cases"] == 1
    assert interaction["total_confirmed_findings"] == 1
    assert interaction["total_manual_review_findings"] == 1
    assert interaction["total_duplicates_suppressed"] == 1
    assert interaction["axe_duplicate_findings"] == 0
    assert interaction["scored_rule_mappings"] == {"tabindex": 1}
    assert interaction["rules"]["interaction-focus-order"]["confirmed_findings"] == 1
    assert (
        interaction["rules"]["interaction-form-validation"]["manual_review_findings"] == 1
    )
    assert interaction["checks_status"]["interaction-focus-order"]["ran"] == 1
    # Interaction findings stay out of the axe unlabelled/manual lists.
    assert result["unlabelled_findings"] == []
    assert result["manual_review_findings"] == []

    duplicate_run = {
        "case_id": "c",
        "repeat": 1,
        "error": None,
        "findings": [
            {
                "rule_id": "tabindex",
                "node_id": "positive",
                "node": "positive",
                "kind": "violation",
            }
        ],
        "interaction": interaction_payload,
    }
    duplicate_result = score_detection(dataset, [duplicate_run])
    assert duplicate_result["interaction"]["axe_duplicate_findings"] == 1


# ---------------------------------------------------------------------------
# Phase 2B improvements: observed keyboard order, native dialogs, visual focus
# ---------------------------------------------------------------------------

FOCUS_ORDER_VISUAL_MISMATCH_HTML = """<!doctype html><html lang="en"><head><style>
.row { display: flex; flex-direction: row-reverse; justify-content: flex-end; gap: 12px; width: 420px; }
.row button { width: 100px; }
</style></head><body>
<div class="row">
  <button id="a">One</button><button id="b">Two</button><button id="c">Three</button>
</div></body></html>"""

NATIVE_DIALOG_NONMODAL_HTML = """<!doctype html><html lang="en"><body>
<button id="open" aria-haspopup="dialog" aria-controls="nat">Open</button>
<dialog id="nat" aria-label="Panel"><button id="nat-btn">Action</button></dialog>
<script>
document.getElementById('open').addEventListener('click', function () {
  document.getElementById('nat').setAttribute('open', '');
});
</script></body></html>"""

NATIVE_DIALOG_SHOWMODAL_HTML = """<!doctype html><html lang="en"><body>
<button id="open" aria-haspopup="dialog" aria-controls="natdlg">Open</button>
<dialog id="natdlg" aria-label="Native dialog"><button id="ok">OK</button></dialog>
<script>
document.getElementById('open').addEventListener('click', function () {
  document.getElementById('natdlg').showModal();
});
</script></body></html>"""

VISUAL_OBSCURED_HTML = """<!doctype html><html lang="en"><head><style>
.cover { position: fixed; top: 0; left: 0; right: 0; height: 140px; background: #fff; z-index: 9999; }
#under { position: absolute; top: 50px; left: 20px; }
</style></head><body>
<div class="cover">Header overlay</div>
<button id="under">Covered</button></body></html>"""

VISUAL_OFFSCREEN_HTML = """<!doctype html><html lang="en"><body>
<button id="visible">Visible</button>
<button id="off" style="position:absolute; left:-600px; top:0; width:140px; height:32px;">Offscreen</button>
</body></html>"""

VISUAL_INDICATOR_REMOVED_HTML = """<!doctype html><html lang="en"><head><style>
button:focus, button:focus-visible { outline: none; box-shadow: none; }
</style></head><body><button id="nofocus">No focus ring</button></body></html>"""

VISUAL_INDICATOR_CLEAR_HTML = """<!doctype html><html lang="en"><head><style>
button { background: #ffffff; color: #111111; }
button:focus, button:focus-visible { outline: 3px solid #111111; outline-offset: 2px; }
</style></head><body><button id="clearfocus">Clear focus</button></body></html>"""


@pytest.mark.asyncio
async def test_focus_order_visual_mismatch_is_manual_review_not_confirmed() -> None:
    async def run(page: Any) -> InteractionScanResult:
        return await collect_interaction_scan(page, FOCUS_ORDER_VISUAL_MISMATCH_HTML, axe_findings=[])

    result = await _with_page(FOCUS_ORDER_VISUAL_MISMATCH_HTML, run)
    findings = [
        finding for finding in result.findings if finding.rule_id == "interaction-focus-order"
    ]
    assert findings
    assert all(finding.manual_review_required for finding in findings)
    assert all(finding.confirmed_failure is False for finding in findings)
    assert any(
        (finding.dom_evidence or {}).get("cause") == "visual-order-mismatch"
        for finding in findings
    )


@pytest.mark.asyncio
async def test_native_nonmodal_dialog_without_focus_is_confirmed() -> None:
    async def run(page: Any) -> InteractionScanResult:
        return await collect_interaction_scan(page, NATIVE_DIALOG_NONMODAL_HTML, axe_findings=[])

    result = await _with_page(NATIVE_DIALOG_NONMODAL_HTML, run)
    dialogs = [
        finding for finding in result.findings if finding.rule_id == "interaction-dialog-focus"
    ]
    assert len(dialogs) == 1
    assert dialogs[0].confirmed_failure is True
    assert dialogs[0].dom_evidence["selector"] == "#nat"


@pytest.mark.asyncio
async def test_native_showmodal_dialog_is_not_reported() -> None:
    async def run(page: Any) -> InteractionScanResult:
        return await collect_interaction_scan(page, NATIVE_DIALOG_SHOWMODAL_HTML, axe_findings=[])

    result = await _with_page(NATIVE_DIALOG_SHOWMODAL_HTML, run)
    assert not [
        finding for finding in result.findings if finding.rule_id == "interaction-dialog-focus"
    ]
    assert result.checks["interaction-dialog-focus"]["probe_count"] == 1


@pytest.mark.asyncio
async def test_visual_focus_obscured_by_fixed_overlay_is_confirmed() -> None:
    async def run(page: Any) -> InteractionScanResult:
        return await collect_interaction_scan(page, VISUAL_OBSCURED_HTML, axe_findings=[])

    result = await _with_page(VISUAL_OBSCURED_HTML, run)
    assert result.visual_checks["interaction-focus-obscured"]["status"] == "ran"
    confirmed = [
        finding
        for finding in result.visual_findings
        if finding.rule_id == "interaction-focus-obscured" and finding.confirmed_failure
    ]
    assert len(confirmed) == 1
    assert confirmed[0].dom_evidence["selector"] == "#under"
    assert confirmed[0].wcag_criterion == "2.4.11 Focus Not Obscured (Minimum)"


@pytest.mark.asyncio
async def test_visual_focus_offscreen_control_is_confirmed() -> None:
    async def run(page: Any) -> InteractionScanResult:
        return await collect_interaction_scan(page, VISUAL_OFFSCREEN_HTML, axe_findings=[])

    result = await _with_page(VISUAL_OFFSCREEN_HTML, run)
    confirmed = [
        finding
        for finding in result.visual_findings
        if finding.rule_id == "interaction-focus-offscreen" and finding.confirmed_failure
    ]
    assert len(confirmed) == 1
    assert confirmed[0].dom_evidence["selector"] == "#off"


@pytest.mark.asyncio
async def test_visual_focus_indicator_removed_is_manual_review_and_clear_passes() -> None:
    async def removed(page: Any) -> InteractionScanResult:
        return await collect_interaction_scan(page, VISUAL_INDICATOR_REMOVED_HTML, axe_findings=[])

    async def clear(page: Any) -> InteractionScanResult:
        return await collect_interaction_scan(page, VISUAL_INDICATOR_CLEAR_HTML, axe_findings=[])

    removed_result = await _with_page(VISUAL_INDICATOR_REMOVED_HTML, removed)
    findings = [
        finding
        for finding in removed_result.visual_findings
        if finding.rule_id == "interaction-focus-indicator"
    ]
    assert len(findings) == 1
    assert findings[0].manual_review_required is True
    assert findings[0].confirmed_failure is False
    assert findings[0].dom_evidence["indicator_detected"] is False

    clear_result = await _with_page(VISUAL_INDICATOR_CLEAR_HTML, clear)
    assert not [
        finding
        for finding in clear_result.visual_findings
        if finding.rule_id == "interaction-focus-indicator"
    ]


def test_visual_focus_payload_and_drafts() -> None:
    confirmed = make_interaction_finding(
        rule_id="interaction-focus-obscured",
        selector="#under",
        dom_evidence={"selector": "#under", "overlay_coverage": 1.0},
        supporting_observations=["A fixed overlay covers the focused element."],
    )
    manual = make_interaction_finding(
        rule_id="interaction-focus-indicator",
        selector="#nofocus",
        dom_evidence={"selector": "#nofocus", "indicator_detected": False},
        supporting_observations=["No computed focus style change."],
        confidence="medium",
        uncertainty="Pseudo-elements are not measured.",
        manual_review_required=True,
    )
    result = InteractionScanResult(
        visual_findings=[confirmed, manual],
        page_used=True,
        visual_checks={
            "interaction-focus-obscured": {"status": "ran", "note": None, "probe_count": 1}
        },
    )
    payload = result.to_run_payload()
    assert "visual_focus" in payload
    assert payload["visual_focus"]["counts_by_rule"]["interaction-focus-obscured"][
        "confirmed_findings"
    ] == 1
    assert len(payload["visual_focus"]["findings"]) == 2
    drafts = visual_focus_issue_drafts(result)
    assert [draft.rule_id for draft in drafts] == ["interaction-focus-obscured"]
    assert drafts[0].wcag_tags == ["wcag2411"]


def test_interaction_fixture_dataset_labels_and_scoring() -> None:
    from pathlib import Path

    from benchmark.interaction_eval import (
        load_interaction_dataset,
        render_interaction_summary,
        score_interaction_runs,
    )

    dataset = load_interaction_dataset()
    cases = dataset["cases"]
    assert 20 <= len(cases) <= 30
    rules_seen: dict[str, set[str]] = {}
    required_fields = (
        "expected_behavior",
        "actual_observed_behavior",
        "expected_status",
        "dom_evidence",
        "wcag_criterion",
        "review_status",
    )
    for case in cases:
        for field in required_fields:
            assert case.get(field), f"{case['id']} missing {field}"
        assert case["review_status"] == "independently-labelled"
        fixture = Path("benchmark/interaction_fixtures") / case["file"]
        assert fixture.is_file(), fixture
        for check in case["checks"]:
            assert check.get("expected"), f"{case['id']} check missing expected status"
            for field in (
                "expected_behavior",
                "actual_observed_behavior",
                "dom_evidence",
                "wcag_criterion",
                "review_status",
            ):
                assert check.get(field), f"{case['id']} check missing {field}"
            rules_seen.setdefault(check["rule_id"], set()).add(check["expected"])
    core_rules = [
        "interaction-keyboard-trap",
        "interaction-focus-order",
        "interaction-dialog-focus",
        "interaction-escape-close",
        "interaction-focus-restoration",
        "interaction-form-validation",
        "interaction-dynamic-update",
    ]
    confirmed_rules = {
        "interaction-keyboard-trap",
        "interaction-focus-order",
        "interaction-dialog-focus",
        "interaction-escape-close",
        "interaction-focus-restoration",
    }
    for rule in core_rules:
        assert "pass" in rules_seen[rule], rule
        if rule in confirmed_rules:
            assert "confirmed" in rules_seen[rule], rule
        else:
            # Form and dynamic-update positives are manual-review by design.
            assert "manual_review" in rules_seen[rule], rule

    small_dataset = {
        "cases": [
            {
                "id": "c1",
                "checks": [
                    {"rule_id": "interaction-keyboard-trap", "node": "a", "expected": "confirmed"},
                    {"rule_id": "interaction-form-validation", "node": "f", "expected": "manual_review"},
                ],
            },
            {
                "id": "c2",
                "checks": [
                    {"rule_id": "interaction-keyboard-trap", "node": "b", "expected": "pass"},
                ],
            },
        ]
    }
    finding = {
        "rule_id": "interaction-keyboard-trap",
        "selector": "#a",
        "dom_evidence": {"selector": "#a", "target_id": "a"},
        "confidence": "high",
        "manual_review_required": False,
        "supporting_observations": ["Cycle observed."],
    }
    manual = {
        "rule_id": "interaction-form-validation",
        "selector": "#f",
        "dom_evidence": {"selector": "#f", "target_id": "f"},
        "confidence": "medium",
        "manual_review_required": True,
        "supporting_observations": ["Feedback unassociated."],
    }
    runs = [
        {"case_id": "c1", "browser": "chromium", "repeat": 1, "findings": [finding, manual], "checks_status": {"interaction-keyboard-trap": {"status": "ran"}}},
        {"case_id": "c1", "browser": "chromium", "repeat": 2, "findings": [finding, manual], "checks_status": {"interaction-keyboard-trap": {"status": "ran"}}},
        {"case_id": "c2", "browser": "chromium", "repeat": 1, "findings": [], "checks_status": {"interaction-keyboard-trap": {"status": "ran"}}},
        {"case_id": "c2", "browser": "chromium", "repeat": 2, "findings": [], "checks_status": {"interaction-keyboard-trap": {"status": "ran"}}},
        {"case_id": "c1", "browser": "firefox", "repeat": 1, "findings": [finding], "checks_status": {"interaction-keyboard-trap": {"status": "ran"}}},
    ]
    scored = score_interaction_runs(small_dataset, runs)
    chromium = scored["browsers"]["chromium"]
    assert chromium["overall"]["tp"] == 1
    assert chromium["overall"]["fp"] == 0
    assert chromium["overall"]["fn"] == 0
    assert chromium["overall"]["tn"] == 2
    assert chromium["manual_routing"]["expected_manual"] == 1
    assert chromium["manual_routing"]["routed_manual"] == 1
    assert chromium["repeatability"]["rate"] == 1.0
    assert scored["browsers"]["firefox"]["manual_routing"]["missed_manual"] == 1
    assert scored["browser_differences"]
    summary = render_interaction_summary(
        {
            "generated_at": "now",
            "dataset": scored["dataset"],
            "browsers": scored["browsers"],
            "browser_run_status": {"chromium": {"status": "ran", "version": "x", "error": None}},
            "browser_differences": scored["browser_differences"],
        }
    )
    assert "Browser differences" in summary
    assert "interaction-keyboard-trap" in summary


@pytest.mark.asyncio
async def test_benchmark_runner_includes_interaction_payload() -> None:
    from app.scanner.browser import BrowserManager
    from benchmark.runner import run_detection_case

    browser = BrowserManager(headless=True)
    if not await browser.start():
        pytest.skip("Chromium unavailable")
    try:
        case = {
            "id": "live-trap",
            "file": "../../backend/app/fixtures/demos/03-keyboard-trap.html",
            "ruleset": "wcag2a,wcag2aa,wcag21a,wcag21aa,best-practice",
        }
        run = await run_detection_case(browser, "live-trap", case, repeat=1)
        assert run["error"] is None
        assert isinstance(run["interaction"], dict)
        assert run["interaction"]["page_used"] is True
        assert run["interaction"]["checks"]["interaction-keyboard-trap"]["status"] == "ran"
        interaction_rules = {
            finding["rule_id"] for finding in run["interaction"]["findings"]
        }
        assert "interaction-keyboard-trap" in interaction_rules
        main_rules = {finding["rule_id"] for finding in run["findings"]}
        assert "interaction-keyboard-trap" not in main_rules
    finally:
        await browser.stop()
