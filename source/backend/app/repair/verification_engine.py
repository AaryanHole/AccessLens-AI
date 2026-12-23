"""Day 3 independent semantic, accessible-name, widget, and DOM preservation verification.

A disappearing axe-core rule alone never establishes semantic success. This
module evaluates before/after HTML documents deterministically across:
1. Target modification & preservation of unrelated DOM/visible text.
2. Accessible-name quality, broken ARIA/label references, and conflicting sources.
3. Interactive widget keyboard operability, role/state validity, and relationships.
4. Clear outcome classification: VERIFIED, PARTIALLY_VERIFIED, FAILED, MANUAL_REVIEW.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any, Literal

from app.repair.confidence import GENERIC_NAMES
from app.scanner.node_context import visible_text
from app.scanner.sandbox import sanitize_document

SemanticOutcome = Literal["VERIFIED", "PARTIALLY_VERIFIED", "FAILED", "MANUAL_REVIEW"]

_EXTRA_GENERIC_NAMES = GENERIC_NAMES | frozenset(
    {
        "icon",
        "image",
        "img",
        "graphic",
        "untitled",
        "symbol",
        "placeholder",
        "link text",
        "action",
        "click me",
        "tap",
        "press",
        "btn",
    }
)
_WIDGET_ROLES = frozenset(
    {
        "button",
        "tab",
        "menuitem",
        "checkbox",
        "radio",
        "switch",
        "combobox",
        "slider",
        "spinbutton",
        "option",
        "treeitem",
    }
)
_NATIVE_FOCUSABLE = frozenset({"button", "a", "input", "select", "textarea", "summary"})
_IDREF_ATTRS = ("aria-labelledby", "aria-describedby", "aria-controls", "aria-owns", "for")


@dataclass(frozen=True, slots=True)
class _ParsedNode:
    ordinal: int
    tag: str
    attrs: dict[str, str]
    text: str
    parent_ordinal: int | None


class _DomCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.nodes: list[_ParsedNode] = []
        self._stack: list[tuple[int, str, dict[str, str], list[str]]] = []
        self._counter = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        parent = self._stack[-1][0] if self._stack else None
        ordinal = self._counter
        self._counter += 1
        self._stack.append((ordinal, t, attr_map, []))
        if t in {"img", "input", "br", "hr", "meta", "link"}:
            self._close_top(parent)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if self._stack and self._stack[-1][1] == tag.lower():
            parent = self._stack[-2][0] if len(self._stack) >= 2 else None
            self._close_top(parent)

    def handle_data(self, data: str) -> None:
        if self._stack:
            self._stack[-1][3].append(data)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        for idx in range(len(self._stack) - 1, -1, -1):
            if self._stack[idx][1] == t:
                while len(self._stack) - 1 >= idx:
                    parent = self._stack[-2][0] if len(self._stack) >= 2 else None
                    self._close_top(parent)
                break

    def _close_top(self, parent: int | None) -> None:
        ordinal, tag, attrs, text_parts = self._stack.pop()
        text = " ".join("".join(text_parts).split())
        self.nodes.append(_ParsedNode(ordinal=ordinal, tag=tag, attrs=attrs, text=text, parent_ordinal=parent))

    def flush_open(self) -> None:
        """Close any elements the document left open.

        Unclosed markup (malformed captures) must still be collected: silently
        dropping an unclosed ancestor would hide changes to it and produce a
        false preservation pass.
        """
        while self._stack:
            parent = self._stack[-2][0] if len(self._stack) >= 2 else None
            self._close_top(parent)


def _collect_dom(html: str) -> list[_ParsedNode]:
    parser = _DomCollector()
    parser.feed(html or "")
    parser.close()
    parser.flush_open()
    return sorted(parser.nodes, key=lambda n: n.ordinal)


@dataclass(frozen=True, slots=True)
class _CompoundSelector:
    """A single compound CSS selector (``tag#id.class[attr=value]``)."""

    tag: str | None
    element_id: str | None
    classes: tuple[str, ...]
    attrs: tuple[tuple[str, str | None], ...]


def _last_compound(selector: str) -> str:
    """Return the last compound of a (possibly descendant/child) selector.

    Combinators are ignored so ``html > head > meta[name=viewport]`` resolves via
    its final, most specific compound ``meta[name=viewport]``. Brackets are
    tracked so combinator characters inside an attribute value never split it.
    """
    s = selector.strip()
    depth = 0
    last = 0
    for i, ch in enumerate(s):
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth = max(0, depth - 1)
        elif depth == 0 and ch in ">+~ ":
            last = i + 1
    return s[last:].strip()


def _parse_compound(selector: str) -> _CompoundSelector | None:
    """Parse ``tag#id.class[attr=value]`` into its parts, or ``None`` if invalid."""
    sel = selector.strip()
    if not sel:
        return None
    tag: str | None = None
    element_id: str | None = None
    classes: list[str] = []
    attrs: list[tuple[str, str | None]] = []
    i, n = 0, len(sel)
    if sel.startswith("*"):
        i = 1
    else:
        match = re.match(r"[a-zA-Z][\w-]*", sel)
        if match:
            tag = match.group(0).lower()
            i = match.end()
    while i < n:
        ch = sel[i]
        if ch == "#":
            match = re.match(r"[\w-]+", sel[i + 1:])
            if not match:
                return None
            element_id = match.group(0)
            i += 1 + match.end()
        elif ch == ".":
            match = re.match(r"[\w-]+", sel[i + 1:])
            if not match:
                return None
            classes.append(match.group(0))
            i += 1 + match.end()
        elif ch == "[":
            close = sel.find("]", i)
            if close == -1:
                return None
            inner = sel[i + 1:close].strip()
            attr = re.match(r"([\w-]+)\s*(?:([~|^$*]?=)\s*(.*))?$", inner, re.S)
            if not attr:
                return None
            name = attr.group(1).lower()
            value = attr.group(3).strip() if attr.group(2) is not None else None
            if value is not None and len(value) >= 2 and value[0] in "\"'" and value[-1] == value[0]:
                value = value[1:-1]
            attrs.append((name, value))
            i = close + 1
        else:
            return None
    return _CompoundSelector(tag=tag, element_id=element_id, classes=tuple(classes), attrs=tuple(attrs))


def _node_matches(node: _ParsedNode, compound: _CompoundSelector) -> bool:
    if compound.tag is not None and node.tag != compound.tag:
        return False
    if compound.element_id is not None and node.attrs.get("id") != compound.element_id:
        return False
    if compound.classes:
        node_classes = set(node.attrs.get("class", "").split())
        if not all(c in node_classes for c in compound.classes):
            return False
    for name, value in compound.attrs:
        if name not in node.attrs:
            return False
        if value is not None and node.attrs[name].casefold() != value.casefold():
            return False
    return True


def _find_target_node(nodes: list[_ParsedNode], selector: str | None) -> _ParsedNode | None:
    """Resolve a repair's target selector to exactly the intended element.

    Attribute predicates are honoured (``meta[name=viewport]`` must not collapse
    to "the first ``<meta>``"), which is what keeps the target subtree — and thus
    the unrelated-markup preservation oracle — correctly isolated.
    """
    if not selector:
        return None
    sel = selector.strip()
    if sel == "html":
        return next((n for n in nodes if n.tag == "html"), None)
    compound = _parse_compound(_last_compound(sel))
    if compound is None:
        return None
    return next((n for n in nodes if _node_matches(n, compound)), None)


def _subtree_ordinals(nodes: list[_ParsedNode], root_ordinal: int) -> set[int]:
    children: dict[int, list[int]] = {}
    for n in nodes:
        if n.parent_ordinal is not None:
            children.setdefault(n.parent_ordinal, []).append(n.ordinal)
    result = {root_ordinal}
    queue = [root_ordinal]
    while queue:
        cur = queue.pop()
        for ch in children.get(cur, []):
            if ch not in result:
                result.add(ch)
                queue.append(ch)
    return result


def _is_sandbox_meta(node: _ParsedNode) -> bool:
    """Is this a ``meta`` the sandbox itself injects/strips, not author markup?

    ``sanitize_document`` prepends a ``<meta charset>`` and a CSP ``meta`` to
    every document and removes author ``http-equiv=refresh`` metas, so those are
    browser/sandbox normalisation rather than application-authored mutations.
    Every other ``meta`` is author content and must still be compared.
    """
    if node.tag != "meta":
        return False
    if "charset" in node.attrs:
        return True
    return node.attrs.get("http-equiv", "").strip().casefold() in {
        "content-security-policy",
        "refresh",
    }


def _outside_subtree_signature(nodes: list[_ParsedNode], target_ordinal: int) -> list[tuple]:
    """Signature of every element outside the target subtree, in document order.

    Sandbox-injected metas are dropped so browser normalisation cannot create a
    false preservation failure, while genuine author ``meta`` changes outside the
    target still surface as a mismatch.
    """
    subtree = _subtree_ordinals(nodes, target_ordinal)
    return [
        (n.tag, n.attrs.get("id", ""), n.attrs, n.text)
        for n in nodes
        if n.ordinal not in subtree and not _is_sandbox_meta(n)
    ]


def unrelated_markup_preserved(before_html: str, after_html: str, selector: str | None) -> bool | None:
    """True when every element outside the target subtree is identical.

    Single authoritative preservation oracle: shares ``_collect_dom`` /
    ``_find_target_node`` / ``_subtree_ordinals`` with ``verify_semantic_repair``
    so the semantic engine, the benchmark runner and the repeatability checks
    all agree by construction. Returns ``None`` (unknown, never assumed) when the
    target element cannot be located in either document.
    """
    before_nodes = _collect_dom(sanitize_document(before_html))
    after_nodes = _collect_dom(sanitize_document(after_html))
    b_target = _find_target_node(before_nodes, selector)
    a_target = _find_target_node(after_nodes, selector)
    if b_target is None or a_target is None:
        return None
    return _outside_subtree_signature(before_nodes, b_target.ordinal) == _outside_subtree_signature(
        after_nodes, a_target.ordinal
    )


_TEXT_LIMIT = 160


def _node_paths(nodes: list[_ParsedNode]) -> dict[int, str]:
    """A stable location string per node, e.g. ``/html[0]/body[0]/button[1]``.

    Paths are built from ordered ancestors plus a same-tag sibling index, so a
    node keeps its identity across the two documents unless it was genuinely
    added, removed or retagged.
    """
    groups: dict[int | None, dict[str, list[_ParsedNode]]] = {}
    for node in nodes:
        groups.setdefault(node.parent_ordinal, {}).setdefault(node.tag, []).append(node)
    index: dict[int, int] = {}
    for by_tag in groups.values():
        for members in by_tag.values():
            for position, member in enumerate(sorted(members, key=lambda n: n.ordinal)):
                index[member.ordinal] = position
    by_ordinal = {node.ordinal: node for node in nodes}
    paths: dict[int, str] = {}
    for node in nodes:
        parts: list[str] = []
        current: _ParsedNode | None = node
        while current is not None:
            parts.append(f"{current.tag}[{index.get(current.ordinal, 0)}]")
            current = by_ordinal.get(current.parent_ordinal) if current.parent_ordinal is not None else None
        paths[node.ordinal] = "/" + "/".join(reversed(parts))
    return paths


def _added_read(node: _ParsedNode, path: str) -> dict[str, Any]:
    return {
        "path": path,
        "tag": node.tag,
        "attributes": [],
        "text_before": "",
        "text_after": node.text[:_TEXT_LIMIT],
    }


def _removed_read(node: _ParsedNode, path: str) -> dict[str, Any]:
    return {
        "path": path,
        "tag": node.tag,
        "attributes": [],
        "text_before": node.text[:_TEXT_LIMIT],
        "text_after": "",
    }


def dom_diff(before_html: str, after_html: str, *, limit: int = 60) -> dict[str, Any]:
    """The exact structural difference between two rendered documents.

    This makes the preview auditable even when a patch cannot change the rendered
    pixels — for example an ``html-has-lang`` repair that only sets ``lang`` on the
    root element. Sandbox-injected metas are dropped so browser normalisation is
    never reported as an author change.
    """
    before_nodes = [n for n in _collect_dom(sanitize_document(before_html)) if not _is_sandbox_meta(n)]
    after_nodes = [n for n in _collect_dom(sanitize_document(after_html)) if not _is_sandbox_meta(n)]
    before_paths = _node_paths(before_nodes)
    after_paths = _node_paths(after_nodes)
    before_by_path = {before_paths[n.ordinal]: n for n in before_nodes}
    after_by_path = {after_paths[n.ordinal]: n for n in after_nodes}

    changed: list[dict[str, Any]] = []
    added: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []

    for path, node in after_by_path.items():
        prior = before_by_path.get(path)
        if prior is None:
            added.append(_added_read(node, path))
            continue
        attributes = [
            {"name": name, "before": prior.attrs.get(name), "after": node.attrs.get(name)}
            for name in sorted(set(prior.attrs) | set(node.attrs))
            if prior.attrs.get(name) != node.attrs.get(name)
        ]
        if attributes or prior.text != node.text:
            changed.append(
                {
                    "path": path,
                    "tag": node.tag,
                    "attributes": attributes,
                    "text_before": prior.text[:_TEXT_LIMIT],
                    "text_after": node.text[:_TEXT_LIMIT],
                }
            )
    for path, node in before_by_path.items():
        if path not in after_by_path:
            removed.append(_removed_read(node, path))

    changed.sort(key=lambda item: item["path"])
    added.sort(key=lambda item: item["path"])
    removed.sort(key=lambda item: item["path"])
    total = len(changed) + len(added) + len(removed)
    return {
        "changed_nodes": changed[:limit],
        "added_nodes": added[:limit],
        "removed_nodes": removed[:limit],
        "total_changes": total,
        "truncated": total > limit,
    }


def _resolve_idrefs(nodes_by_id: dict[str, _ParsedNode], raw_ids: str) -> tuple[list[str], list[str]]:
    missing: list[str] = []
    texts: list[str] = []
    for ref in raw_ids.split():
        if ref in nodes_by_id:
            txt = nodes_by_id[ref].text
            if txt:
                texts.append(txt)
        else:
            missing.append(ref)
    return texts, missing


def _accessible_name(node: _ParsedNode, nodes: list[_ParsedNode], nodes_by_id: dict[str, _ParsedNode]) -> tuple[str, list[str]]:
    issues: list[str] = []
    if "aria-labelledby" in node.attrs:
        texts, missing = _resolve_idrefs(nodes_by_id, node.attrs["aria-labelledby"])
        if missing:
            issues.append(f"broken_aria_labelledby:{','.join(missing)}")
        if texts:
            return " ".join(texts), issues
    if "aria-label" in node.attrs:
        lbl = " ".join(node.attrs["aria-label"].split())
        if lbl:
            return lbl, issues
    if node.tag == "img":
        if "alt" in node.attrs:
            return " ".join(node.attrs["alt"].split()), issues
        return "", issues
    node_id = node.attrs.get("id")
    if node_id:
        for other in nodes:
            if other.tag == "label" and other.attrs.get("for") == node_id and other.text:
                return other.text, issues
    if node.text:
        return node.text, issues
    if "title" in node.attrs and node.attrs["title"].strip():
        return " ".join(node.attrs["title"].split()), issues
    return "", issues


@dataclass(frozen=True, slots=True)
class SemanticVerificationResult:
    outcome: SemanticOutcome
    checks: dict[str, bool] = field(default_factory=dict)
    reasons: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    preservation_ok: bool = True
    broken_references: tuple[str, ...] = ()
    keyboard_issues: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "outcome": self.outcome,
            "checks": dict(self.checks),
            "reasons": list(self.reasons),
            "warnings": list(self.warnings),
            "preservation_ok": self.preservation_ok,
            "broken_references": list(self.broken_references),
            "keyboard_issues": list(self.keyboard_issues),
        }


def verify_semantic_repair(
    *,
    before_html: str,
    after_html: str,
    rule_id: str,
    target_selector: str | None,
    patch_kind: str,
    axe_before_nodes: int,
    axe_after_nodes: int,
    new_violations: int,
) -> SemanticVerificationResult:
    """Perform independent deterministic semantic, name, widget, and preservation checks."""
    clean_before = sanitize_document(before_html)
    clean_after = sanitize_document(after_html)
    before_nodes = _collect_dom(clean_before)
    after_nodes = _collect_dom(clean_after)

    before_by_id = {n.attrs["id"]: n for n in before_nodes if n.attrs.get("id")}
    after_by_id = {n.attrs["id"]: n for n in after_nodes if n.attrs.get("id")}

    reasons: list[str] = []
    warnings: list[str] = []
    broken_refs: list[str] = []
    keyboard_issues: list[str] = []
    target_modified = False
    viewport_ok = True
    if rule_id == "meta-viewport":
        b_meta = [n for n in before_nodes if n.tag == "meta" and n.attrs.get("name", "").casefold() == "viewport"]
        a_meta = [n for n in after_nodes if n.tag == "meta" and n.attrs.get("name", "").casefold() == "viewport"]
        if len(b_meta) != 1 or len(a_meta) != 1:
            viewport_ok = False
            reasons.append("Viewport target is missing or ambiguous after repair.")
        else:
            if b_meta[0].attrs == a_meta[0].attrs:
                viewport_ok = False
                reasons.append("Viewport target was not modified by the patch.")
            else:
                target_modified = True
            directives = [x.strip() for x in re.split(r"[,;]", a_meta[0].attrs.get("content", "")) if x.strip()]
            parsed: list[tuple[str, str]] = []
            for directive in directives:
                match = re.fullmatch(r"([a-z][a-z0-9_-]*)\s*=\s*([^\s,;]+)", directive, re.I)
                if not match:
                    viewport_ok = False
                    break
                parsed.append((match.group(1).casefold(), match.group(2)))
            if any(k == "user-scalable" and v.casefold() in {"no", "0"} for k, v in parsed):
                viewport_ok = False
            for key, value in parsed:
                if key == "maximum-scale":
                    try:
                        viewport_ok = viewport_ok and float(value) >= 2
                    except ValueError:
                        viewport_ok = False
            def normalized_viewport(raw: str) -> list[tuple[str, str]] | None:
                result: list[tuple[str, str]] = []
                for item in re.split(r"[,;]", raw):
                    if not item.strip():
                        continue
                    match = re.fullmatch(r"\s*([a-z][a-z0-9_-]*)\s*=\s*([^\s,;]+)\s*", item, re.I)
                    if not match:
                        return None
                    key, value = match.group(1).casefold(), match.group(2)
                    if key not in {"user-scalable", "maximum-scale"}:
                        result.append((key, value.casefold()))
                return result
            if normalized_viewport(b_meta[0].attrs.get("content", "")) != normalized_viewport(a_meta[0].attrs.get("content", "")):
                viewport_ok = False
                reasons.append("Original responsive viewport directives were not preserved.")
            # HTML serialization in Chromium may add a charset declaration even
            # when the captured document omitted one. It is sandbox/browser
            # normalization, not an application-authored meta mutation.
            before_other = [(n.tag, n.attrs) for n in before_nodes if n.tag == "meta" and n.ordinal != b_meta[0].ordinal and "charset" not in n.attrs]
            after_other = [(n.tag, n.attrs) for n in after_nodes if n.tag == "meta" and n.ordinal != a_meta[0].ordinal and "charset" not in n.attrs]
            if before_other != after_other:
                viewport_ok = False
                reasons.append("Unrelated meta elements were modified.")
            before_page = [(n.tag, n.attrs, n.text) for n in before_nodes if n.ordinal != b_meta[0].ordinal and not (n.tag == "meta" and "charset" in n.attrs)]
            after_page = [(n.tag, n.attrs, n.text) for n in after_nodes if n.ordinal != a_meta[0].ordinal and not (n.tag == "meta" and "charset" in n.attrs)]
            if before_page != after_page:
                viewport_ok = False
                reasons.append("Unrelated page content or elements were modified.")
            if viewport_ok:
                target_modified = True
            if not viewport_ok:
                reasons.append("Viewport zoom restrictions remain or the declaration is malformed.")

    # 1. Check broken IDs / ARIA references in after_html that were valid before
    for n in after_nodes:
        for attr in _IDREF_ATTRS:
            if attr in n.attrs and n.attrs[attr].strip():
                for ref in n.attrs[attr].split():
                    if ref not in after_by_id:
                        broken_refs.append(f"{n.tag}[{attr}={ref}]")

    # 2. Check unrelated DOM preservation & accidental visible text removal
    b_target = _find_target_node(before_nodes, target_selector)
    a_target = _find_target_node(after_nodes, target_selector)
    if rule_id != "meta-viewport":
        target_modified = True
    if patch_kind == "css":
        b_styles = [n.text for n in before_nodes if n.tag == "style"]
        a_styles = [n.text for n in after_nodes if n.tag == "style"]
        target_modified = b_styles != a_styles
    elif b_target is not None and a_target is not None:
        b_sub_ord = _subtree_ordinals(before_nodes, b_target.ordinal)
        a_sub_ord = _subtree_ordinals(after_nodes, a_target.ordinal)
        b_sub_sig = [(n.tag, n.attrs, n.text) for n in before_nodes if n.ordinal in b_sub_ord]
        a_sub_sig = [(n.tag, n.attrs, n.text) for n in after_nodes if n.ordinal in a_sub_ord]
        target_modified = b_sub_sig != a_sub_sig

    preservation_ok = True
    if patch_kind != "css" and b_target is not None and a_target is not None:
        b_sub = _subtree_ordinals(before_nodes, b_target.ordinal)
        a_sub = _subtree_ordinals(after_nodes, a_target.ordinal)
        # Same shared oracle the benchmark runner and repeatability checks use.
        if _outside_subtree_signature(before_nodes, b_target.ordinal) != _outside_subtree_signature(
            after_nodes, a_target.ordinal
        ):
            preservation_ok = False
            reasons.append("Unrelated DOM elements outside the target subtree were modified.")

        # Ensure target subtree didn't lose visible text accidentally
        if b_target.text and not a_target.text and rule_id not in {"empty-heading"}:
            preservation_ok = False
            reasons.append("Target element lost its visible text content.")

        # For non-container rules, ensure sibling/descendant count didn't change unexpectedly
        if rule_id != "aria-required-children" and len(b_sub) != len(a_sub):
            # Allow wrapping label or attribute changes, flag unexpected element loss
            if len(a_sub) < len(b_sub):
                preservation_ok = False
                reasons.append("Target subtree lost child elements during repair.")

    # 3. Accessible-name verification
    name_ok = True
    if a_target is not None and rule_id in {
        "button-name",
        "link-name",
        "input-button-name",
        "label",
        "select-name",
        "label-content-name-mismatch",
        "aria-dialog-name",
    }:
        name, ref_issues = _accessible_name(a_target, after_nodes, after_by_id)
        broken_refs.extend(ref_issues)
        lowered = name.strip().lower()
        if not lowered:
            name_ok = False
            reasons.append("Target still has an empty accessible name after repair.")
        elif lowered in _EXTRA_GENERIC_NAMES:
            name_ok = False
            reasons.append(f"Accessible name '{name}' is generic and non-descriptive.")
        elif a_target.text and "aria-label" in a_target.attrs:
            vis_low = " ".join(a_target.text.split()).lower()
            if vis_low and vis_low not in lowered:
                name_ok = False
                reasons.append("Accessible name does not contain the element's visible text (WCAG 2.5.3).")

        # Check aria-describedby references if present
        if "aria-describedby" in a_target.attrs:
            _, missing_desc = _resolve_idrefs(after_by_id, a_target.attrs["aria-describedby"])
            if missing_desc:
                broken_refs.extend(f"aria-describedby={m}" for m in missing_desc)

    # 4. Interactive widget & keyboard operability verification
    widget_ok = True
    manual_review_needed = False
    if a_target is not None:
        role = (a_target.attrs.get("role") or "").strip().lower()
        tabindex_raw = a_target.attrs.get("tabindex", "").strip()
        if tabindex_raw.isdigit() and int(tabindex_raw) > 0:
            keyboard_issues.append(f"Positive tabindex='{tabindex_raw}' disrupts natural focus order.")
            widget_ok = False

        # Non-native element with interactive widget role must be keyboard-focusable
        if role in _WIDGET_ROLES and a_target.tag not in _NATIVE_FOCUSABLE:
            if tabindex_raw not in {"0", "-1"}:
                keyboard_issues.append(f"<{a_target.tag} role='{role}'> lacks tabindex='0' for keyboard operability.")
                manual_review_needed = True

        # Dialog must have focusable control and valid name
        if role in {"dialog", "alertdialog"}:
            sub = _subtree_ordinals(after_nodes, a_target.ordinal)
            has_focusable = any(
                (n.tag in _NATIVE_FOCUSABLE or n.attrs.get("tabindex") in {"0", "-1"})
                for n in after_nodes
                if n.ordinal in sub and n.ordinal != a_target.ordinal
            )
            if not has_focusable:
                keyboard_issues.append("Dialog contains no focusable descendant control.")
                manual_review_needed = True

        # Tablist children must have role='tab'
        if role == "tablist" or rule_id == "aria-required-children":
            direct_children = [n for n in after_nodes if n.parent_ordinal == a_target.ordinal]
            if direct_children and not all(c.attrs.get("role") == "tab" for c in direct_children):
                widget_ok = False
                reasons.append("Tablist still contains direct children without role='tab'.")

    # Check if any newly introduced positive tabindex or hidden-focus appeared anywhere
    for n in after_nodes:
        ti = n.attrs.get("tabindex", "").strip()
        if ti.isdigit() and int(ti) > 0 and n.attrs.get("id") not in before_by_id:
            keyboard_issues.append(f"New positive tabindex='{ti}' introduced.")
            widget_ok = False

    if broken_refs:
        reasons.append(f"Broken ARIA/label references detected: {', '.join(dict.fromkeys(broken_refs))}.")

    # 5. Determine authoritative SemanticOutcome
    if rule_id == "meta-viewport" and viewport_ok:
        target_modified = True
    axe_resolved = axe_before_nodes > 0 and axe_after_nodes == 0 and new_violations == 0
    # A VERIFIED outcome requires the repaired target to be independently
    # locatable. When a target selector was supplied but resolves to no element
    # in either document (missing/malformed/ambiguous target), the modification
    # cannot be confirmed: report the honest uncertainty as PARTIALLY_VERIFIED
    # instead of promoting an unverifiable repair to VERIFIED.
    target_confirmed = (
        patch_kind == "css"
        or rule_id == "meta-viewport"
        or not target_selector
        or (b_target is not None and a_target is not None)
    )
    if axe_before_nodes == 0:
        outcome: SemanticOutcome = "MANUAL_REVIEW"
        reasons.append("Original violation could not be reproduced in the sandbox.")
    elif not preservation_ok or not name_ok or not widget_ok or not viewport_ok or broken_refs or new_violations > 0 or axe_after_nodes >= axe_before_nodes:
        if axe_after_nodes < axe_before_nodes and new_violations == 0 and preservation_ok and not broken_refs and name_ok and widget_ok and viewport_ok:
            outcome = "PARTIALLY_VERIFIED"
        else:
            outcome = "FAILED"
    elif manual_review_needed:
        outcome = "MANUAL_REVIEW"
    elif axe_resolved and target_modified and target_confirmed:
        outcome = "VERIFIED"
    elif axe_resolved and target_modified and not target_confirmed:
        outcome = "PARTIALLY_VERIFIED"
        warnings.append("Target selector did not resolve; the repair could not be independently confirmed.")
    elif axe_resolved:
        outcome = "PARTIALLY_VERIFIED"
        warnings.append("Axe finding disappeared, but target DOM modification could not be confirmed.")
    else:
        outcome = "PARTIALLY_VERIFIED"

    return SemanticVerificationResult(
        outcome=outcome,
        checks={
            "axe_resolved": axe_resolved,
            "target_modified": target_modified,
            "preservation_ok": preservation_ok,
            "accessible_name_ok": name_ok,
            "widget_and_keyboard_ok": widget_ok and not keyboard_issues,
            "references_valid": not broken_refs,
            "zero_new_violations": new_violations == 0,
            "viewport_semantics_ok": viewport_ok,
        },
        reasons=tuple(dict.fromkeys(reasons)),
        warnings=tuple(dict.fromkeys(warnings)),
        preservation_ok=preservation_ok,
        broken_references=tuple(dict.fromkeys(broken_refs)),
        keyboard_issues=tuple(dict.fromkeys(keyboard_issues)),
    )


__all__ = ["SemanticOutcome", "SemanticVerificationResult", "dom_diff", "unrelated_markup_preserved", "verify_semantic_repair"]
