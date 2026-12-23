"""Deterministic complementary checks and unified finding model tests."""

from __future__ import annotations

import re
import pytest

from app.scanner.deterministic import (
    ARIAAttrAttrPattern,
    ARIAAttrPattern,
    Finding,
    FindingCluster,
    _aria_hidden_value,
    _collect_aria_references,
    _collect_ids,
    _computed_style,
    _contenteditable_focusable,
    _hidden_attribute,
    _hiding_mechanism,
    _hiding_note,
    _is_focusable_node,
    _is_hidden_display,
    _is_hidden_visibility,
    _is_node_rendered,
    _iter_nodes,
    _node_id,
    _role_focusable,
    _tabindex_focusable,
    _target_selector,
    build_aria_reference_missing_document,
    build_focusable_inside_hidden_document,
    find_aria_reference_target_missing,
    find_focusable_inside_hidden,
    focusable_inside_hidden_to_findings,
    parse_dom_tree,
    triage_findings,
)


# ---------------------------------------------------------------------------
# Regex helpers
# ---------------------------------------------------------------------------


def test_aria_attr_pattern_matches_common_relationships() -> None:
    text = ' aria-labelledby="x" aria-describedby="y" aria-controls="z" '
    matches = ARIAAttrPattern.findall(text)
    assert len(matches) == 3
    assert matches[0][0].lower() == "aria-labelledby"


def test_aria_attr_pattern_ignores_non_aria_attributes() -> None:
    text = ' data-label="x" aria-labelledby="y" role="button" '
    matches = ARIAAttrPattern.findall(text)
    assert len(matches) == 1
    assert matches[0][0].lower() == "aria-labelledby"


def test_aria_attr_attr_pattern_matches_id_refs_without_quotes() -> None:
    text = ' aria-labelledby=missing-id aria-describedby= foo '
    matches = ARIAAttrAttrPattern.findall(text)
    assert len(matches) == 2
    assert matches[0][0].lower() == "aria-labelledby"
    assert matches[0][1] == "missing-id"
    assert matches[1][0].lower() == "aria-describedby"
    assert matches[1][1] == "foo"


# ---------------------------------------------------------------------------
# DOM helper unit tests
# ---------------------------------------------------------------------------


def test_hidden_display_detection() -> None:
    assert _is_hidden_display({"style": "display:none"})
    assert _is_hidden_display({"style": "display: none"})
    assert not _is_hidden_display({"style": "display:block"})


def test_hidden_visibility_detection() -> None:
    assert _is_hidden_visibility({"style": "visibility:hidden"})
    assert _is_hidden_visibility({"style": "visibility: hidden"})
    assert not _is_hidden_visibility({"style": "visibility:visible"})


def test_hidden_attribute_detection() -> None:
    assert _hidden_attribute({"attr": {"hidden": ""}})
    assert _hidden_attribute({"attr": {"hidden": "hidden"}})
    assert not _hidden_attribute({"attr": {"aria-hidden": "true"}})


def test_aria_hidden_value_normalization() -> None:
    assert _aria_hidden_value({"attr": {"aria-hidden": "true"}}) == "true"
    assert _aria_hidden_value({"attr": {"aria-hidden": "TRUE"}}) == "true"
    assert _aria_hidden_value({"attr": {"aria-hidden": "false"}}) == "false"
    assert _aria_hidden_value({"attr": {"aria-hidden": ""}}) is None
    assert _aria_hidden_value({"attr": {}}) is None


def test_tabindex_focusable() -> None:
    assert _tabindex_focusable({"attr": {"tabindex": "0"}})
    assert _tabindex_focusable({"attr": {"tabindex": 1}})
    assert _tabindex_focusable({"attr": {"tabindex": "1"}})
    assert _tabindex_focusable({"attr": {"tabindex": -1}}) is False
    assert _tabindex_focusable({"attr": {"tabindex": "-2"}}) is False
    assert _tabindex_focusable({"attr": {}}) is False


def test_role_focusable() -> None:
    assert _role_focusable({"attr": {"role": "button"}})
    assert _role_focusable({"attr": {"role": "link"}})
    assert _role_focusable({"attr": {"role": "textbox"}})
    assert not _role_focusable({"attr": {"role": "banner"}})
    assert not _role_focusable({"attr": {"role": "region"}})


def test_contenteditable_focusable() -> None:
    assert _contenteditable_focusable({"attr": {"contenteditable": ""}}, "")
    assert _contenteditable_focusable({"attr": {"contenteditable": "true"}}, "")
    assert _contenteditable_focusable({"attr": {"contenteditable": "plaintext-only"}}, "") is True
    assert _contenteditable_focusable({"attr": {"contenteditable": "false"}}, "") is False
    assert _contenteditable_focusable({"attr": {}}, "") is False
    assert _contenteditable_focusable(
        {"attr": {"contenteditable": "true", "role": "textbox"}},
        "",
    )


def test_is_focusable_node_combines_signals() -> None:
    node = {"tag": "a", "attr": {"href": "#"}}
    assert _is_focusable_node(node, "")
    node = {"tag": "div", "attr": {"tabindex": "0"}}
    assert _is_focusable_node(node, "")
    node = {"tag": "div", "attr": {"role": "button"}}
    assert _is_focusable_node(node, "")
    node = {"tag": "div", "attr": {"contenteditable": "true"}}
    assert _is_focusable_node(node, "")


# ---------------------------------------------------------------------------
# ID and ARIA reference collection
# ---------------------------------------------------------------------------


def test_collect_ids() -> None:
    tree = {
        "tag": "html",
        "nodes": [
            {"tag": "body", "attr": {}, "nodes": [{"tag": "div", "attr": {"id": "a"}, "nodes": []}]},
            {"tag": "div", "attr": {"id": "b"}, "nodes": []},
        ],
    }
    ids = _collect_ids(tree)
    assert ids["a"]["tag"] == "div"
    assert ids["b"]["tag"] == "div"


def test_collect_aria_references() -> None:
    tree = {
        "tag": "html",
        "nodes": [
            {
                "tag": "div",
                "attr": {"aria-labelledby": "x y", "aria-describedby": "z"},
                "nodes": [],
            }
        ],
    }
    refs = _collect_aria_references(tree)
    assert len(refs) == 3
    attributes = {r["attribute"] for r in refs}
    assert attributes == {"aria-labelledby", "aria-describedby"}
    targets = {r["target_id"] for r in refs}
    assert targets == {"x", "y", "z"}


# ---------------------------------------------------------------------------
# Synthetic fixture builders
# ---------------------------------------------------------------------------


def test_build_focusable_inside_hidden_document_aria_hidden() -> None:
    html = build_focusable_inside_hidden_document(
        hidden_mechanism="aria-hidden",
        focusable_tag="a",
        focusable_attrs={"href": "#inside"},
    )
    assert "aria-hidden=" in html
    assert '<a href="#inside">link</a>' in html


def test_build_aria_reference_missing_document() -> None:
    html = build_aria_reference_missing_document(
        referencing_tag="div",
        missing_id="missing-labelledby",
        present_orphan_id=None,
    )
    assert "aria-labelledby=" in html
    assert "missing-labelledby" in html
    assert "ref-host" in html


# ---------------------------------------------------------------------------
# Deterministic check integration tests
# ---------------------------------------------------------------------------


def test_find_focusable_inside_hidden_reports_evidence_for_aria_hidden() -> None:
    html = build_focusable_inside_hidden_document(
        hidden_mechanism="aria-hidden",
        focusable_tag="a",
        focusable_attrs={"href": "#inside"},
    )
    findings = find_focusable_inside_hidden(html, _parse_tree(html))
    assert len(findings) == 1
    assert findings[0]["rule"] == "focusable-inside-hidden"
    assert findings[0]["hiding_mechanism"] == "aria-hidden-true"
    assert findings[0]["node_inside_hidden"] is True


def test_find_focusable_inside_hidden_reports_display_none() -> None:
    html = build_focusable_inside_hidden_document(
        hidden_mechanism="display-none",
        focusable_tag="input",
        focusable_attrs={"type": "text"},
    )
    findings = find_focusable_inside_hidden(html, _parse_tree(html))
    assert len(findings) == 1
    assert findings[0]["hiding_mechanism"] == "display-none"


def test_find_focusable_inside_hidden_reports_visibility_hidden() -> None:
    html = build_focusable_inside_hidden_document(
        hidden_mechanism="visibility-hidden",
        focusable_tag="button",
        focusable_attrs={"type": "button"},
    )
    findings = find_focusable_inside_hidden(html, _parse_tree(html))
    assert len(findings) == 1
    assert findings[0]["hiding_mechanism"] == "visibility-hidden"


def test_find_focusable_inside_hidden_reports_hidden_attribute() -> None:
    html = build_focusable_inside_hidden_document(
        hidden_mechanism="hidden-attribute",
        focusable_tag="textarea",
        focusable_attrs={"id": "ta"},
    )
    findings = find_focusable_inside_hidden(html, _parse_tree(html))
    assert len(findings) == 1
    assert findings[0]["hiding_mechanism"] == "hidden-attribute"


def test_find_focusable_inside_hidden_negative_visible() -> None:
    html = build_focusable_inside_hidden_document(
        hidden_mechanism="aria-hidden",
        focusable_tag="a",
        focusable_attrs={"href": "#visible"},
    )
    html = html.replace('aria-hidden="true"', 'aria-hidden="false"')
    findings = find_focusable_inside_hidden(html, _parse_tree(html))
    assert len(findings) == 0


def test_find_focusable_inside_hidden_negative_empty_aria_hidden() -> None:
    html = build_focusable_inside_hidden_document(
        hidden_mechanism="aria-hidden",
        focusable_tag="a",
        focusable_attrs={"href": "#empty"},
    )
    html = html.replace('aria-hidden="true"', 'aria-hidden=""')
    findings = find_focusable_inside_hidden(html, _parse_tree(html))
    assert len(findings) == 0


def test_find_aria_reference_target_missing_reports_missing_id() -> None:
    html = build_aria_reference_missing_document(
        missing_id="missing-labelledby",
        present_orphan_id=None,
    )
    findings = find_aria_reference_target_missing(html, _parse_tree(html))
    assert len(findings) == 1
    assert findings[0]["rule"] == "aria-reference-target-exists"
    assert findings[0]["missing_target_id"] == "missing-labelledby"
    assert findings[0]["element_present_but_not_rendered"] is False
    assert findings[0]["confidence"] == "high"


def test_find_aria_reference_target_missing_reports_present_but_hidden() -> None:
    html = build_aria_reference_missing_document(
        missing_id="present-but-hidden",
        present_orphan_id="present-but-hidden",
    )
    findings = find_aria_reference_target_missing(html, _parse_tree(html))
    assert len(findings) == 1
    assert findings[0]["missing_target_id"] == "present-but-hidden"
    assert findings[0]["element_present_but_not_rendered"] is True
    assert findings[0]["confidence"] == "medium"


def test_find_aria_reference_target_missing_reports_empty_id() -> None:
    html = build_aria_reference_missing_document(
        referencing_attrs={"aria-labelledby": ""},
        missing_id="ignored",
        present_orphan_id=None,
    )
    findings = find_aria_reference_target_missing(html, _parse_tree(html))
    assert len(findings) == 1
    assert findings[0]["missing_target_id"] == ""
    assert findings[0]["target_id_is_empty"] is True
    assert findings[0]["confidence"] == "low"


def test_find_aria_reference_target_missing_negative_valid_target() -> None:
    html = build_aria_reference_missing_document(
        missing_id="label-text",
        present_orphan_id="label-text",
    )
    html = html.replace('style="display:none"', 'style="display:block"')
    findings = find_aria_reference_target_missing(html, _parse_tree(html))
    assert len(findings) == 0


# ---------------------------------------------------------------------------
# Unified finding model tests
# ---------------------------------------------------------------------------


def test_finding_evidence_key_is_stable() -> None:
    f = Finding(
        source="focusable-inside-hidden",
        rule_id="focusable-inside-hidden",
        node_key="a#x::#x",
        dom_evidence={
            "target": "a#x",
            "selector": "#x",
            "hiding_ancestor": "div[aria-hidden=true]",
            "hiding_mechanism": "aria-hidden-true",
            "hiding_ancestor_tag": "div",
            "hiding_ancestor_attrs": {"aria-hidden": "true"},
            "computed_style": {},
            "node_inside_hidden": True,
            "note": "",
        },
        wcag_criterion="4.1.2 Name, Role, Value",
        confidence="high",
    )
    assert f.evidence_key == "focusable-inside-hidden::#x"
    assert f.dom_evidence["hiding_mechanism"] == "aria-hidden-true"


def test_finding_cluster_keeps_sources_and_review_flag() -> None:
    f1 = Finding(
        source="focusable-inside-hidden",
        rule_id="focusable-inside-hidden",
        node_key="a#x::#x",
        dom_evidence={
            "target": "a#x",
            "selector": "#x",
            "hiding_ancestor": "div[aria-hidden=true]",
            "hiding_mechanism": "aria-hidden-true",
            "hiding_ancestor_tag": "div",
            "hiding_ancestor_attrs": {"aria-hidden": "true"},
            "computed_style": {},
            "node_inside_hidden": True,
            "note": "",
        },
        wcag_criterion="4.1.2 Name, Role, Value",
        confidence="high",
        manual_review_required=True,
    )
    f2 = Finding(
        source="axe",
        rule_id="focusable-inside-hidden",
        node_key="a#x::#x",
        dom_evidence={
            "target": "a#x",
            "selector": "#x",
        },
        wcag_criterion="4.1.2 Name, Role, Value",
        confidence="medium",
        manual_review_required=False,
    )
    clusters = triage_findings([f1, f2])
    assert len(clusters) == 1
    cluster = clusters[0]
    assert "focusable-inside-hidden" in cluster.sources
    assert "axe" in cluster.sources
    assert cluster.manual_review_required is True


def test_triage_does_not_auto_pick_more_severe_on_disagreement() -> None:
    f1 = Finding(
        source="focusable-inside-hidden",
        rule_id="focusable-inside-hidden",
        node_key="a#x::#x",
        dom_evidence={
            "target": "a#x",
            "selector": "#x",
            "hiding_ancestor": "div[aria-hidden=true]",
            "hiding_mechanism": "aria-hidden-true",
            "hiding_ancestor_tag": "div",
            "hiding_ancestor_attrs": {"aria-hidden": "true"},
            "computed_style": {},
            "node_inside_hidden": True,
            "note": "",
        },
        wcag_criterion="4.1.2 Name, Role, Value",
        confidence="high",
        manual_review_required=False,
    )
    f2 = Finding(
        source="axe",
        rule_id="focusable-inside-hidden",
        node_key="a#x::#x",
        dom_evidence={
            "target": "a#x",
            "selector": "#x",
        },
        wcag_criterion="4.1.2 Name, Role, Value",
        confidence="medium",
        manual_review_required=True,
    )
    clusters = triage_findings([f1, f2])
    assert len(clusters) == 1
    cluster = clusters[0]
    assert cluster.manual_review_required is True
    assert "focusable-inside-hidden" in cluster.sources
    assert "axe" in cluster.sources


def test_triage_keeps_distinct_issues_separate() -> None:
    f1 = Finding(
        source="focusable-inside-hidden",
        rule_id="focusable-inside-hidden",
        node_key="a#x::#x",
        dom_evidence={
            "target": "a#x",
            "selector": "#x",
            "hiding_ancestor": "div[aria-hidden=true]",
            "hiding_mechanism": "aria-hidden-true",
            "hiding_ancestor_tag": "div",
            "hiding_ancestor_attrs": {"aria-hidden": "true"},
            "computed_style": {},
            "node_inside_hidden": True,
            "note": "",
        },
        wcag_criterion="4.1.2 Name, Role, Value",
        confidence="high",
    )
    f2 = Finding(
        source="aria-reference-target-exists",
        rule_id="aria-reference-target-exists",
        node_key="div#ref::aria-labelledby::missing",
        dom_evidence={
            "referencing_element": "div#ref",
            "selector": "#ref",
            "attribute": "aria-labelledby",
            "missing_target_id": "missing",
            "target_id_is_empty": False,
            "element_present_but_not_rendered": False,
            "confidence": "high",
            "note": "",
        },
        wcag_criterion="4.1.2 Name, Role, Value",
        confidence="high",
    )
    clusters = triage_findings([f1, f2])
    assert len(clusters) == 2


def test_focusable_inside_hidden_to_findings_produces_evidence() -> None:
    evidence = [
        {
            "rule": "focusable-inside-hidden",
            "target": "a#x",
            "selector": "#x",
            "hiding_ancestor": "div[aria-hidden=true]",
            "hiding_mechanism": "aria-hidden-true",
            "hiding_ancestor_tag": "div",
            "hiding_ancestor_attrs": {"aria-hidden": "true"},
            "computed_style": {},
            "node_inside_hidden": True,
            "note": "The ancestor has aria-hidden=true.",
        }
    ]
    findings = focusable_inside_hidden_to_findings(evidence)
    assert len(findings) == 1
    f = findings[0]
    assert f.source == "deterministic-dom"
    assert f.rule_id == "focusable-inside-hidden"
    assert f.wcag_criterion == "4.1.2 Name, Role, Value"
    assert f.confidence == "high"
    assert f.confirmed_failure is True
    assert f.dom_evidence["hiding_mechanism"] == "aria-hidden-true"
    assert f.supporting_observations


def test_aria_reference_target_missing_to_findings_produces_evidence() -> None:
    evidence = [
        {
            "rule": "aria-reference-target-exists",
            "referencing_element": "div#ref",
            "selector": "#ref",
            "attribute": "aria-labelledby",
            "missing_target_id": "missing-labelledby",
            "target_id_is_empty": False,
            "element_present_but_not_rendered": False,
            "confidence": "high",
            "note": "No element with id=missing-labelledby exists in the document.",
        }
    ]
    from app.scanner.deterministic import aria_reference_target_missing_to_findings
    findings = aria_reference_target_missing_to_findings(evidence)
    assert len(findings) == 1
    f = findings[0]
    assert f.source == "deterministic-dom"
    assert f.rule_id == "aria-reference-target-exists"
    assert f.wcag_criterion == "4.1.2 Name, Role, Value"
    assert f.confidence == "high"
    assert f.confirmed_failure is True
    assert f.dom_evidence["missing_target_id"] == "missing-labelledby"
    assert f.supporting_observations


# ---------------------------------------------------------------------------
# Confidence and uncertainty tiers
# ---------------------------------------------------------------------------


def test_missing_id_is_high_confidence() -> None:
    from app.scanner.deterministic import _confidence_for
    dom_evidence = {
        "missing_target_id": "missing",
        "element_present_but_not_rendered": False,
    }
    assert _confidence_for("aria-reference-target-exists", "aria-reference-target-exists", dom_evidence) == "high"


def test_present_but_not_rendered_is_medium_confidence() -> None:
    from app.scanner.deterministic import _confidence_for
    dom_evidence = {
        "missing_target_id": "missing",
        "element_present_but_not_rendered": True,
    }
    assert _confidence_for("aria-reference-target-exists", "aria-reference-target-exists", dom_evidence) == "medium"


def test_empty_id_is_low_confidence() -> None:
    from app.scanner.deterministic import _confidence_for
    dom_evidence = {"missing_target_id": "", "target_id_is_empty": True, "element_present_but_not_rendered": False}
    assert _confidence_for("aria-reference-target-exists", "aria-reference-target-exists", dom_evidence) == "low"


def test_missing_id_uncertainty_note() -> None:
    from app.scanner.deterministic import _uncertainty_for
    dom_evidence = {"missing_target_id": "missing", "element_present_but_not_rendered": True}
    note = _uncertainty_for("aria-reference-target-exists", "aria-reference-target-exists", dom_evidence)
    assert note is not None
    assert "not rendered" in note.lower()


# ---------------------------------------------------------------------------
# Parsing helpers used by the tests
# ---------------------------------------------------------------------------


def _parse_tree(html: str) -> dict[str, Any]:
    """Parse HTML into the tree shape the deterministic checks use."""
    return parse_dom_tree(html)


def _apply_attrs(node: dict[str, Any], text: str) -> None:
    for match in re.finditer(r"""([A-Za-z_][\w:-]*)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s'">]+))""", text):
        name = match.group(1).lower()
        value = match.group(2) or match.group(3) or match.group(4) or ""
        node["attr"][name] = value


# ---------------------------------------------------------------------------
# Manual review flag wiring
# ---------------------------------------------------------------------------


def test_parse_dom_tree_sets_parent_and_attributes() -> None:
    tree = parse_dom_tree('<div hidden><a href="#x" id="y">link</a></div>')
    div = tree["nodes"][0]
    link = div["nodes"][0]
    assert div["tag"] == "div"
    assert link["tag"] == "a"
    assert link["parent"] is div
    assert link["attr"]["href"] == "#x"
    assert "hidden" in div["attr"]


def test_focusable_signals_are_specific() -> None:
    assert _is_focusable_node({"tag": "a", "attr": {"href": "#x"}}, "")
    assert not _is_focusable_node({"tag": "a", "attr": {}}, "")
    assert not _is_focusable_node({"tag": "input", "attr": {"type": "hidden"}}, "")
    assert not _is_focusable_node({"tag": "button", "attr": {"disabled": ""}}, "")
    assert _is_focusable_node({"tag": "div", "attr": {"contenteditable": ""}}, "")


def test_non_reference_aria_attributes_are_ignored() -> None:
    tree = parse_dom_tree(
        '<div aria-label="Name" aria-describedby="missing" aria-expanded="true"></div>'
    )
    refs = _collect_aria_references(tree)
    assert len(refs) == 1
    assert refs[0]["attribute"] == "aria-describedby"


def test_synthetic_fixtures_exercise_both_checks() -> None:
    from pathlib import Path

    fixture = Path(__file__).resolve().parents[1] / "app" / "scanner" / "deterministic_fixtures.html"
    html = fixture.read_text(encoding="utf-8")
    tree = parse_dom_tree(html)

    focusable = find_focusable_inside_hidden(html, tree)
    focusable_ids = {item["selector"] for item in focusable}
    assert focusable_ids == {
        "#focusable-inside-aria-hidden",
        "#focusable-inside-display-none",
        "#focusable-inside-visibility-hidden",
        "#focusable-inside-hidden-attr",
        "#focusable-inside-nested-hidden",
    }
    mechanisms = {item["selector"]: item["hiding_mechanism"] for item in focusable}
    assert mechanisms["#focusable-inside-aria-hidden"] == "aria-hidden-true"
    assert mechanisms["#focusable-inside-display-none"] == "display-none"
    assert mechanisms["#focusable-inside-visibility-hidden"] == "visibility-hidden"
    assert mechanisms["#focusable-inside-hidden-attr"] == "hidden-attribute"
    for negative in (
        "#focusable-visible",
        "#focusable-inside-aria-hidden-false",
        "#focusable-inside-aria-hidden-empty",
        "#focusable-outside-hidden",
    ):
        assert negative not in focusable_ids

    aria = find_aria_reference_target_missing(html, tree)
    confirmed = [
        item
        for item in aria
        if item["confidence"] in {"high", "medium"}
    ]
    assert len(confirmed) == 6
    keys = {
        (item["selector"], item["attribute"], item["missing_target_id"])
        for item in confirmed
    }
    assert keys == {
        ("#ref-host", "aria-labelledby", "missing-labelledby"),
        ("#ref-input-missing", "aria-describedby", "missing-describedby"),
        ("#ref-button-missing", "aria-controls", "missing-controls"),
        ("#ref-host-multi", "aria-labelledby", "missing-one"),
        ("#ref-host-multi", "aria-labelledby", "missing-two"),
        ("#ref-host-hidden-present", "aria-labelledby", "present-but-hidden"),
    }
    hidden_present = next(
        item for item in confirmed if item["selector"] == "#ref-host-hidden-present"
    )
    assert hidden_present["confidence"] == "medium"
    assert hidden_present["element_present_but_not_rendered"] is True
    unresolved = [item for item in aria if item["confidence"] == "low"]
    assert len(unresolved) == 1
    assert unresolved[0]["selector"] == "#ref-empty"
    assert unresolved[0]["target_id_is_empty"] is True
    assert not any(
        item["selector"] in {"#label-host", "#no-ref"} for item in aria
    )


def test_benchmark_deterministic_fixture_eval_reports_no_false_positives() -> None:
    from benchmark.deterministic_eval import evaluate_deterministic_fixtures

    result = evaluate_deterministic_fixtures()
    focusable = result["rules"]["focusable-inside-hidden"]
    aria = result["rules"]["aria-reference-target-exists"]
    assert focusable["present"] is True
    assert focusable["false_positives"] == []
    assert focusable["false_negatives"] == []
    assert focusable["detected_true_positives"] == 5
    assert aria["present"] is True
    assert aria["false_positives"] == []
    assert aria["false_negatives"] == []
    assert aria["detected_confirmed_true_positives"] == 6
    assert len(aria["low_confidence_unresolved"]) == 1
    assert result["all_evidence_bearing"] is True
    assert result["manual_review_required"] == 6
    assert focusable["metrics"]["precision"] == 1.0
    assert focusable["metrics"]["recall"] == 1.0
    assert aria["metrics"]["precision"] == 1.0
    assert aria["metrics"]["recall"] == 1.0


def test_finding_model_confirmed_and_manual_review_tiers() -> None:
    evidence = [
        {
            "rule": "focusable-inside-hidden",
            "target": "button text=Hidden",
            "selector": "#btn",
            "target_id": "btn",
            "hiding_ancestor": "div aria-hidden=true",
            "hiding_mechanism": "aria-hidden-true",
            "hiding_ancestor_tag": "div",
            "hiding_ancestor_attrs": {"aria-hidden": "true"},
            "computed_style": {},
            "node_inside_hidden": True,
            "note": "",
        },
        {
            "rule": "focusable-inside-hidden",
            "target": "button text=Hidden attr",
            "selector": "#btn2",
            "target_id": "btn2",
            "hiding_ancestor": "div hidden",
            "hiding_mechanism": "hidden-attribute",
            "hiding_ancestor_tag": "div",
            "hiding_ancestor_attrs": {"hidden": ""},
            "computed_style": {},
            "node_inside_hidden": True,
            "note": "",
        },
    ]
    findings = focusable_inside_hidden_to_findings(evidence)
    assert findings[0].confirmed_failure is True
    assert findings[0].manual_review_required is False
    assert findings[1].confirmed_failure is False
    assert findings[1].manual_review_required is True
    assert findings[1].uncertainty is not None


class _FakePage:
    def __init__(self, focus_findings=None, visibility=None, resolved=None):
        self.focus_findings = focus_findings or []
        self.visibility = visibility or {}
        self.resolved = resolved or {}

    async def evaluate(self, script, arg=None):  # type: ignore[no-untyped-def]
        if "focusableRoles" in script:
            return self.focus_findings
        if "document.getElementById" in script:
            return {
                item: self.visibility.get(
                    item, {"present": True, "rendered": True}
                )
                for item in (arg or [])
            }
        if "document.querySelector(" in script:
            return [self.resolved.get(item) for item in (arg or [])]
        return {}


@pytest.mark.asyncio
async def test_collect_deterministic_scan_suppresses_axe_duplicate_focusable() -> None:
    from app.scanner.deterministic_pipeline import collect_deterministic_scan

    html = (
        '<!DOCTYPE html><html><body>'
        '<div aria-hidden="true"><button id="btn">x</button></div>'
        "</body></html>"
    )
    fake_page = _FakePage(
        focus_findings=[
            {
                "rule": "focusable-inside-hidden",
                "target": "button text=x",
                "selector": "#btn",
                "target_id": "btn",
                "hiding_ancestor": "div aria-hidden=true",
                "hiding_mechanism": "aria-hidden-true",
                "hiding_ancestor_tag": "div",
                "hiding_ancestor_attrs": {"aria-hidden": "true"},
                "computed_style": {},
                "node_inside_hidden": True,
                "note": "",
            }
        ]
    )
    result = await collect_deterministic_scan(
        fake_page,
        html,
        axe_findings=[{"rule_id": "aria-hidden-focus", "node_id": "btn"}],
    )
    assert result.rendered_page_used is True
    assert result.findings == []
    assert len(result.suppressed_duplicates) == 1
    assert (
        result.suppressed_duplicates[0].duplicate_of
        == ["axe::aria-hidden-focus::btn"]
    )


@pytest.mark.asyncio
async def test_collect_deterministic_scan_suppresses_axe_duplicate_aria_reference() -> None:
    from app.scanner.deterministic_pipeline import collect_deterministic_scan

    html = (
        '<!DOCTYPE html><html><body>'
        '<div id="host" aria-labelledby="missing">text</div>'
        "</body></html>"
    )
    fake_page = _FakePage()
    suppressed = await collect_deterministic_scan(
        fake_page,
        html,
        axe_findings=[{"rule_id": "aria-valid-attr-value", "node_id": "host"}],
    )
    assert suppressed.findings == []
    assert len(suppressed.suppressed_duplicates) == 1
    assert (
        suppressed.suppressed_duplicates[0].duplicate_of
        == ["axe::aria-valid-attr-value::host"]
    )

    emitted = await collect_deterministic_scan(fake_page, html, axe_findings=[])
    assert len(emitted.findings) == 1
    finding = emitted.findings[0]
    assert finding.rule_id == "aria-reference-target-exists"
    assert finding.scored_rule_id == "aria-valid-attr-value"
    assert finding.source == "deterministic-dom"
    assert finding.confirmed_failure is True
    assert finding.manual_review_required is False
    assert finding.dom_evidence["missing_target_id"] == "missing"


@pytest.mark.asyncio
async def test_collect_deterministic_scan_marks_static_fallback_as_uncertain() -> None:
    from app.scanner.deterministic_pipeline import collect_deterministic_scan

    html = (
        '<!DOCTYPE html><html><body>'
        '<div aria-hidden="true"><button id="btn">x</button></div>'
        "</body></html>"
    )
    result = await collect_deterministic_scan(None, html, axe_findings=[])
    assert result.rendered_page_used is False
    assert result.uncertainties
    assert "stylesheet classes" in result.uncertainties[0]
    assert len(result.findings) == 1
    finding = result.findings[0]
    assert finding.manual_review_required is True
    assert finding.confirmed_failure is False
    assert finding.uncertainty is not None
    assert "stylesheet" in finding.uncertainty.lower()


def test_deterministic_issue_drafts_keep_confirmed_only() -> None:
    from app.scanner.deterministic import Finding
    from app.scanner.deterministic_pipeline import (
        DeterministicScanResult,
        deterministic_issue_drafts,
    )

    confirmed = Finding(
        source="deterministic-dom",
        rule_id="focusable-inside-hidden",
        node_key="btn",
        dom_evidence={
            "target": "button text=x",
            "target_id": "btn",
            "selector": "#btn",
            "hiding_ancestor": "div aria-hidden=true",
            "hiding_mechanism": "aria-hidden-true",
            "note": "The ancestor has aria-hidden=true.",
        },
        wcag_criterion="4.1.2 Name, Role, Value",
        supporting_observations=["Hidden mechanism: aria-hidden-true."],
        confidence="high",
        manual_review_required=False,
        severity_tier="serious",
        scored_rule_id="aria-hidden-focus",
    )
    manual = Finding(
        source="deterministic-dom",
        rule_id="aria-reference-target-exists",
        node_key="host",
        dom_evidence={
            "referencing_element": "div#host",
            "referencing_id": "host",
            "selector": "#host",
            "attribute": "aria-labelledby",
            "missing_target_id": "missing",
            "element_present_but_not_rendered": True,
            "note": "present but hidden",
        },
        wcag_criterion="4.1.2 Name, Role, Value",
        supporting_observations=["Attribute: aria-labelledby."],
        confidence="medium",
        manual_review_required=True,
        severity_tier="moderate",
    )
    result = DeterministicScanResult(findings=[confirmed, manual], rendered_page_used=True)
    drafts = deterministic_issue_drafts(result)
    assert [draft.rule_id for draft in drafts] == ["aria-hidden-focus"]
    draft = drafts[0]
    assert draft.nodes[0].target == ["#btn"]
    assert "deterministic-dom" in draft.description
    assert "focusable-inside-hidden" in draft.description
    assert "4.1.2" in draft.description
    assert draft.fingerprint.startswith("sha1:")


@pytest.mark.asyncio
async def test_rendered_page_resolves_stylesheet_class_hiding() -> None:
    from app.scanner.browser import BrowserManager
    from app.scanner.deterministic_pipeline import collect_deterministic_scan

    browser = BrowserManager(headless=True)
    started = await browser.start()
    if not started:
        pytest.skip("Chromium unavailable")
    try:
        context = await browser.new_context(viewport={"width": 1280, "height": 800})
        page = await context.new_page()
        html = (
            "<!DOCTYPE html><html><head><style>.off{display:none}</style></head>"
            '<body><div class="off"><button id="btn-class-hidden">x</button></div>'
            "</body></html>"
        )
        await page.set_content(html, wait_until="load")
        result = await collect_deterministic_scan(page, html, axe_findings=[])
        assert result.rendered_page_used is True
        assert result.uncertainties == []
        assert len(result.findings) == 1
        finding = result.findings[0]
        assert finding.dom_evidence["selector"] == "#btn-class-hidden"
        assert finding.dom_evidence["hiding_mechanism"] == "display-none"
        assert finding.manual_review_required is True
        await context.close()
    finally:
        await browser.stop()


def test_evaluator_separates_manual_review_and_deterministic_counts() -> None:
    from benchmark.evaluator import score_detection

    dataset = {"cases": [{"id": "c", "checks": []}]}
    runs = [
        {
            "case_id": "c",
            "repeat": 1,
            "error": None,
            "findings": [
                {
                    "rule_id": "focusable-inside-hidden",
                    "node": "btn",
                    "kind": "violation",
                    "source": "deterministic-dom",
                    "confidence": "high",
                    "manual_review_required": False,
                    "confirmed_failure": True,
                    "dom_evidence": {
                        "target_id": "btn",
                        "selector": "#btn",
                        "hiding_mechanism": "aria-hidden-true",
                    },
                },
                {
                    "rule_id": "aria-reference-target-exists",
                    "node": "host",
                    "kind": "manual_review",
                    "source": "deterministic-dom",
                    "confidence": "medium",
                    "manual_review_required": True,
                    "uncertainty": "present but hidden",
                    "dom_evidence": {
                        "referencing_id": "host",
                        "selector": "#host",
                        "missing_target_id": "hidden",
                        "element_present_but_not_rendered": True,
                    },
                },
            ],
            "deterministic": {
                "rendered_page_used": True,
                "uncertainties": [],
                "findings": [
                    {
                        "rule_id": "focusable-inside-hidden",
                        "source": "deterministic-dom",
                        "node_key": "btn",
                        "selector": "#btn",
                        "dom_evidence": {
                            "target_id": "btn",
                            "selector": "#btn",
                            "hiding_mechanism": "aria-hidden-true",
                        },
                        "confidence": "high",
                        "manual_review_required": False,
                        "confirmed_failure": True,
                    },
                    {
                        "rule_id": "aria-reference-target-exists",
                        "source": "deterministic-dom",
                        "node_key": "host",
                        "selector": "#host",
                        "dom_evidence": {
                            "referencing_id": "host",
                            "selector": "#host",
                            "missing_target_id": "hidden",
                            "element_present_but_not_rendered": True,
                        },
                        "confidence": "medium",
                        "manual_review_required": True,
                        "confirmed_failure": False,
                    },
                ],
                "duplicates_suppressed": [],
                "counts_by_rule": {
                    "focusable-inside-hidden": {},
                    "aria-reference-target-exists": {},
                },
            },
        }
    ]
    result = score_detection(dataset, runs)
    det = result["deterministic"]
    assert det["active"] is True
    assert det["total_confirmed_findings"] == 1
    assert det["total_manual_review_findings"] == 1
    assert det["axe_duplicate_findings"] == 0
    assert det["rules"]["focusable-inside-hidden"]["confirmed_findings"] == 1
    assert det["rules"]["aria-reference-target-exists"]["manual_review_findings"] == 1
    manual = result["manual_review_findings"]
    assert len(manual) == 1
    assert manual[0]["findings"][0]["rule_id"] == "aria-reference-target-exists"
    unlabelled_rules = {
        item["rule_id"]
        for case in result["unlabelled_findings"]
        for item in case["findings"]
    }
    assert "focusable-inside-hidden" in unlabelled_rules
    assert "aria-reference-target-exists" not in unlabelled_rules


def test_manual_review_flag_persists_from_evidence() -> None:
    evidence = [
        {
            "rule": "focusable-inside-hidden",
            "target": "a#x",
            "selector": "#x",
            "hiding_ancestor": "div[aria-hidden=true]",
            "hiding_mechanism": "aria-hidden-true",
            "hiding_ancestor_tag": "div",
            "hiding_ancestor_attrs": {"aria-hidden": "true"},
            "computed_style": {},
            "node_inside_hidden": True,
            "note": "",
            "manual_review_required": True,
        }
    ]
    findings = focusable_inside_hidden_to_findings(evidence)
    assert findings[0].manual_review_required is True
