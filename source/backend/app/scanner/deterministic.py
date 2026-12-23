"""Deterministic complementary checks and a unified finding model.

These checks run on the captured document and the live page, not on axe output.
They are intentionally complementary: they report evidence for issues whose
expected behaviour is reliably established, and they do not try to duplicate the
scored identity of an axe rule. When an axe rule already covers a case, the
caller records both sources in the unified model rather than inventing a second
scored rule.

The unified finding model is the canonical record for any issue the benchmark or
the app wants to reason about. It carries source, rule identity, DOM evidence,
WCAG criterion, confidence/uncertainty, duplicate relationships, and a manual-
review flag. A small deduplication helper keeps two sources that flag the same
underlying issue from being counted as separate distinct violations by default.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any

from app.scanner.node_context import VOID_ELEMENTS
from app.scanner.rules_meta import principle_for, severity_rank

#: Detection source recorded on every deterministic Finding.
DETERMINISTIC_SOURCE = "deterministic-dom"


# ---------------------------------------------------------------------------
# Focusable element detection
# ---------------------------------------------------------------------------

FOCUSABLE_OPENING_TAGS = frozenset(
    {
        "a",
        "area",
        "button",
        "input",
        "select",
        "textarea",
    }
)

#: ARIA attributes whose value is an ID reference (or list of ID references).
ARIA_REFERENCE_ATTRS = frozenset(
    {
        "aria-labelledby",
        "aria-describedby",
        "aria-controls",
        "aria-activedescendant",
        "aria-owns",
        "aria-flowto",
    }
)

#: Roles that the HTML AAM and ARIA practice treat as focusable by default when
#: they are exposed in the accessibility tree.
FOCUSABLE_ROLES = frozenset(
    {
        "button",
        "checkbox",
        "columnheader",
        "combobox",
        "grid",
        "gridcell",
        "link",
        "listbox",
        "menuitem",
        "option",
        "radio",
        "radiogroup",
        "row",
        "rowheader",
        "searchbox",
        "slider",
        "spinbutton",
        "switch",
        "tab",
        "textbox",
        "tree",
        "treegrid",
        "treeitem",
    }
)

ARIAAttrPattern = re.compile(r"\b(aria-[a-z][a-z0-9-]*)=\"([^\"]*)\"", re.IGNORECASE)
ARIAAttrAttrPattern = re.compile(r"\b(aria-[a-z][a-z0-9-]*)=\s*([a-zA-Z_][a-zA-Z0-9_.-]*)", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Unified finding model
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class Finding:
    """Canonical record for one accessibility issue from any source.

    Two sources may attach to the same logical issue without inventing a second
    scored rule. The ``duplicate_of`` relationships exist so a caller can fold
    duplicates into one counted finding when it chooses to, but the model does
    not auto-pick the more severe source.
    """

    source: str
    rule_id: str
    node_key: str
    dom_evidence: dict[str, Any]
    wcag_criterion: str
    supporting_observations: list[str] = field(default_factory=list)
    confidence: str = "medium"
    uncertainty: str | None = None
    duplicate_of: list[str] = field(default_factory=list)
    manual_review_required: bool = False
    severity_tier: str = "minor"
    scored_rule_id: str | None = None

    @property
    def evidence_key(self) -> str:
        """A stable key for the underlying issue, used for deduplication.

        Two sources that describe the same rule and the same element share a key.
        Extra evidence (hiding ancestor, mechanism) stays in ``dom_evidence`` so a
        source with less detail still folds into the same cluster.
        """
        evidence = self.dom_evidence
        if self.rule_id in {"focusable-inside-hidden", "hidden-attribute-focusable"}:
            target = (
                evidence.get("target_id")
                or evidence.get("selector")
                or evidence.get("target")
                or evidence.get("node")
                or self.node_key
            )
            return f"{self.rule_id}::{target}"
        if self.rule_id in {"aria-reference-target-exists", "aria-reference-target-missing"}:
            target = (
                evidence.get("referencing_id")
                or evidence.get("selector")
                or evidence.get("referencing_element")
                or evidence.get("node")
                or self.node_key
            )
            attribute = evidence.get("attribute") or ""
            missing_id = evidence.get("missing_target_id") or ""
            return f"{self.rule_id}::{target}::{attribute}::{missing_id}"
        return f"{self.source}::{self.rule_id}::{self.node_key}"

    @property
    def confirmed_failure(self) -> bool:
        """True only for a high-confidence finding that needs no human review."""
        return self.confidence == "high" and not self.manual_review_required


@dataclass(slots=True)
class FindingCluster:
    """One deduplicated issue across sources, plus its manual-review status."""

    finding: Finding
    sources: list[str] = field(default_factory=list)
    most_severe_impact: str = "minor"
    manual_review_required: bool = False
    note: str | None = None


def _confidence_for(source: str, rule_id: str, dom_evidence: dict[str, Any]) -> str:
    """Return a conservative confidence tier. Never fabricate certainty."""
    rule = rule_id or source
    if rule in {"focusable-inside-hidden", "hidden-attribute-focusable"}:
        hiding = dom_evidence.get("hiding_mechanism") or ""
        if hiding in {"display-none", "visibility-hidden", "hidden-attribute", "aria-hidden-true", "disconnected"}:
            return "high"
        return "medium"
    if rule in {"aria-reference-target-exists", "aria-reference-target-missing"}:
        missing_id = dom_evidence.get("missing_target_id") or ""
        element_present = dom_evidence.get("element_present_but_not_rendered") or False
        if missing_id and not element_present:
            return "high"
        if missing_id and element_present:
            return "medium"
        return "low"
    return "medium"


def _uncertainty_for(source: str, rule_id: str, dom_evidence: dict[str, Any]) -> str | None:
    """Return an honest uncertainty note when the finding is not airtight."""
    rule = rule_id or source
    if rule in {"focusable-inside-hidden", "hidden-attribute-focusable"}:
        return None
    if rule in {"aria-reference-target-exists", "aria-reference-target-missing"}:
        if dom_evidence.get("element_present_but_not_rendered"):
            return "Referenced element exists in the DOM but is not rendered; the referencing ARIA relationship may still be usable by assistive technology depending on context."
        if dom_evidence.get("referenced_id_is_empty"):
            return "The referenced ID value is empty; treat the relationship as unresolved rather than as a hard missing-target violation."
        return None
    return None


def _wcag_for(rule_id: str) -> str:
    if rule_id in {"focusable-inside-hidden", "hidden-attribute-focusable", "aria-hidden-focus"}:
        return "4.1.2 Name, Role, Value"
    if rule_id in {"aria-reference-target-exists", "aria-reference-target-missing", "aria-references"}:
        return "4.1.2 Name, Role, Value"
    return principle_for(rule_id)


def _merge_duplicate_findings(findings: list[Finding]) -> list[FindingCluster]:
    """Fold findings that describe the same underlying issue into one cluster.

    Two findings are treated as duplicates when they share the same rule identity
    and the same evidence key. The cluster keeps both sources visible and marks
    manual review when any source flagged it, but does not escalate to the worse
    outcome by default.
    """
    by_key: dict[str, list[Finding]] = {}
    for finding in findings:
        by_key.setdefault(finding.evidence_key, []).append(finding)

    clusters: list[FindingCluster] = []
    for key, group in by_key.items():
        if len(group) == 1:
            f = group[0]
            clusters.append(
                FindingCluster(
                    finding=f,
                    sources=[f.source],
                    most_severe_impact=f.severity_tier,
                    manual_review_required=f.manual_review_required,
                    note=None,
                )
            )
            continue

        sources = [f.source for f in group]
        manual_review = any(f.manual_review_required for f in group)
        severity = min(group, key=lambda f: severity_rank(f.severity_tier)).severity_tier
        representative = group[0]
        notes: list[str] = []
        if len({f.rule_id for f in group}) > 1:
            notes.append("Multiple sources flagged the same element under different rule identities; both are recorded without auto-picking the more severe one.")
        if any(f.uncertainty for f in group):
            notes.append("At least one source flagged uncertainty on this issue.")
        clusters.append(
            FindingCluster(
                finding=representative,
                sources=sources,
                most_severe_impact=severity,
                manual_review_required=manual_review,
                note=" ".join(notes) if notes else None,
            )
        )
    return clusters


# ---------------------------------------------------------------------------
# Helpers for DOM inspection
# ---------------------------------------------------------------------------

def _norm_text(value: str | None) -> str:
    return (value or "").strip().lower()


def _style_text(node: Any) -> str:
    style = node.get("style")
    if not style:
        attr = node.get("attr") or {}
        if isinstance(attr, dict):
            style = attr.get("style") or ""
    return _norm_text(str(style or "")).replace(" ", "")


def _is_hidden_display(node: Any) -> bool:
    return "display:none" in _style_text(node)


def _is_hidden_visibility(node: Any) -> bool:
    return "visibility:hidden" in _style_text(node)


def _aria_hidden_value(node: Any) -> str | None:
    attr = node.get("attr") or {}
    value = attr.get("aria-hidden") or attr.get("ariaHidden")
    if value is None:
        return None
    if isinstance(value, str):
        return value.strip().lower() or None
    return None


def _hidden_attribute(node: Any) -> bool:
    attr = node.get("attr") or {}
    return "hidden" in {key.lower() for key in attr}


def _tabindex_focusable(node: Any) -> bool:
    attr = node.get("attr") or {}
    value = attr.get("tabindex") or attr.get("tabIndex")
    if not isinstance(value, (int, float, str)):
        return False
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return int(value) >= 0
    if isinstance(value, str):
        if value.strip() == "":
            return False
        try:
            return int(value.strip()) >= 0
        except ValueError:
            return False
    return False


def _contenteditable_focusable(node: Any, document: str) -> bool:
    attr = node.get("attr") or {}
    if not isinstance(attr, dict):
        return False
    if "contenteditable" not in {key.lower() for key in attr}:
        return False
    value = attr.get("contenteditable")
    if value is None:
        value = attr.get("contentEditable")
    normalized = _norm_text("" if value is None else str(value))
    return normalized in {"", "true", "plaintext-only"}


def _focusable_opening_tag(node: Any) -> bool:
    tag = (node.get("tag") or "").lower()
    if tag not in FOCUSABLE_OPENING_TAGS:
        return False
    attr = node.get("attr") or {}
    if not isinstance(attr, dict):
        return False
    if "disabled" in {key.lower() for key in attr}:
        return False
    if tag in {"a", "area"}:
        return "href" in {key.lower() for key in attr}
    if tag == "input":
        input_type = _norm_text(attr.get("type"))
        return input_type != "hidden"
    return True


def _role_focusable(node: Any) -> bool:
    attr = node.get("attr") or {}
    if not isinstance(attr, dict):
        return False
    role = _norm_text(attr.get("role"))
    if role:
        return role in FOCUSABLE_ROLES
    return False


def _computed_style(page: Any, selector: str) -> dict[str, str | None]:
    """Read computed CSS for the first element matching ``selector``.

    This is used only to report the hiding mechanism with evidence. If the
    element cannot be reached, the caller treats the node as unreachable and
    reports uncertainty rather than inventing a value.
    """
    try:
        locator = page.locator(selector).first
        if not locator:
            return {}
        style = locator.evaluate("el => getComputedStyle(el)")  # type: ignore[no-untyped-call]
        if isinstance(style, dict):
            return {k: v for k, v in style.items() if isinstance(v, str)}
    except Exception:
        pass
    return {}


def _ancestor_chain(node: dict, document: str) -> list[dict]:
    """Return the node's ancestors in the parsed DOM tree, nearest first."""
    chain: list[dict] = []
    parent = node.get("parent")
    while parent is not None and isinstance(parent, dict):
        chain.append(parent)
        parent = parent.get("parent")
    return chain


def _node_text(node: dict) -> str:
    return (node.get("text") or "").strip()


def _node_id(node: dict) -> str | None:
    attr = node.get("attr") or {}
    for key in ("id", "htmlId", "idAttribute"):
        value = attr.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


# ---------------------------------------------------------------------------
# Deterministic checks
# ---------------------------------------------------------------------------

def find_focusable_inside_hidden(
    document: str,
    tree: dict[str, Any],
    page: Any | None = None,
) -> list[dict]:
    """Return evidence for focusable elements inside hidden ancestors.

    A focusable element is reported when it is inside an ancestor that is hidden
    in the accessibility tree: display:none, visibility:hidden, the HTML hidden
    attribute, aria-hidden=true, or the element is disconnected from layout in the
    live page.

    Each result is evidence, not a scored axe duplicate. The caller decides whether
    to map it onto a scored rule.
    """
    results: list[dict] = []
    if not isinstance(tree, dict):
        return results
    for node in _iter_nodes(tree):
        if not isinstance(node, dict):
            continue
        if not _is_focusable_node(node, document):
            continue
        hiding = _nearest_hiding_ancestor(node, document)
        if not hiding:
            continue
        mechanism = _hiding_mechanism(hiding, page, node)
        if mechanism is None:
            continue
        target = _focusable_description(node)
        results.append(
            {
                "rule": "focusable-inside-hidden",
                "target": target,
                "selector": _target_selector(node),
                "target_id": _node_id(node) or "",
                "hiding_ancestor": _ancestor_description(hiding),
                "hiding_mechanism": mechanism,
                "hiding_ancestor_tag": (hiding.get("tag") or "").lower(),
                "hiding_ancestor_attrs": {k: v for k, v in (hiding.get("attr") or {}).items()},
                "computed_style": _computed_style(page, _target_selector(node)) if page is not None else {},
                "node_inside_hidden": True,
                "note": _hiding_note(hiding, mechanism),
            }
        )
    return results


def find_aria_reference_target_missing(
    document: str,
    tree: dict[str, Any],
    page: Any | None = None,
    visibility_map: dict[str, dict[str, Any]] | None = None,
) -> list[dict]:
    """Return evidence for ARIA relationship attributes referencing non-existent IDs.

    The check flags attributes whose target ID does not resolve to a visible
    element in the document. A reference to an element that is present in the DOM
    but not rendered is recorded as a different confidence tier, not as a hard
    missing-target violation.
    """
    results: list[dict] = []
    if not isinstance(tree, dict):
        return results
    ids = _collect_ids(tree)
    references = _collect_aria_references(tree)
    for ref in references:
        target_id = ref.get("target_id") or ""
        if not target_id:
            results.append(
                {
                    "rule": "aria-reference-target-exists",
                    "referencing_element": _element_description(ref["node"]),
                    "referencing_id": _node_id(ref["node"]) or "",
                    "selector": _target_selector(ref["node"]),
                    "attribute": ref["attribute"],
                    "missing_target_id": "",
                    "target_id_is_empty": True,
                    "element_present_but_not_rendered": False,
                    "confidence": "low",
                    "note": "The referenced ID value is empty; treat the relationship as unresolved.",
                }
            )
            continue
        target_node = ids.get(target_id) or ids.get(target_id.lower())
        if target_node is None:
            results.append(
                {
                    "rule": "aria-reference-target-exists",
                    "referencing_element": _element_description(ref["node"]),
                    "referencing_id": _node_id(ref["node"]) or "",
                    "selector": _target_selector(ref["node"]),
                    "attribute": ref["attribute"],
                    "missing_target_id": target_id,
                    "target_id_is_empty": False,
                    "element_present_but_not_rendered": False,
                    "confidence": "high",
                    "note": f"No element with id={target_id!r} exists in the document.",
                }
            )
            continue
        rendered: bool | None = None
        if visibility_map is not None:
            info = visibility_map.get(target_id) or visibility_map.get(target_id.lower())
            if isinstance(info, dict) and info.get("present"):
                rendered = bool(info.get("rendered"))
        if rendered is None:
            rendered = _is_node_rendered(target_node, tree, page)
        if not rendered:
            results.append(
                {
                    "rule": "aria-reference-target-exists",
                    "referencing_element": _element_description(ref["node"]),
                    "referencing_id": _node_id(ref["node"]) or "",
                    "selector": _target_selector(ref["node"]),
                    "attribute": ref["attribute"],
                    "missing_target_id": target_id,
                    "target_id_is_empty": False,
                    "element_present_but_not_rendered": True,
                    "confidence": "medium",
                    "note": f"An element with id={target_id!r} exists in the document but is not rendered.",
                }
            )
    return results


def _is_focusable_node(node: dict, document: str) -> bool:
    if _focusable_opening_tag(node):
        return True
    if _tabindex_focusable(node):
        return True
    if _role_focusable(node):
        return True
    if _contenteditable_focusable(node, document):
        return True
    return False


def _focusable_description(node: dict) -> str:
    tag = (node.get("tag") or "").lower()
    attr = node.get("attr") or {}
    role = _norm_text(attr.get("role") or attr.get("ariaRole"))
    tabindex = attr.get("tabindex") or attr.get("tabIndex")
    href = attr.get("href") or attr.get("htmlHref")
    label = _node_text(node) or ""
    parts: list[str] = [f"{tag}"]
    if role:
        parts.append(f"role={role}")
    if tabindex is not None:
        parts.append(f"tabindex={tabindex}")
    if tag == "a" and href:
        parts.append(f"href={href}")
    if label:
        parts.append(f"text={label[:120]}")
    return " ".join(parts)


def _target_selector(node: dict) -> str:
    """Return a best-effort selector for the node, or an empty string."""
    seq = node.get("sequence") or ""
    if isinstance(seq, str) and seq.strip():
        return seq.strip()
    selector = node.get("selector") or ""
    if isinstance(selector, str) and selector.strip():
        return selector.strip()
    attr = node.get("attr") or {}
    id_value = attr.get("id") or attr.get("htmlId")
    if isinstance(id_value, str) and id_value.strip():
        return f"#{css_escape(id_value.strip())}"
    return ""


def _ancestor_description(node: dict) -> str:
    tag = (node.get("tag") or "").lower()
    attr = node.get("attr") or {}
    aria_hidden = attr.get("aria-hidden") or attr.get("ariaHidden")
    hidden_attr = "hidden" in {k.lower() for k in attr}
    parts: list[str] = [f"{tag}"]
    if aria_hidden:
        parts.append(f"aria-hidden={aria_hidden}")
    if hidden_attr:
        parts.append("hidden")
    return " ".join(parts)


def _hiding_mechanism(hiding_node: dict, page: Any | None, focusable_node: dict) -> str | None:
    """Classify the hiding mechanism. Returns None if the node is not hidden."""
    if _is_hidden_display(hiding_node):
        return "display-none"
    if _is_hidden_visibility(hiding_node):
        return "visibility-hidden"
    if _hidden_attribute(hiding_node):
        return "hidden-attribute"
    if _aria_hidden_value(hiding_node) == "true":
        return "aria-hidden-true"
    if page is not None:
        selector = _target_selector(focusable_node)
        if selector:
            box = _computed_style(page, selector)
            if box.get("display") == "none" or box.get("visibility") == "hidden":
                return "display-none" if box.get("display") == "none" else "visibility-hidden"
    return None


def _hiding_note(hiding_node: dict, mechanism: str) -> str:
    if mechanism in {"display-none", "visibility-hidden"}:
        return f"The ancestor has CSS {mechanism.replace('-', ': ')}."
    if mechanism == "hidden-attribute":
        return "The ancestor has the HTML hidden attribute."
    if mechanism == "aria-hidden-true":
        return "The ancestor has aria-hidden=true."
    return ""


def _is_node_rendered(node: dict, tree: dict[str, Any], page: Any | None) -> bool:
    """Return True if the node is rendered in the live page or appears visible."""
    if page is not None:
        selector = _target_selector(node)
        if selector:
            try:
                locator = page.locator(selector).first
                box = locator.bounding_box(timeout=500)  # type: ignore[no-untyped-call]
                if box and box.get("width", 0) > 0 and box.get("height", 0) > 0:
                    return True
            except Exception:
                pass
    if _is_hidden_display(node) or _is_hidden_visibility(node):
        return False
    if _hidden_attribute(node) or _aria_hidden_value(node) == "true":
        return False
    # Without a live page, absence of a hiding marker is treated as rendered.
    return True


def _collect_ids(tree: dict[str, Any]) -> dict[str, dict]:
    """Return a mapping from lowercase id value to the node that defines it."""
    ids: dict[str, dict] = {}
    for node in _iter_nodes(tree):
        if not isinstance(node, dict):
            continue
        id_value = _node_id(node)
        if not id_value:
            continue
        ids[id_value.lower()] = node
    return ids


def _collect_aria_references(tree: dict[str, Any]) -> list[dict]:
    """Return one entry for each ARIA attribute / id value on the tree."""
    results: list[dict] = []
    if not isinstance(tree, dict):
        return results
    for node in _iter_nodes(tree):
        if not isinstance(node, dict):
            continue
        attr = node.get("attr") or {}
        if not isinstance(attr, dict):
            continue
        lowered = {str(key).lower(): value for key, value in attr.items()}
        for key in sorted(ARIA_REFERENCE_ATTRS):
            if key not in lowered:
                continue
            value = lowered[key]
            if not isinstance(value, str):
                continue
            targets = [part for part in re.split(r"\s+", value.strip()) if part]
            if not targets:
                results.append({"node": node, "attribute": key, "target_id": ""})
                continue
            for target in targets:
                results.append(
                    {
                        "node": node,
                        "attribute": key,
                        "target_id": target,
                    }
                )
    return results


def _iter_nodes(tree: dict[str, Any]) -> list[dict]:
    """Walk the parsed tree in document order, yielding every node."""
    if not isinstance(tree, dict):
        return []
    result: list[dict] = []
    stack: list[dict] = [tree]
    while stack:
        node = stack.pop()
        if not isinstance(node, dict):
            continue
        result.append(node)
        children = node.get("nodes") or []
        if isinstance(children, list):
            # Push children in reverse so the leftmost is popped first.
            stack.extend(reversed(children))
    return result


def _element_description(node: dict) -> str:
    tag = (node.get("tag") or "").lower()
    id_value = _node_id(node)
    parts: list[str] = [tag]
    if id_value:
        parts.append(f"#{id_value}")
    return "".join(parts)


def css_escape(value: str) -> str:
    """Escape the characters of an id for use in a CSS id selector."""
    bs = chr(92)
    pieces: list[str] = []
    for ch in value:
        if ch.isalnum() or ch in '_-':
            pieces.append(ch)
        else:
            pieces.append(bs + ch)
    if pieces and pieces[0].isdigit():
        pieces[0] = bs + '3' + pieces[0] + ' '
    return ''.join(pieces)

def find_focusable_inside_hidden_evidence_only(tree: dict[str, Any]) -> list[dict]:
    """Evidence-only path for tests and fixtures: no document/page, no computed style."""
    results: list[dict] = []
    if not isinstance(tree, dict):
        return results
    for node in _iter_nodes(tree):
        if not isinstance(node, dict):
            continue
        if not _is_focusable_node(node, ""):
            continue
        hiding = _nearest_hiding_ancestor(node, "")
        if not hiding:
            continue
        mechanism = _hiding_mechanism(hiding, None, node)
        if mechanism is None:
            continue
        target = _focusable_description(node)
        results.append(
            {
                "rule": "focusable-inside-hidden",
                "target": target,
                "selector": _target_selector(node),
                "target_id": _node_id(node) or "",
                "hiding_ancestor": _ancestor_description(hiding),
                "hiding_mechanism": mechanism,
                "hiding_ancestor_tag": (hiding.get("tag") or "").lower(),
                "hiding_ancestor_attrs": {k: v for k, v in (hiding.get("attr") or {}).items()},
                "computed_style": {},
                "node_inside_hidden": True,
                "note": _hiding_note(hiding, mechanism),
            }
        )
    return results


def find_aria_reference_target_missing_evidence_only(tree: dict[str, Any]) -> list[dict]:
    """Evidence-only path for tests and fixtures: no document/page, no computed style."""
    results: list[dict] = []
    if not isinstance(tree, dict):
        return results
    ids = _collect_ids(tree)
    references = _collect_aria_references(tree)
    for ref in references:
        target_id = ref.get("target_id") or ""
        if not target_id:
            results.append(
                {
                    "rule": "aria-reference-target-exists",
                    "referencing_element": _element_description(ref["node"]),
                    "referencing_id": _node_id(ref["node"]) or "",
                    "selector": _target_selector(ref["node"]),
                    "attribute": ref["attribute"],
                    "missing_target_id": "",
                    "target_id_is_empty": True,
                    "element_present_but_not_rendered": False,
                    "confidence": "low",
                    "note": "The referenced ID value is empty; treat the relationship as unresolved.",
                }
            )
            continue
        target_node = ids.get(target_id) or ids.get(target_id.lower())
        if target_node is None:
            results.append(
                {
                    "rule": "aria-reference-target-exists",
                    "referencing_element": _element_description(ref["node"]),
                    "referencing_id": _node_id(ref["node"]) or "",
                    "selector": _target_selector(ref["node"]),
                    "attribute": ref["attribute"],
                    "missing_target_id": target_id,
                    "target_id_is_empty": False,
                    "element_present_but_not_rendered": False,
                    "confidence": "high",
                    "note": f"No element with id={target_id!r} exists in the document.",
                }
            )
            continue
        rendered = _is_node_rendered(target_node, tree, None)
        if not rendered:
            results.append(
                {
                    "rule": "aria-reference-target-exists",
                    "referencing_element": _element_description(ref["node"]),
                    "referencing_id": _node_id(ref["node"]) or "",
                    "selector": _target_selector(ref["node"]),
                    "attribute": ref["attribute"],
                    "missing_target_id": target_id,
                    "target_id_is_empty": False,
                    "element_present_but_not_rendered": True,
                    "confidence": "medium",
                    "note": f"An element with id={target_id!r} exists in the document but is not rendered.",
                }
            )
    return results


def focusable_inside_hidden_to_findings(
    evidence: list[dict[str, Any]],
) -> list[Finding]:
    """Convert raw focusable-inside-hidden evidence into unified Finding records."""
    results: list[Finding] = []
    for item in evidence:
        if not isinstance(item, dict):
            continue
        if item.get("rule") != "focusable-inside-hidden":
            continue
        dom_evidence = {
            "target": item.get("target"),
            "target_id": item.get("target_id") or "",
            "selector": item.get("selector"),
            "hiding_ancestor": item.get("hiding_ancestor"),
            "hiding_mechanism": item.get("hiding_mechanism"),
            "hiding_ancestor_tag": item.get("hiding_ancestor_tag"),
            "hiding_ancestor_attrs": item.get("hiding_ancestor_attrs"),
            "computed_style": item.get("computed_style"),
            "node_inside_hidden": item.get("node_inside_hidden"),
            "note": item.get("note"),
        }
        confidence = _confidence_for(DETERMINISTIC_SOURCE, "focusable-inside-hidden", dom_evidence)
        mechanism = dom_evidence.get("hiding_mechanism") or ""
        uncertainty = _uncertainty_for(DETERMINISTIC_SOURCE, "focusable-inside-hidden", dom_evidence)
        manual_review = bool(item.get("manual_review_required"))
        if mechanism != "aria-hidden-true":
            manual_review = True
            mechanism_note = (
                f"The hiding mechanism {mechanism or 'unknown'} removes the element from the tab order "
                "or accessibility tree in browsers; this evidence is recorded for manual review and "
                "is not counted as a confirmed failure."
            )
            uncertainty = f"{uncertainty} {mechanism_note}".strip() if uncertainty else mechanism_note
        results.append(
            Finding(
                source=DETERMINISTIC_SOURCE,
                rule_id="focusable-inside-hidden",
                node_key=dom_evidence.get("target_id") or dom_evidence.get("selector") or dom_evidence["target"] or "",
                dom_evidence=dom_evidence,
                wcag_criterion=_wcag_for("focusable-inside-hidden"),
                supporting_observations=[
                    f"Hidden mechanism: {mechanism or 'unknown'}.",
                    dom_evidence.get("note") or "",
                ],
                confidence=confidence,
                uncertainty=uncertainty,
                manual_review_required=manual_review,
                severity_tier="serious" if not manual_review else "moderate",
            )
        )
    return results


def aria_reference_target_missing_to_findings(
    evidence: list[dict[str, Any]],
) -> list[Finding]:
    """Convert raw aria-reference-target-missing evidence into unified Finding records."""
    results: list[Finding] = []
    for item in evidence:
        if not isinstance(item, dict):
            continue
        if item.get("rule") != "aria-reference-target-exists":
            continue
        dom_evidence = {
            "referencing_element": item.get("referencing_element"),
            "referencing_id": item.get("referencing_id") or "",
            "selector": item.get("selector"),
            "attribute": item.get("attribute"),
            "missing_target_id": item.get("missing_target_id"),
            "target_id_is_empty": item.get("target_id_is_empty"),
            "element_present_but_not_rendered": item.get("element_present_but_not_rendered"),
            "confidence": item.get("confidence"),
            "note": item.get("note"),
        }
        confidence = _confidence_for(DETERMINISTIC_SOURCE, "aria-reference-target-exists", dom_evidence)
        results.append(
            Finding(
                source=DETERMINISTIC_SOURCE,
                rule_id="aria-reference-target-exists",
                node_key=dom_evidence.get("referencing_id") or dom_evidence.get("selector") or dom_evidence["referencing_element"] or "",
                dom_evidence=dom_evidence,
                wcag_criterion=_wcag_for("aria-reference-target-exists"),
                supporting_observations=[
                    f"Referencing element: {dom_evidence.get('referencing_element') or 'unknown'}.",
                    f"Attribute: {dom_evidence.get('attribute') or 'unknown'}.",
                    dom_evidence.get("note") or "",
                ],
                confidence=confidence,
                uncertainty=_uncertainty_for(DETERMINISTIC_SOURCE, "aria-reference-target-exists", dom_evidence),
                manual_review_required=bool(item.get("manual_review_required"))
                or bool(dom_evidence.get("element_present_but_not_rendered"))
                or bool(dom_evidence.get("target_id_is_empty")),
                severity_tier="serious"
                if not (dom_evidence.get("element_present_but_not_rendered") or dom_evidence.get("target_id_is_empty"))
                else "moderate",
            )
        )
    return results


def triage_findings(findings: list[Finding]) -> list[FindingCluster]:
    """Deduplicate findings by evidence key and aggregate manual-review flags.

    When two engines flag the same underlying issue they are folded into one
    cluster so the benchmark does not count them as separate distinct violations.
    The cluster keeps both sources visible and marks manual review when any source
    flagged it, but does not escalate to the worse outcome by default.
    """
    return _merge_duplicate_findings(findings)


def build_focusable_inside_hidden_document(
    hidden_mechanism: str,
    focusable_tag: str,
    focusable_attrs: dict[str, str] | None = None,
) -> str:
    """Build a minimal self-contained HTML fixture for the focusable-inside-hidden check.

    ``hidden_mechanism`` is one of: aria-hidden, display-none, visibility-hidden,
    hidden-attribute.
    """
    focusable_attrs = focusable_attrs or {}
    if hidden_mechanism == "aria-hidden":
        return (
            "<!DOCTYPE html><html><body>"
            "<p>visible</p>"
            '<div aria-hidden="true" id="hidden_ancestor">'
            f"<{focusable_tag}"
            + "".join(f' {k}="{v}"' for k, v in focusable_attrs.items())
            + ">link</"
            + focusable_tag
            + "></div>"
            "</body></html>"
        )
    if hidden_mechanism == "display-none":
        return (
            "<!DOCTYPE html><html><body>"
            "<p>visible</p>"
            '<div style="display:none" id="hidden_ancestor">'
            f"<{focusable_tag}"
            + "".join(f' {k}="{v}"' for k, v in focusable_attrs.items())
            + ">link</"
            + focusable_tag
            + "></div>"
            "</body></html>"
        )
    if hidden_mechanism == "visibility-hidden":
        return (
            "<!DOCTYPE html><html><body>"
            "<p>visible</p>"
            '<div style="visibility:hidden" id="hidden_ancestor">'
            f"<{focusable_tag}"
            + "".join(f' {k}="{v}"' for k, v in focusable_attrs.items())
            + ">link</"
            + focusable_tag
            + "></div>"
            "</body></html>"
        )
    if hidden_mechanism == "hidden-attribute":
        return (
            "<!DOCTYPE html><html><body>"
            "<p>visible</p>"
            '<div hidden id="hidden_ancestor">'
            f"<{focusable_tag}"
            + "".join(f' {k}="{v}"' for k, v in focusable_attrs.items())
            + ">link</"
            + focusable_tag
            + "></div>"
            "</body></html>"
        )
    raise ValueError(f"Unknown hidden_mechanism: {hidden_mechanism!r}")


def build_aria_reference_missing_document(
    referencing_tag: str = "div",
    missing_id: str = "missing-id",
    present_orphan_id: str | None = None,
    referencing_attrs: dict[str, str] | None = None,
) -> str:
    """Build a minimal self-contained HTML fixture for the aria-reference-target-missing check.

    The fixture always contains a referencing element whose target ID is ``missing_id``.
    If ``present_orphan_id`` is given, the fixture also contains an element with that id
    that is present but hidden (display:none), so the check can exercise the
    "present but not rendered" tier.
    """
    referencing_attrs = referencing_attrs or {"aria-labelledby": missing_id}
    attr_parts = [f'{key}="{value}"' for key, value in referencing_attrs.items()]
    parts = [
        "<!DOCTYPE html><html><body>",
        f'<{referencing_tag} id="ref-host" {" ".join(attr_parts)} ref-host>placeholder</{referencing_tag}>',
    ]
    if present_orphan_id is not None:
        parts.append(f'<span id="{present_orphan_id}" style="display:none">orphan</span>')
    parts.append("</body></html>")
    return "".join(parts)


class _TreeBuilder(HTMLParser):
    """Build a simple DOM tree with parent pointers from an HTML string."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root: dict[str, Any] = {
            "tag": "document",
            "attr": {},
            "nodes": [],
            "parent": None,
            "text": "",
        }
        self.stack: list[dict[str, Any]] = [self.root]

    def _make_node(self, tag: str, attrs: list[tuple[str, str | None]]) -> dict[str, Any]:
        return {
            "tag": tag.lower(),
            "attr": {name.lower(): (value if value is not None else "") for name, value in attrs},
            "nodes": [],
            "parent": self.stack[-1],
            "text": "",
        }

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = self._make_node(tag, attrs)
        self.stack[-1]["nodes"].append(node)
        if tag.lower() not in VOID_ELEMENTS:
            self.stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = self._make_node(tag, attrs)
        self.stack[-1]["nodes"].append(node)

    def handle_endtag(self, tag: str) -> None:
        lowered = tag.lower()
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].get("tag") == lowered:
                del self.stack[index:]
                return

    def handle_data(self, data: str) -> None:
        text = data.strip()
        if text:
            current = self.stack[-1]
            current["text"] = (current.get("text", "") + " " + text).strip()


def _assign_tree_selectors(root: dict[str, Any]) -> None:
    """Give every node a stable selector: #id when present, else a CSS path."""

    def walk(node: dict[str, Any], parent_selector: str, is_root: bool = False) -> None:
        if is_root:
            selector = ""
        else:
            tag = (node.get("tag") or "").lower()
            attr = node.get("attr") or {}
            id_value = attr.get("id")
            if isinstance(id_value, str) and id_value.strip():
                selector = f"#{css_escape(id_value.strip())}"
            else:
                parent = node.get("parent")
                siblings = (
                    [child for child in (parent.get("nodes") or []) if child.get("tag") == tag]
                    if isinstance(parent, dict)
                    else []
                )
                part = tag
                if len(siblings) > 1:
                    try:
                        index = siblings.index(node) + 1
                    except ValueError:
                        index = 1
                    part = f"{tag}:nth-of-type({index})"
                selector = f"{parent_selector} > {part}" if parent_selector else part
            node["selector"] = selector
        for child in node.get("nodes") or []:
            if isinstance(child, dict):
                walk(child, selector)

    walk(root, "", True)


def parse_dom_tree(document: str) -> dict[str, Any]:
    """Parse an HTML string into the tree shape the deterministic checks use."""
    builder = _TreeBuilder()
    try:
        builder.feed(document or "")
        builder.close()
    except Exception:
        pass
    _assign_tree_selectors(builder.root)
    return builder.root


def _nearest_hiding_ancestor(node: dict, document: str) -> dict | None:
    """Return the nearest ancestor that is hidden in the accessibility tree.

    Hidden means one of: CSS display:none, CSS visibility:hidden, the HTML hidden
    attribute, or aria-hidden=true. The returned ancestor is the first one found
    while walking up the parsed ancestor chain; if none is hidden, return None.

    This is intentionally conservative: it does not treat an empty aria-hidden as
    hidden, and it does not speculate about computed styles without the live page.
    """
    if not isinstance(node, dict):
        return None
    # Walk the parent chain built by the parser (nearest first).
    for ancestor in _ancestor_chain(node, document):
        if not isinstance(ancestor, dict):
            continue
        if _is_hidden_display(ancestor):
            return ancestor
        if _is_hidden_visibility(ancestor):
            return ancestor
        if _hidden_attribute(ancestor):
            return ancestor
        aria_hidden = _aria_hidden_value(ancestor)
        if aria_hidden == "true":
            return ancestor
    return None
