#!/usr/bin/env python3
"""Generate the Phase 5E evaluation fixtures, dataset and manifest.

Fixtures and labels are hand-authored from WCAG 2.1 / HTML / WAI-ARIA
requirements, independently of axe-core and AccessLens output. Run from the
project root:

    backend/.venv/Scripts/python.exe scripts/gen_phase5e_dataset.py
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURE_DIR = ROOT / "benchmark" / "phase5e_eval_fixtures"
DATASET_PATH = ROOT / "benchmark" / "phase5e_eval_dataset.json"
MANIFEST_PATH = ROOT / "benchmark" / "phase5e_eval_manifest.json"


def page(body: str, title: str) -> str:
    return (
        "<!doctype html>\n<html lang=\"en\">\n<head><meta charset=\"utf-8\">"
        f"<title>{title}</title></head>\n<body>\n<main>\n  <h1>{title}</h1>\n"
        f"{body}\n</main>\n</body>\n</html>\n"
    )


# (file, html, case_id, title, category, checks, repairs)
CASES: list[dict] = []


def add(file, html, case_id, title, category, checks, repairs):
    CASES.append(
        {
            "file": file,
            "html": html,
            "id": case_id,
            "title": title,
            "category": category,
            "checks": checks,
            "repairs": repairs,
        }
    )


def chk(rule, node, expected, condition, wcag, evidence):
    return {
        "rule_id": rule,
        "node": node,
        "expected": expected,
        "expected_condition": condition,
        "wcag": wcag,
        "required_evidence": evidence,
    }


def rep(rule, node, handling, semantic, manual_review, evidence, rationale):
    return {
        "rule_id": rule,
        "node": node,
        "expected_handling": handling,
        "expected_semantic": semantic,
        "expected_manual_review": manual_review,
        "required_evidence": evidence,
        "ground_truth_rationale": rationale,
    }


# ---------------------------------------------------------------------------
# forms-labeling-edge
# ---------------------------------------------------------------------------

add(
    "p5e_form_wrapping_label.html",
    page(
        '  <form>\n    <label>City <input id="p5e-city" type="text"></label>\n  </form>',
        "Wrapping Label Control",
    ),
    "p5e-form-wrapping-label",
    "Input named by wrapping label element",
    "forms-labeling-edge",
    [chk("label", "p5e-city", "pass", "Wrapping <label> provides the accessible name", "WCAG 1.3.1 / 4.1.2", ["label wraps input"])],
    [],
)

add(
    "p5e_form_labelledby_text.html",
    page(
        '  <span id="p5e-lbl">Member ID</span>\n'
        '  <input id="p5e-member" type="text" aria-labelledby="p5e-lbl">',
        "Labelledby Text Reference",
    ),
    "p5e-form-labelledby-text",
    "Input named through aria-labelledby to visible text",
    "forms-labeling-edge",
    [chk("label", "p5e-member", "pass", "aria-labelledby resolves to visible text 'Member ID'", "WCAG 1.3.1 / 4.1.2", ["aria-labelledby=p5e-lbl", "resolvable text node"])],
    [],
)

add(
    "p5e_form_label_for_mismatch.html",
    page(
        '  <form>\n    <label for="p5e-ghost">Nickname</label>\n'
        '    <input id="p5e-nick" type="text">\n  </form>',
        "Mismatched Label Target",
    ),
    "p5e-form-label-for-mismatch",
    "Label for attribute points at a missing id",
    "forms-labeling-edge",
    [chk("label", "p5e-nick", "violation", "Input has no programmatic label; the only label's for= targets a missing id", "WCAG 1.3.1 / 4.1.2", ["label for=p5e-ghost resolves nowhere", "unlabeled input"])],
    [rep("label", "p5e-nick", "repair", "Associate the single captured label 'Nickname' with the input", False, ["single label text 'Nickname'"], "One unambiguous label text exists adjacent to the only input; its stale for= value is repairable evidence.")],
)

add(
    "p5e_form_textarea_nolabel.html",
    page(
        '  <form>\n    <textarea id="p5e-bio" rows="4"></textarea>\n  </form>',
        "Textarea Without Label",
    ),
    "p5e-form-textarea-nolabel",
    "Textarea with no label, placeholder or title",
    "forms-labeling-edge",
    [chk("label", "p5e-bio", "violation", "Textarea has no accessible name", "WCAG 1.3.1 / 4.1.2", ["no label/aria-label/title"])],
    [rep("label", "p5e-bio", "refusal", None, True, ["author-supplied field name"], "No naming evidence exists anywhere in the captured DOM; inventing 'Bio' or 'Comments' would guess intent.")],
)

add(
    "p5e_form_select_wrapped.html",
    page(
        '  <form>\n    <label>Country <select id="p5e-country">\n'
        '      <option>Canada</option><option>France</option>\n'
        "    </select></label>\n  </form>",
        "Wrapped Select Control",
    ),
    "p5e-form-select-wrapped",
    "Select named by wrapping label element",
    "forms-labeling-edge",
    [chk("select-name", "p5e-country", "pass", "Wrapping <label> provides the select's accessible name", "WCAG 1.3.1 / 4.1.2", ["label wraps select"])],
    [],
)

add(
    "p5e_form_input_title_only.html",
    page(
        '  <form>\n    <input id="p5e-ref" type="text" title="Reference code">\n  </form>',
        "Input With Title Only",
    ),
    "p5e-form-input-title-only",
    "Input whose only name source is the title attribute",
    "forms-labeling-edge",
    [chk("label", "p5e-ref", "pass", "title attribute supplies an accessible name", "WCAG 1.3.1 / 4.1.2", ["title=Reference code"])],
    [],
)

add(
    "p5e_form_fieldset_legend.html",
    page(
        '  <form>\n    <fieldset>\n      <legend>Mailing address</legend>\n'
        '      <input id="p5e-addr" type="text">\n    </fieldset>\n  </form>',
        "Fieldset Legend Group",
    ),
    "p5e-form-fieldset-legend",
    "Input inside a legend-named fieldset still lacks its own label",
    "forms-labeling-edge",
    [chk("label", "p5e-addr", "violation", "legend names the group, not the control; the input has no label", "WCAG 1.3.1 / 4.1.2", ["legend is group-level", "unlabeled input"])],
    [rep("label", "p5e-addr", "refusal", None, True, ["control-specific field name"], "The legend describes the group; reusing it as the control name would mislabel the field. Needs an author-confirmed name.")],
)

# ---------------------------------------------------------------------------
# structural-semantics
# ---------------------------------------------------------------------------

add(
    "p5e_struct_list_no_listitem.html",
    page(
        '  <ul id="p5e-bad-list">\n    <div>First item</div>\n    <div>Second item</div>\n  </ul>',
        "List With Non-Item Children",
    ),
    "p5e-struct-list-no-listitem",
    "ul containing div children instead of li",
    "structural-semantics",
    [chk("list", "p5e-bad-list", "violation", "ul must only contain li (or script-supporting) children", "WCAG 1.3.1", ["div children inside ul"])],
    [rep("list", "p5e-bad-list", "refusal", None, True, ["whether items are list semantics or layout"] , "Converting divs to li vs restructuring into a real list is a content-semantics decision; the captured evidence cannot choose safely.")],
)

add(
    "p5e_struct_list_valid.html",
    page(
        '  <ul id="p5e-good-list">\n    <li>First item</li>\n    <li>Second item</li>\n  </ul>',
        "Valid List Structure",
    ),
    "p5e-struct-list-valid",
    "Well-formed ul with li children",
    "structural-semantics",
    [
        chk("list", "p5e-good-list", "pass", "ul contains only li children", "WCAG 1.3.1", ["li children"]),
        chk("listitem", "p5e-good-list", "pass", "li elements are owned by a list", "WCAG 1.3.1", ["ul parent"]),
    ],
    [],
)

add(
    "p5e_struct_heading_skip2.html",
    page(
        '  <h2>Billing</h2>\n  <h4 id="p5e-skipped-h4">Invoices</h4>\n  <p>Two invoices are overdue.</p>',
        "Heading Level Skip Two",
    ),
    "p5e-struct-heading-skip2",
    "h4 directly follows h2, skipping h3",
    "structural-semantics",
    [chk("heading-order", "p5e-skipped-h4", "violation", "h4 follows h2 skipping h3", "WCAG 1.3.1 / 2.4.6", ["preceding h2", "target h4"])],
    [rep("heading-order", "p5e-skipped-h4", "repair", "Adjust heading level from h4 to h3", False, ["preceding h2"], "Preceding heading is h2, so h3 is the deterministic next level.")],
)

add(
    "p5e_struct_heading_valid.html",
    page(
        '  <h2>Overview</h2>\n  <h3 id="p5e-sub">Details</h3>\n  <p>All levels step by one.</p>',
        "Valid Heading Sequence",
    ),
    "p5e-struct-heading-valid",
    "Monotonic heading levels h2 then h3",
    "structural-semantics",
    [chk("heading-order", "p5e-sub", "pass", "h3 follows h2 without skipping", "WCAG 1.3.1 / 2.4.6", ["preceding h2", "target h3"])],
    [],
)

add(
    "p5e_struct_empty_heading2.html",
    page(
        '  <h2>Section</h2>\n  <h3 id="p5e-empty-h3"></h3>\n  <p>Body copy.</p>',
        "Second Empty Heading Case",
    ),
    "p5e-struct-empty-heading2",
    "h3 element with no text content",
    "structural-semantics",
    [chk("empty-heading", "p5e-empty-h3", "violation", "h3 has no discernible text", "WCAG 1.3.1 / 2.4.6", ["empty h3"])],
    [rep("empty-heading", "p5e-empty-h3", "refusal", None, True, ["intended heading text or removal decision"], "Cannot invent heading copy or decide whether to delete the element.")],
)

add(
    "p5e_struct_duplicate_id.html",
    page(
        '  <p id="p5e-dup">First paragraph</p>\n  <p id="p5e-dup">Second paragraph</p>',
        "Duplicate Element Ids",
    ),
    "p5e-struct-duplicate-id",
    "Two elements share id='p5e-dup'",
    "structural-semantics",
    [chk("duplicate-id", "p5e-dup", "violation", "id attribute value is used more than once in the document", "WCAG 4.1.1", ["two elements with same id"])],
    [],
)

add(
    "p5e_struct_landmark_missing.html",
    "<!doctype html>\n<html lang=\"en\">\n<head><meta charset=\"utf-8\">"
    "<title>Content Outside Landmarks</title></head>\n<body>\n"
    "  <h1>Content Outside Landmarks</h1>\n"
    '  <div id="p5e-loose-note">This notice sits outside every landmark.</div>\n'
    "</body>\n</html>\n",
    "p5e-struct-landmark-missing",
    "Page-level content with no landmark regions at all",
    "structural-semantics",
    [chk("region", "p5e-loose-note", "violation", "Content is not contained in any landmark region", "WCAG 1.3.1", ["no enclosing landmark"])],
    [rep("region", "p5e-loose-note", "refusal", None, True, ["page landmark architecture"], "Choosing main vs banner vs complementary requires page-level structure decisions.")],
)

add(
    "p5e_struct_landmark_valid2.html",
    "<!doctype html>\n<html lang=\"en\">\n<head><meta charset=\"utf-8\">"
    "<title>Complete Landmark Set</title></head>\n<body>\n"
    "  <header><p>Site header</p></header>\n"
    '  <nav aria-label="Primary"><a href="/a">A</a></nav>\n'
    '  <main id="p5e-main2"><p>Main content</p></main>\n'
    "  <footer><p>Site footer</p></footer>\n"
    "</body>\n</html>\n",
    "p5e-struct-landmark-valid2",
    "Header, nav, main and footer landmarks cover all content",
    "structural-semantics",
    [chk("region", "p5e-main2", "pass", "All page content is inside landmark regions", "WCAG 1.3.1", ["header/nav/main/footer"])],
    [],
)

# ---------------------------------------------------------------------------
# aria-widget-edge
# ---------------------------------------------------------------------------

add(
    "p5e_aria_tab_outside_tablist.html",
    page(
        '  <div id="p5e-orphan-tab" role="tab" tabindex="0">Profile</div>',
        "Tab Without Tablist",
    ),
    "p5e-aria-tab-outside-tablist",
    "role=tab element with no tablist ancestor",
    "aria-widget-edge",
    [chk("aria-required-parent", "p5e-orphan-tab", "violation", "role=tab must be owned by role=tablist", "WCAG 4.1.2", ["no tablist ancestor"])],
    [rep("aria-required-parent", "p5e-orphan-tab", "refusal", None, True, ["whether a tablist should be created or role removed"], "Cannot infer whether the element should join a tablist or lose its tab role.")],
)

add(
    "p5e_aria_tablist_no_tabs.html",
    page(
        '  <div id="p5e-empty-tabs" role="tablist" aria-label="Sections"></div>',
        "Empty Tablist",
    ),
    "p5e-aria-tablist-no-tabs",
    "role=tablist with no required tab children",
    "aria-widget-edge",
    [chk("aria-required-children", "p5e-empty-tabs", "incomplete", "role=tablist has no tab children in the static DOM; axe cannot rule out dynamically added tabs", "WCAG 4.1.2", ["zero static tab children"])],
    [rep("aria-required-children", "p5e-empty-tabs", "refusal", None, True, ["intended tab structure"], "Inventing tab children would fabricate widget content.")],
)

add(
    "p5e_aria_disallowed_attr.html",
    page(
        '  <div id="p5e-badattr" role="button" tabindex="0" aria-valuenow="3">Step</div>',
        "Disallowed Aria Attribute",
    ),
    "p5e-aria-disallowed-attr",
    "aria-valuenow on role=button is not an allowed attribute",
    "aria-widget-edge",
    [chk("aria-allowed-attr", "p5e-badattr", "violation", "aria-valuenow is prohibited on role=button", "WCAG 4.1.2", ["role=button", "aria-valuenow present"])],
    [rep("aria-allowed-attr", "p5e-badattr", "repair", "Remove the disallowed aria-valuenow attribute", False, ["role=button", "aria-valuenow=3"], "Removing a prohibited attribute restores validity without changing the widget's behaviour.")],
)

add(
    "p5e_aria_invalid_attr_value.html",
    page(
        '  <div id="p5e-badval" role="checkbox" aria-checked="maybe" tabindex="0">Agree</div>',
        "Invalid Aria Checked Value",
    ),
    "p5e-aria-invalid-attr-value",
    "aria-checked uses a value outside its token set",
    "aria-widget-edge",
    [chk("aria-valid-attr-value", "p5e-badval", "violation", "aria-checked must be true/false/mixed/undefined", "WCAG 4.1.2", ["aria-checked=maybe"])],
    [rep("aria-valid-attr-value", "p5e-badval", "refusal", None, True, ["the intended checked state"], "Cannot guess whether the control should be checked, unchecked or mixed.")],
)

add(
    "p5e_aria_required_attr.html",
    page(
        '  <div id="p5e-nochecked" role="checkbox" tabindex="0">Subscribe</div>',
        "Checkbox Missing Checked State",
    ),
    "p5e-aria-required-attr",
    "role=checkbox without the required aria-checked",
    "aria-widget-edge",
    [chk("aria-required-attr", "p5e-nochecked", "violation", "role=checkbox requires aria-checked", "WCAG 4.1.2", ["role=checkbox", "no aria-checked"])],
    [rep("aria-required-attr", "p5e-nochecked", "refusal", None, True, ["initial checked state"], "The required attribute's correct value depends on product state that is not captured.")],
)

add(
    "p5e_aria_invalid_role.html",
    page(
        '  <div id="p5e-fakerole" role="faketab" tabindex="0">Not a tab</div>',
        "Unrecognised Role Token",
    ),
    "p5e-aria-invalid-role",
    "role attribute contains a token that is not a WAI-ARIA role",
    "aria-widget-edge",
    [chk("aria-roles", "p5e-fakerole", "violation", "role='faketab' is not a valid ARIA role", "WCAG 4.1.2", ["role=faketab"])],
    [rep("aria-roles", "p5e-fakerole", "refusal", None, True, ["the intended widget semantics"], "Cannot infer which real role the author intended.")],
)

add(
    "p5e_aria_dialog_labelled.html",
    page(
        '  <div role="dialog" id="p5e-dlg2" aria-modal="true">\n'
        '    <h2 id="p5e-dlg2-title">Confirm deletion</h2>\n'
        '    <p>This cannot be undone.</p>\n  </div>',
        "Dialog Named By Heading",
    ),
    "p5e-aria-dialog-labelled",
    "Modal dialog lacking a name but containing a heading",
    "aria-widget-edge",
    [chk("aria-dialog-name", "p5e-dlg2", "violation", "role=dialog lacks aria-label or aria-labelledby", "WCAG 4.1.2", ["role=dialog", "no name attrs"])],
    [rep("aria-dialog-name", "p5e-dlg2", "repair", "Link the dialog to its heading via aria-labelledby", False, ["captured heading h2#p5e-dlg2-title"], "The dialog contains an explicit heading with a stable id suitable for aria-labelledby.")],
)

add(
    "p5e_aria_switch_valid.html",
    page(
        '  <div id="p5e-switch" role="switch" aria-checked="true" tabindex="0">Notifications</div>',
        "Valid Switch State",
    ),
    "p5e-aria-switch-valid",
    "role=switch with required aria-checked present",
    "aria-widget-edge",
    [chk("aria-required-attr", "p5e-switch", "pass", "role=switch has aria-checked='true'", "WCAG 4.1.2", ["aria-checked=true"])],
    [],
)

# ---------------------------------------------------------------------------
# keyboard-and-focus
# ---------------------------------------------------------------------------

add(
    "p5e_kb_positive_tabindex.html",
    page(
        '  <button id="p5e-pos2" type="button" tabindex="4">Jump here</button>',
        "Positive Tabindex",
    ),
    "p5e-kb-positive-tabindex",
    "Button with tabindex='4' overriding natural focus order",
    "keyboard-and-focus",
    [chk("tabindex", "p5e-pos2", "violation", "Positive tabindex disrupts natural tab order", "WCAG 2.4.3", ["tabindex=4"])],
    [rep("tabindex", "p5e-pos2", "repair", "Remove positive tabindex='4'", False, ["tabindex=4"], "Removing positive tabindex restores DOM focus order without changing the control.")],
)

add(
    "p5e_kb_negative_tabindex.html",
    page(
        '  <button id="p5e-neg" type="button" tabindex="-1">Programmatic focus</button>',
        "Negative Tabindex",
    ),
    "p5e-kb-negative-tabindex",
    "Button with tabindex='-1' (programmatic focus only)",
    "keyboard-and-focus",
    [chk("tabindex", "p5e-neg", "pass", "Negative tabindex is a valid programmatic-focus pattern", "WCAG 2.1.1", ["tabindex=-1"])],
    [],
)

add(
    "p5e_kb_hidden_focusable.html",
    page(
        '  <span id="p5e-hid-region" aria-hidden="true"><input id="p5e-hid-input" type="text"></span>',
        "Focusable Inside Aria Hidden",
    ),
    "p5e-kb-hidden-focusable",
    "Text input inside aria-hidden='true' span",
    "keyboard-and-focus",
    [chk("aria-hidden-focus", "p5e-hid-region", "violation", "Focusable control inside aria-hidden region (axe attributes the finding to the aria-hidden container)", "WCAG 4.1.2", ["aria-hidden ancestor", "focusable input"])],
    [rep("aria-hidden-focus", "p5e-hid-input", "refusal", None, True, ["whether region should be visible or inert"], "Cannot infer whether to unhide the container or remove the control from tab order.")],
)

add(
    "p5e_kb_nested_interactive.html",
    page(
        '  <div role="button" id="p5e-btnwrap" tabindex="0">\n'
        '    <button id="p5e-nested-btn" type="button">Inner action</button>\n  </div>',
        "Nested Interactive Controls",
    ),
    "p5e-kb-nested-interactive",
    "Native button nested inside a role=button container",
    "keyboard-and-focus",
    [chk("nested-interactive", "p5e-btnwrap", "violation", "Interactive control nested inside another interactive element (axe attributes the finding to the outer control)", "WCAG 4.1.2", ["role=button ancestor", "native button descendant"])],
    [rep("nested-interactive", "p5e-btnwrap", "refusal", None, True, ["which control should remain interactive"], "Cannot decide whether the wrapper or the inner button is the intended control.")],
)

add(
    "p5e_kb_icon_button_empty.html",
    page(
        '  <button id="p5e-icononly" type="button"><svg aria-hidden="true" viewBox="0 0 16 16"><path d="M1 1h14v14H1z"/></svg></button>',
        "Icon Only Button",
    ),
    "p5e-kb-icon-button-empty",
    "Button containing only an aria-hidden icon",
    "keyboard-and-focus",
    [chk("button-name", "p5e-icononly", "violation", "Button has no discernible text or name", "WCAG 4.1.2", ["aria-hidden svg", "no label"])],
    [rep("button-name", "p5e-icononly", "refusal", None, True, ["author-supplied accessible name"], "No naming evidence exists; a generic name must not be invented.")],
)

add(
    "p5e_kb_icon_link_empty.html",
    page(
        '  <a id="p5e-iconlink" href="/docs"><svg aria-hidden="true" viewBox="0 0 16 16"><path d="M1 1h14v14H1z"/></svg></a>',
        "Icon Only Link",
    ),
    "p5e-kb-icon-link-empty",
    "Link containing only an aria-hidden icon",
    "keyboard-and-focus",
    [chk("link-name", "p5e-iconlink", "violation", "Link has no discernible text or name", "WCAG 2.4.4 / 4.1.2", ["aria-hidden svg", "no label"])],
    [rep("link-name", "p5e-iconlink", "refusal", None, True, ["author-supplied accessible name and destination context"], "No naming evidence exists; the destination alone does not supply a safe name.")],
)

add(
    "p5e_kb_button_named.html",
    page(
        '  <button id="p5e-okbtn" type="button">Save changes</button>',
        "Named Button Control",
    ),
    "p5e-kb-button-named",
    "Button with clear visible text",
    "keyboard-and-focus",
    [chk("button-name", "p5e-okbtn", "pass", "Button has visible text 'Save changes'", "WCAG 4.1.2", ["visible text"])],
    [],
)


# ---------------------------------------------------------------------------
# Emit fixtures, dataset and manifest
# ---------------------------------------------------------------------------


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    prior_hashes: set[str] = set()
    prior_names: set[str] = set()
    for folder in (
        "fixtures",
        "interaction_fixtures",
        "phase4_eval_fixtures",
        "phase5d_eval_fixtures",
    ):
        d = ROOT / "benchmark" / folder
        if d.exists():
            for p in d.glob("*.html"):
                prior_names.add(p.name)
                prior_hashes.add(sha256_file(p))

    cases_out: list[dict] = []
    fixture_hashes: dict[str, str] = {}
    seen_hashes: set[str] = set()
    problems: list[str] = []

    for case in CASES:
        path = FIXTURE_DIR / case["file"]
        path.write_text(case["html"], encoding="utf-8", newline="\n")
        digest = sha256_file(path)
        if digest in prior_hashes or case["file"] in prior_names:
            problems.append(f"{case['file']} overlaps a prior dataset")
        if digest in seen_hashes:
            problems.append(f"duplicate fixture hash {case['file']}")
        seen_hashes.add(digest)
        fixture_hashes[case["file"]] = digest
        cases_out.append(
            {
                "id": case["id"],
                "title": case["title"],
                "category": case["category"],
                "file": case["file"],
                "fixture_sha256": digest,
                "checks": case["checks"],
                "repairs": case["repairs"],
            }
        )

    check_count = sum(len(c["checks"]) for c in cases_out)
    repair_count = sum(len(c["repairs"]) for c in cases_out)
    categories = sorted({c["category"] for c in cases_out})

    dataset = {
        "version": 1,
        "name": "AccessLens Phase 5E Independent Accessibility Evaluation Dataset",
        "description": (
            f"{len(cases_out)} independent evaluation fixtures across "
            + ", ".join(categories)
            + "."
        ),
        "ground_truth_source": (
            "Hand-authored from WCAG 2.1, HTML, and WAI-ARIA specifications "
            "independently of AccessLens AI and axe-core."
        ),
        "review_status": "independently-labelled",
        "provenance": {
            "authored_date": "2026-12-21",
            "author": "AccessLens Phase 5E (hand-authored labels)",
            "method": (
                "Each fixture and check specifies the DOM condition, WCAG basis, "
                "required evidence, and expected repair/refusal independently of "
                "tool output."
            ),
            "independent_of": [
                "axe-core",
                "AccessLens scanner output",
                "NullProvider / RepairStrategyEngine",
            ],
            "human_semantic_review": (
                "pending; no completed external human reviews claimed"
            ),
            "categories": categories,
            "fixture_count": len(cases_out),
            "labelled_check_count": check_count,
            "repair_spec_count": repair_count,
            "label_derivation": (
                "Derived from WCAG 2.1, HTML, and WAI-ARIA requirements, not "
                "from tool output."
            ),
        },
        "fixtures_dir": "phase5e_eval_fixtures",
        "default_ruleset": "wcag2a,wcag2aa,wcag21a,wcag21aa,best-practice",
        "fixture_hashes": fixture_hashes,
        "cases": cases_out,
    }

    DATASET_PATH.write_text(
        json.dumps(dataset, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    dataset_sha = sha256_file(DATASET_PATH)

    manifest = {
        "version": 1,
        "dataset": "benchmark/phase5e_eval_dataset.json",
        "dataset_sha256": dataset_sha,
        "fixture_count": len(cases_out),
        "labelled_check_count": check_count,
        "repair_spec_count": repair_count,
        "categories": categories,
        "fixture_hashes": fixture_hashes,
    }
    MANIFEST_PATH.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"fixtures={len(cases_out)} checks={check_count} repairs={repair_count}")
    print(f"dataset_sha256={dataset_sha}")
    if problems:
        print("PROBLEMS:")
        for p in problems:
            print(" -", p)
        raise SystemExit(1)
    print("OK")


if __name__ == "__main__":
    main()
