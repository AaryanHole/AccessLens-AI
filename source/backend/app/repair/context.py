"""Read-only enriched repair context built from captured DOM evidence only.

This module enriches the context a repair strategy may use without changing the
public RepairRequest or RepairDraft contracts. It is built from the captured
markup and, when present, the captured stylesheets. It never invents content,
never guesses user intent, and never mutates the page or the document.

The enriched context is a deterministic, structured view of one target element
and its nearby relationships. Where a fact is not present in the captured
evidence, it is recorded as absent instead of being guessed.

Design notes:
- Parent chain is bounded (default 3) so the context stays reviewable.
- CSS is extracted from captured stylesheets only. No network is reached.
- Accessible-name inputs are derived from the element and its locally resolvable
  relationships only.
- Nearby form and interaction relationships are observed from the same captured
  document.
"""

from __future__ import annotations

import html as html_lib
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any

from app.scanner.node_context import (
    ElementContext,
    VOID_ELEMENTS,
    complete_markup,
    document_root_tag,
    iter_tags,
    locate_in_document,
    parse_element,
    visible_text,
)

#: Maximum depth of the parent chain returned for a target element.
PARENT_CHAIN_DEPTH = 3
#: Maximum number of direct children returned for the target element.
MAX_CHILDREN = 12
#: Maximum number of siblings returned in each direction.
MAX_SIBLINGS = 6
#: Maximum number of CSS rules returned per target.
MAX_CSS_RULES = 24


@dataclass(frozen=True, slots=True)
class ParsedAria:
    """ARIA attributes on the target element, parsed from the captured markup.

    Only attributes present in the captured element are returned. Values are the
    exact captured strings and are never resolved, inferred, or guessed.
    """

    attributes: tuple[tuple[str, str | None], ...]
    role: str | None
    aria_label: str | None
    aria_labelledby: str | None
    aria_describedby: str | None
    aria_hidden: str | None
    aria_disabled: str | None
    aria_required: str | None
    aria_selected: str | None
    aria_checked: str | None
    aria_current: str | None
    aria_expanded: str | None
    aria_controls: str | None
    aria_owns: str | None
    aria_flowto: str | None
    aria_posinset: str | None
    aria_setsize: str | None
    aria_atomic: str | None
    aria_live: str | None
    aria_relevant: str | None = None


@dataclass(frozen=True, slots=True)
class NameInputs:
    """Inputs to accessible-name computation, from the captured evidence only.

    These are the facts a repair strategy may use when it must reason about the
    element's accessible name. They are not a computed name: the computation
    itself is left to the browser or to a later verification step when it can be
    performed deterministically.
    """

    tag: str
    role: str | None
    aria_label: str | None
    aria_labelledby: str | None
    labelledby_targets: tuple[str, ...]
    title: str | None
    placeholder: str | None
    alt: str | None
    value: str | None
    button_type: str | None
    visible_text: str
    associated_label_text: str | None
    associated_legend_text: str | None
    parent_label_text: str | None
    input_id: str | None
    input_name: str | None
    input_type: str | None


@dataclass(frozen=True, slots=True)
class CssRule:
    """One CSS rule that may apply to the target, from captured stylesheets only."""

    selector: str
    declarations: str
    source_index: int


@dataclass(frozen=True, slots=True)
class NearbyForm:
    """Nearby form structure observed around the target in the captured document."""

    form_element: str | None
    form_action: str | None
    fieldset_element: str | None
    legend_text: str | None
    associated_label_element: str | None
    associated_label_text: str | None
    label_for: str | None
    input_name: str | None
    input_id: str | None
    input_type: str | None
    select_name: str | None
    select_id: str | None


@dataclass(frozen=True, slots=True)
class NearbyInteraction:
    """Nearby interactive relationships observed around the target."""

    parent_tag: str | None
    is_inside_dialog: bool
    dialog_role: str | None
    dialog_labelledby: str | None
    focusable_siblings_before: tuple[str, ...]
    focusable_siblings_after: tuple[str, ...]
    buttons_nearby: tuple[str, ...]
    tabindex_on_target: str | None
    is_target_focusable: bool


@dataclass(frozen=True, slots=True)
class EnrichedTarget:
    """The target element, in focused form for repair reasoning."""

    tag: str
    start_tag: str
    outer_html: str
    attributes: tuple[tuple[str, str | None], ...]
    aria: ParsedAria
    name_inputs: NameInputs
    css_rules: tuple[CssRule, ...]
    nearby_form: NearbyForm
    nearby_interaction: NearbyInteraction
    complete: bool

    def attribute(self, name: str) -> str | None:
        """Return the value of the named attribute, or None if not present."""
        name_lower = name.lower()
        for attr_name, attr_value in self.attributes:
            if attr_name.lower() == name_lower:
                return attr_value
        return None


@dataclass(frozen=True, slots=True)
class EnrichedContext:
    """Read-only enriched context for one repair target.

    Built from captured DOM evidence only. Does not change the public provider
    contracts.
    """

    document: str
    target: EnrichedTarget
    parent_chain: tuple[ElementContext, ...]
    direct_children: tuple[str, ...]
    siblings_before: tuple[str, ...]
    siblings_after: tuple[str, ...]
    nearby_interaction: NearbyInteraction
    root_tag: str | None
    stylesheets: tuple[str, ...]
    css_rules: tuple[CssRule, ...]
    node_summaries: tuple[dict[str, object], ...] = ()
    multi_node_conflicts: tuple[str, ...] = ()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

_ARIA_ATTRIBUTE_NAMES = frozenset(
    {
        "aria-label",
        "aria-labelledby",
        "aria-describedby",
        "aria-hidden",
        "aria-disabled",
        "aria-required",
        "aria-selected",
        "aria-checked",
        "aria-current",
        "aria-expanded",
        "aria-controls",
        "aria-owns",
        "aria-flowto",
        "aria-posinset",
        "aria-setsize",
        "aria-atomic",
        "aria-live",
        "aria-relevant",
        "role",
    }
)


def _parse_aria(element: ElementContext) -> ParsedAria:
    attrs = tuple((name, value) for name, value in element.attributes if name.lower() in _ARIA_ATTRIBUTE_NAMES)
    by_name: dict[str, str | None] = {}
    for name, value in element.attributes:
        by_name[name.lower()] = value

    def _get(name: str) -> str | None:
        return by_name.get(name)

    return ParsedAria(
        attributes=attrs,
        role=_get("role"),
        aria_label=_get("aria-label"),
        aria_labelledby=_get("aria-labelledby"),
        aria_describedby=_get("aria-describedby"),
        aria_hidden=_get("aria-hidden"),
        aria_disabled=_get("aria-disabled"),
        aria_required=_get("aria-required"),
        aria_selected=_get("aria-selected"),
        aria_checked=_get("aria-checked"),
        aria_current=_get("aria-current"),
        aria_expanded=_get("aria-expanded"),
        aria_controls=_get("aria-controls"),
        aria_owns=_get("aria-owns"),
        aria_flowto=_get("aria-flowto"),
        aria_posinset=_get("aria-posinset"),
        aria_setsize=_get("aria-setsize"),
        aria_atomic=_get("aria-atomic"),
        aria_live=_get("aria-live"),
        aria_relevant=_get("aria-relevant"),
    )


def _name_inputs(element: ElementContext, document: str) -> NameInputs:
    tag = element.tag
    aria = _parse_aria(element)
    labelledby_targets: list[str] = []
    if aria.aria_labelledby:
        ids = re.split(r"\s+", (aria.aria_labelledby or "").strip())
        for ref_id in ids:
            if ref_id:
                target = _element_by_id(document, ref_id)
                if target is not None:
                    labelledby_targets.append(visible_text(target))
                else:
                    labelledby_targets.append(ref_id)

    title = element.attribute("title")
    placeholder = element.attribute("placeholder")
    alt = element.attribute("alt")
    value = element.attribute("value")
    button_type = element.attribute("type")
    input_type = element.attribute("type")

    visible = visible_text(element.inner_html)

    associated_label_text: str | None = None
    associated_label_element: str | None = None
    label_for: str | None = None

    control_id = element.attribute("id")
    control_name = element.attribute("name")

    if tag in {"input", "select", "textarea"}:
        if control_id:
            label = _label_for_id(document, control_id)
            if label is not None:
                associated_label_element = label.start_tag
                associated_label_text = visible_text(label.inner_html) or _visible_label_fallback(label)
        if not associated_label_text:
            wrapper = _closest_label_ancestor(document, element)
            if wrapper is not None:
                associated_label_text = visible_text(wrapper.inner_html) or _visible_label_fallback(wrapper)

    associated_legend_text: str | None = None
    if tag in {"input", "select", "textarea"} and control_id:
        legend = _legend_for_fieldset_containing(document, control_id)
        if legend is not None:
            associated_legend_text = visible_text(legend.inner_html) or visible_text(legend.outer_html)

    parent_label_text: str | None = None
    if tag in {"input", "select", "textarea"}:
        parent = _closest_nonzero_text_ancestor(document, element)
        if parent is not None:
            parent_label_text = visible_text(parent.inner_html)

    return NameInputs(
        tag=tag,
        role=aria.role,
        aria_label=aria.aria_label,
        aria_labelledby=aria.aria_labelledby,
        labelledby_targets=tuple(labelledby_targets),
        title=title,
        placeholder=placeholder,
        alt=alt,
        value=value,
        button_type=button_type,
        visible_text=visible,
        associated_label_text=associated_label_text,
        associated_legend_text=associated_legend_text,
        parent_label_text=parent_label_text,
        input_id=control_id,
        input_name=control_name,
        input_type=input_type,
    )


def _closest_nonzero_text_ancestor(document: str, element: ElementContext) -> ElementContext | None:
    """Walk up the element tree to find the nearest ancestor with non-empty visible text."""
    for parent in _parent_chain(document, element, depth=PARENT_CHAIN_DEPTH):
        if visible_text(parent.inner_html).strip():
            return parent
    return None


def _label_for_id(document: str, control_id: str) -> ElementContext | None:
    for label in _all_elements(document):
        if label.attribute("for") and (label.attribute("for") or "").lower() == control_id.lower():
            return label
    return None


def _visible_label_fallback(label: ElementContext) -> str:
    return visible_text(label.inner_html) or visible_text(label.outer_html)


def _legend_for_fieldset_containing(document: str, control_id: str) -> ElementContext | None:
    """Find the legend inside the fieldset that contains the element with control_id."""
    elements = _all_elements(document)
    target_element = None
    for el in elements:
        if el.tag in ("input", "select", "textarea"):
            if (el.attribute("id") or "").lower() == control_id.lower():
                target_element = el
                break
            if (el.attribute("name") or "").lower() == control_id.lower():
                target_element = el
                break
    if target_element is None:
        return None
    target_outer = target_element.outer_html
    for fs in elements:
        if fs.tag != "fieldset":
            continue
        if target_outer not in fs.outer_html:
            continue
        legend = _first_child_of_tag(fs, "legend")
        if legend is not None:
            return legend
    return None


def _closest_label_ancestor(document: str, element: ElementContext) -> ElementContext | None:
    for parent in _parent_chain(document, element, depth=PARENT_CHAIN_DEPTH):
        if parent.tag == "label":
            return parent
    return None


def _first_child_of_tag(element: ElementContext, tag: str) -> ElementContext | None:
    if not element.complete:
        return None
    close_tag = f"</{tag}>"
    stack = _parse_child_stack(element.inner_html, parent_end_tag=close_tag)
    for child in stack:
        if child.tag == tag:
            return child
    return None


def _parse_child_stack(inner_html: str, parent_end_tag: str | None = None) -> list[ElementContext]:
    """Return top-level child elements from inner HTML, in document order.

    Stops when it reaches the parent's closing tag, if given.
    """
    children: list[ElementContext] = []
    tokens = iter_tags(inner_html)
    i = 0
    stop_tag = parent_end_tag.lower() if parent_end_tag else None
    while i < len(tokens):
        token = tokens[i]
        if token.closing and stop_tag and token.text.lower().startswith(stop_tag):
            break
        if token.closing:
            i += 1
            continue
        if token.self_closing or token.tag in VOID_ELEMENTS:
            element = parse_element(token.text)
            if element is not None:
                children.append(element)
            i += 1
            continue
        closing = _find_matching_close(tokens, i)
        if closing is None:
            element = parse_element(token.text)
            if element is not None:
                children.append(element)
            i += 1
            continue
        full_markup = inner_html[token.start:tokens[closing].end]
        element = parse_element(full_markup)
        if element is not None:
            children.append(element)
        i = closing + 1
    return children


def _element_by_id(document: str, element_id: str) -> ElementContext | None:
    for element in _all_elements(document):
        if (element.attribute("id") or "").lower() == element_id.lower():
            return element
    return None


def _all_elements(document: str) -> list[ElementContext]:
    elements: list[ElementContext] = []
    tokens = iter_tags(document)
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token.closing:
            i += 1
            continue
        if token.self_closing or token.tag in VOID_ELEMENTS:
            element = parse_element(token.text)
            if element is not None:
                elements.append(element)
            i += 1
            continue
        end = _find_matching_close(tokens, i)
        if end is not None:
            full_markup = document[token.start:tokens[end].end]
        else:
            full_markup = token.text
        element = parse_element(full_markup)
        if element is not None:
            elements.append(element)
        i += 1
    return elements


def _parent_chain(document: str, element: ElementContext, depth: int) -> list[ElementContext]:
    """Return the bounded ancestor chain for an element that exists in the document."""
    if not element.complete:
        return []

    full = locate_in_document(document, element.outer_html)
    if full is None:
        return []

    tokens = iter_tags(document)
    opening_index = _find_opening_token(tokens, full)
    if opening_index is None:
        return []

    chain: list[ElementContext] = []
    depth_count = 0
    target_start = tokens[opening_index].start

    for i in range(len(tokens) - 1, -1, -1):
        token = tokens[i]
        if token.closing and token.tag not in VOID_ELEMENTS:
            if token.start < target_start:
                continue
            ancestor_opening_index = _find_previous_opening(tokens, i, token.tag)
            if ancestor_opening_index is None or ancestor_opening_index == opening_index:
                continue
            ancestor_markup = document[tokens[ancestor_opening_index].start:token.end]
            ancestor = parse_element(ancestor_markup)
            if ancestor is not None and ancestor.complete:
                chain.append(ancestor)
                depth_count += 1
                if depth_count >= depth:
                    break

    return list(reversed(chain))


def _find_previous_opening(tokens: list[TagToken], before_index: int, tag: str) -> int | None:
    """Find the most recent opening tag with the given tag name before before_index."""
    depth = 0
    for i in range(before_index - 1, -1, -1):
        token = tokens[i]
        if token.tag == tag:
            if token.closing:
                depth += 1
            elif not token.self_closing:
                if depth == 0:
                    return i
                depth -= 1
    return None


def _direct_children(element: ElementContext) -> tuple[str, ...]:
    if not element.complete:
        return ()
    children = _parse_child_stack(element.inner_html)
    return tuple(child.outer_html for child in children[:MAX_CHILDREN])


def _siblings(document: str, element: ElementContext) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return up to MAX_SIBLINGS siblings before and after the target."""
    if not element.complete:
        return (), ()

    full = locate_in_document(document, element.outer_html)
    if full is None:
        return (), ()

    tokens = iter_tags(document)
    opening_index = _find_opening_token(tokens, full)
    if opening_index is None:
        return (), ()

    before: list[str] = []
    after: list[str] = []
    seen_target = False
    for i, token in enumerate(tokens):
        if i == opening_index:
            seen_target = True
            continue
        if token.closing or token.self_closing:
            continue
        if seen_target:
            after.append(token.text)
        else:
            before.append(token.text)
        if len(before) >= MAX_SIBLINGS and len(after) >= MAX_SIBLINGS:
            break

    return tuple(before[:MAX_SIBLINGS]), tuple(after[:MAX_SIBLINGS])


def _nearby_form(document: str, element: ElementContext) -> NearbyForm:
    tag = element.tag
    form_element: str | None = None
    form_action: str | None = None
    fieldset_element: str | None = None
    legend_text: str | None = None
    associated_label_element: str | None = None
    associated_label_text: str | None = None
    label_for: str | None = None
    input_name: str | None = None
    input_id: str | None = None
    input_type: str | None = None
    select_name: str | None = None
    select_id: str | None = None

    if tag in {"input", "select", "textarea"}:
        input_name = element.attribute("name")
        input_id = element.attribute("id")
        input_type = element.attribute("type")
        if tag == "select":
            select_name = input_name
            select_id = input_id

        if input_id:
            label = _label_for_id(document, input_id)
            if label is not None:
                associated_label_element = label.start_tag
                associated_label_text = visible_text(label.inner_html) or _visible_label_fallback(label)
                label_for = label.attribute("for")

        if not associated_label_text:
            wrapper = _closest_label_ancestor(document, element)
            if wrapper is not None:
                associated_label_text = visible_text(wrapper.inner_html) or _visible_label_fallback(wrapper)

        if input_id:
            legend = _legend_for_fieldset_containing(document, input_id)
            if legend is not None:
                legend_text = visible_text(legend.inner_html) or visible_text(legend.outer_html)
                for fs in _all_elements(document):
                    if fs.tag == "fieldset" and legend.start_tag in fs.outer_html:
                        fieldset_element = fs.start_tag
                        break

        if not form_element:
            for parent in _parent_chain(document, element, depth=PARENT_CHAIN_DEPTH):
                if parent.tag == "form":
                    form_element = parent.start_tag
                    form_action = parent.attribute("action")
                    break

    return NearbyForm(
        form_element=form_element,
        form_action=form_action,
        fieldset_element=fieldset_element,
        legend_text=legend_text,
        associated_label_element=associated_label_element,
        associated_label_text=associated_label_text,
        label_for=label_for,
        input_name=input_name,
        input_id=input_id,
        input_type=input_type,
        select_name=select_name,
        select_id=select_id,
    )


def _nearby_interaction(document: str, element: ElementContext) -> NearbyInteraction:
    tag = element.tag
    tabindex_on_target = element.attribute("tabindex")
    is_target_focusable = _is_focusable(element)

    parent_tag: str | None = None
    is_inside_dialog = False
    dialog_role: str | None = None
    dialog_labelledby: str | None = None

    for parent in _parent_chain(document, element, depth=PARENT_CHAIN_DEPTH):
        parent_tag = parent.tag
        if parent.tag in {"dialog", "div"} and (parent.attribute("role") or "").lower() == "dialog":
            is_inside_dialog = True
            dialog_role = parent.attribute("role")
            dialog_labelledby = parent.attribute("aria-labelledby") or parent.attribute("aria-label")
            break

    if not is_inside_dialog and element.tag == "div" and (element.attribute("role") or "").lower() == "dialog":
        is_inside_dialog = True
        dialog_role = element.attribute("role")
        dialog_labelledby = element.attribute("aria-labelledby") or element.attribute("aria-label")
        parent_tag = None

    focusable_before: list[str] = []
    focusable_after: list[str] = []
    buttons_nearby: list[str] = []
    seen_target = False

    tokens = iter_tags(document)
    for i in range(len(tokens)):
        token = tokens[i]
        if token.closing or token.self_closing:
            continue
        if i == _opening_index_for_target(tokens, element):
            seen_target = True
            continue
        child = parse_element(token.text)
        if child is None:
            continue
        if not seen_target:
            if _is_focusable(child):
                focusable_before.append(child.start_tag)
        else:
            if _is_focusable(child):
                focusable_after.append(child.start_tag)
            if child.tag == "button" or (child.tag == "input" and (child.attribute("type") or "submit").lower() in {"button", "submit", "reset"}):
                buttons_nearby.append(child.start_tag)

    return NearbyInteraction(
        parent_tag=parent_tag,
        is_inside_dialog=is_inside_dialog,
        dialog_role=dialog_role,
        dialog_labelledby=dialog_labelledby,
        focusable_siblings_before=tuple(focusable_before[:MAX_SIBLINGS]),
        focusable_siblings_after=tuple(focusable_after[:MAX_SIBLINGS]),
        buttons_nearby=tuple(buttons_nearby[:MAX_SIBLINGS]),
        tabindex_on_target=tabindex_on_target,
        is_target_focusable=is_target_focusable,
    )


def _is_focusable(element: ElementContext) -> bool:
    if element.tag == "input":
        input_type = (element.attribute("type") or "text").lower()
        if input_type in {"hidden"}:
            return False
        return True
    if element.tag in {"select", "textarea"}:
        return True
    if element.tag == "button":
        return True
    if element.tag == "a" and element.attribute("href"):
        return True
    if element.attribute("tabindex") is not None:
        return True
    if (element.attribute("contenteditable") or "").strip().lower() in {"true", ""}:
        return True
    return False


def _opening_index_for_target(tokens: list[TagToken], element: ElementContext) -> int | None:
    target_start_tag = element.start_tag
    for i, token in enumerate(tokens):
        if not token.closing and not token.self_closing and token.text == target_start_tag:
            return i
    return None


def _find_opening_token(tokens: list[TagToken], full_markup: str) -> int | None:
    """Find the index of the opening token whose text matches the start of full_markup."""
    start_tag_end = full_markup.find(">")
    if start_tag_end == -1:
        return None
    start_tag = full_markup[: start_tag_end + 1]
    for i, token in enumerate(tokens):
        if not token.closing and not token.self_closing and token.text == start_tag:
            return i
    return None


def _find_matching_close(tokens: list[TagToken], open_index: int) -> int | None:
    """Find the index of the closing token that matches the opening token at open_index."""
    open_token = tokens[open_index]
    if open_token.self_closing or open_token.tag in VOID_ELEMENTS:
        return open_index
    depth = 0
    for i in range(open_index + 1, len(tokens)):
        token = tokens[i]
        if token.tag != open_token.tag:
            continue
        if token.closing:
            if depth == 0:
                return i
            depth -= 1
        elif not token.closing and not token.self_closing:
            depth += 1
    return None


def _css_rules_for_target(target: EnrichedTarget, document: str) -> tuple[CssRule, ...]:
    """Extract CSS rules that may apply to the target, from inline styles and stylesheets."""
    rules: list[CssRule] = []
    target_selectors = _target_css_selectors(target)

    inline = _inline_style_declarations(target)
    if inline:
        rules.append(CssRule(selector=target.tag, declarations=inline, source_index=-1))

    for selector, declarations in _extract_css_rules_from_document(document):
        for candidate in target_selectors:
            if _selector_matches(candidate, selector):
                rules.append(CssRule(selector=selector, declarations=declarations, source_index=0))
                break
    return tuple(rules[:MAX_CSS_RULES])


def _target_css_selectors(target: EnrichedTarget) -> list[str]:
    """Return candidate CSS selectors that could match the target element."""
    candidates: list[str] = [target.tag]
    for name, value in target.attributes:
        if name.lower() == "id" and value:
            candidates.insert(0, f"#{value}")
            break
    for name, value in target.attributes:
        if name.lower() == "class" and value:
            for part in re.split(r"\s+", value.strip()):
                if part:
                    candidates.append(f".{part}")
            break
    return candidates


def _inline_style_declarations(element: ElementContext | EnrichedTarget) -> str:
    """Return the declarations from the element's inline style attribute."""
    if isinstance(element, EnrichedTarget):
        for name, value in element.attributes:
            if name.lower() == "style" and value:
                return value.strip()
        return ""
    style = element.attribute("style")
    if not style:
        return ""
    return style.strip()


def _extract_css_rules_from_document(document: str) -> list[tuple[str, str]]:
    """Extract CSS rules from <style> elements in the document."""
    rules: list[tuple[str, str]] = []
    for match in re.finditer(r"<style\b[^>]*>(.*?)</style>", document, re.IGNORECASE | re.DOTALL):
        style_content = match.group(1)
        for rule_match in re.finditer(r"([^{]+){([^}]*)}", style_content, re.DOTALL):
            selector = rule_match.group(1).strip()
            declarations = rule_match.group(2).strip()
            if selector and declarations:
                rules.append((selector, declarations))
    return rules


def _selector_matches(target_selector: str, rule_selector: str) -> bool:
    """Simple check whether a rule selector could match the target candidate."""
    rule = rule_selector.strip()
    if rule == target_selector:
        return True
    if rule.startswith("#") and target_selector.startswith("#") and rule[1:] == target_selector[1:]:
        return True
    if rule.startswith(".") and target_selector.startswith(".") and rule[1:] == target_selector[1:]:
        return True
    return False


# ---------------------------------------------------------------------------
# build_enriched_context — main entry point
# ---------------------------------------------------------------------------


def build_enriched_context(
    document: str,
    snippet: str,
    *,
    stylesheets: tuple[str, ...] = (),
) -> EnrichedContext:
    """Build a read-only enriched context for one target from captured evidence only.

    Args:
        document: the captured document, when present.
        snippet: the stored node snippet (may be complete or shortened).
        stylesheets: captured stylesheet contents, when present in the evidence.

    Returns:
        A deterministic EnrichedContext.
    """
    markup = complete_markup(snippet, document if document else None)
    element = parse_element(markup)
    if element is None:
        raise ValueError("The target markup could not be parsed as an element.")

    target = _build_target(element, document, stylesheets)
    parent_chain = tuple(_parent_chain(document, element, depth=PARENT_CHAIN_DEPTH))
    direct_children = _direct_children(element)
    siblings_before, siblings_after = _siblings(document, element)
    nearby_interaction = _nearby_interaction(document, element)
    root_tag = document_root_tag(document) if document else None

    return EnrichedContext(
        document=document,
        target=target,
        parent_chain=parent_chain,
        direct_children=direct_children,
        siblings_before=siblings_before,
        siblings_after=siblings_after,
        nearby_interaction=nearby_interaction,
        root_tag=root_tag,
        stylesheets=stylesheets,
        css_rules=target.css_rules,
    )


def build_multi_node_context(
    document: str,
    nodes: Any,
    *,
    stylesheets: tuple[str, ...] = (),
) -> EnrichedContext | None:
    """Inspect all supplied RepairNodes independently and build primary target context.

    Each node is parsed in isolation so evidence from one element is never merged
    into another. Returns None if no node has parseable target markup.
    """
    node_list = list(nodes or ())
    if not node_list:
        return None

    parsed_contexts: list[tuple[int, EnrichedContext, tuple[str, ...]]] = []
    summaries: list[dict[str, object]] = []
    seen_selectors: dict[str, int] = {}
    conflicts: list[str] = []

    for idx, node in enumerate(node_list):
        selectors = tuple(getattr(node, "selectors", ()) or ())
        snippet = (getattr(node, "html_snippet", "") or "").strip()
        primary_sel = next((str(s).strip() for s in selectors if str(s).strip()), "")
        if primary_sel:
            if primary_sel in seen_selectors:
                conflicts.append(
                    f"duplicate_selector:{primary_sel} (nodes {seen_selectors[primary_sel]} and {idx})"
                )
            else:
                seen_selectors[primary_sel] = idx

        ctx: EnrichedContext | None = None
        if snippet:
            try:
                ctx = build_enriched_context(document, snippet, stylesheets=stylesheets)
            except ValueError:
                ctx = None

        if ctx is not None:
            parsed_contexts.append((idx, ctx, selectors))
            summaries.append(
                {
                    "ordinal": idx,
                    "selectors": list(selectors),
                    "tag": ctx.target.tag,
                    "role": ctx.target.aria.role,
                    "id": ctx.target.attribute("id"),
                    "visible_text": ctx.target.name_inputs.visible_text,
                    "parseable": True,
                }
            )
        else:
            summaries.append(
                {
                    "ordinal": idx,
                    "selectors": list(selectors),
                    "tag": None,
                    "role": None,
                    "id": None,
                    "visible_text": "",
                    "parseable": False,
                }
            )

    if not parsed_contexts:
        return None

    # Prefer the first parseable node that also has a non-empty selector.
    primary_idx, primary_ctx, _ = next(
        ((idx, ctx, sels) for idx, ctx, sels in parsed_contexts if any(str(s).strip() for s in sels)),
        parsed_contexts[0],
    )

    tags = {ctx.target.tag for _, ctx, _ in parsed_contexts}
    if len(tags) > 1:
        conflicts.append(f"conflicting_tags:{','.join(sorted(tags))}")
    explicit_roles = {
        (ctx.target.aria.role or "").strip().lower()
        for _, ctx, _ in parsed_contexts
        if (ctx.target.aria.role or "").strip()
    }
    if len(explicit_roles) > 1:
        conflicts.append(f"conflicting_roles:{','.join(sorted(explicit_roles))}")
    if any(not s["parseable"] for s in summaries):
        conflicts.append("partial_node_markup_missing")
    if primary_idx != 0:
        conflicts.append(f"primary_target_shifted_to_node:{primary_idx}")

    return EnrichedContext(
        document=primary_ctx.document,
        target=primary_ctx.target,
        parent_chain=primary_ctx.parent_chain,
        direct_children=primary_ctx.direct_children,
        siblings_before=primary_ctx.siblings_before,
        siblings_after=primary_ctx.siblings_after,
        nearby_interaction=primary_ctx.nearby_interaction,
        root_tag=primary_ctx.root_tag,
        stylesheets=primary_ctx.stylesheets,
        css_rules=primary_ctx.css_rules,
        node_summaries=tuple(summaries),
        multi_node_conflicts=tuple(dict.fromkeys(conflicts)),
    )


def _build_target(element: ElementContext, document: str, stylesheets: tuple[str, ...]) -> EnrichedTarget:
    aria = _parse_aria(element)
    name_inputs = _name_inputs(element, document)
    nearby_form = _nearby_form(document, element)
    nearby_interaction = _nearby_interaction(document, element)

    css_rules = _css_rules_for_target(
        EnrichedTarget(
            tag=element.tag,
            start_tag=element.start_tag,
            outer_html=element.outer_html,
            attributes=element.attributes,
            aria=aria,
            name_inputs=name_inputs,
            css_rules=(),
            nearby_form=nearby_form,
            nearby_interaction=nearby_interaction,
            complete=element.complete,
        ),
        document,
    )

    return EnrichedTarget(
        tag=element.tag,
        start_tag=element.start_tag,
        outer_html=element.outer_html,
        attributes=element.attributes,
        aria=aria,
        name_inputs=name_inputs,
        css_rules=css_rules,
        nearby_form=nearby_form,
        nearby_interaction=nearby_interaction,
        complete=element.complete,
    )


# ---------------------------------------------------------------------------
# Context-aware safety helpers for repair decisions
# ---------------------------------------------------------------------------


def _is_nestable_interactive(tag: str) -> bool:
    return tag in {"a", "button", "input", "select", "textarea"}


def nested_interactive_evidence(context: EnrichedContext) -> dict[str, object] | None:
    """Return evidence that the target is a nested interactive element, if any.

    When the target is interactive and a direct child or direct parent is also
    interactive, the target is a nested interactive element. Repairs that only
    touch the target are usually unsafe without human review.
    """
    target = context.target
    if not _is_nestable_interactive(target.tag):
        return None

    children_tags = {_child_tag(child) for child in context.direct_children}
    interactive_children = children_tags & {"a", "button", "input", "select", "textarea"}
    if interactive_children:
        return {
            "type": "nested_interactive",
            "reason": "The target has an interactive child element.",
            "interactive_child_tags": sorted(interactive_children),
        }

    parent_tags = {parent.tag for parent in context.parent_chain}
    interactive_parents = parent_tags & {"a", "button", "input", "select", "textarea"}
    if interactive_parents:
        return {
            "type": "nested_interactive",
            "reason": "The target is nested inside an interactive element.",
            "interactive_parent_tags": sorted(interactive_parents),
        }

    return None


def _child_tag(markup: str) -> str:
    element = parse_element(markup)
    return element.tag if element is not None else ""


def _is_directly_hidden(element: ElementContext) -> bool:
    return (
        (element.attribute("aria-hidden") or "").strip().lower() == "true"
        or element.attribute("hidden") is not None
    )


def _reference_text_evidence(context: EnrichedContext, raw_ids: str | None) -> dict[str, object]:
    """Resolve IDREF text from the captured document. Never return raw ids as text."""
    ids = [item for item in re.split(r"\s+", (raw_ids or "").strip()) if item]
    resolved_ids: list[str] = []
    texts: list[str] = []
    unresolved: list[str] = []
    hidden: list[str] = []
    empty: list[str] = []
    for ref_id in ids:
        element = _element_by_id(context.document, ref_id) if context.document else None
        if element is None:
            unresolved.append(ref_id)
            continue
        if _is_directly_hidden(element):
            hidden.append(ref_id)
            continue
        text = visible_text(element.outer_html).strip()
        if not text:
            text = (element.attribute("aria-label") or "").strip()
        if not text:
            empty.append(ref_id)
            continue
        resolved_ids.append(ref_id)
        texts.append(text)
    return {
        "ids": ids,
        "resolved_ids": resolved_ids,
        "texts": texts,
        "unresolved_ids": unresolved,
        "hidden_ids": hidden,
        "empty_ids": empty,
        "usable": bool(ids) and not unresolved and not hidden and not empty and len(resolved_ids) == len(ids),
    }


def describedby_evidence(context: EnrichedContext) -> dict[str, object]:
    """Resolve the target's captured aria-describedby / aria-errormessage references."""
    target = context.target
    described = _reference_text_evidence(context, target.aria.aria_describedby)
    errormessage = _reference_text_evidence(context, target.attribute("aria-errormessage"))
    return {"describedby": described, "errormessage": errormessage}


class _IconTextCollector(HTMLParser):
    """Collect non-hidden text alternatives inside an icon-only control."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[bool] = []
        self.hidden_depth = 0
        self.svg_stack: list[bool] = []
        self.in_title = False
        self.title_chunks: list[str] = []
        self.img_alts: list[str] = []
        self.svg_titles: list[str] = []
        self.icon_labels: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name.lower(): (value or "") for name, value in attrs}
        hidden = (
            self.hidden_depth > 0
            or values.get("aria-hidden", "").strip().lower() == "true"
            or "hidden" in values
        )
        if tag == "img":
            if not hidden:
                alt = values.get("alt", "").strip()
                if alt:
                    self.img_alts.append(alt)
                label = values.get("aria-label", "").strip()
                if label:
                    self.icon_labels.append(label)
            return
        self.stack.append(hidden)
        if hidden:
            self.hidden_depth += 1
        if tag == "svg":
            self.svg_stack.append(not hidden)
            if not hidden:
                label = values.get("aria-label", "").strip()
                if label:
                    self.icon_labels.append(label)
        elif tag == "title" and not hidden and self.svg_stack and self.svg_stack[-1]:
            self.in_title = True
            self.title_chunks = []

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in VOID_ELEMENTS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in VOID_ELEMENTS:
            return
        was_hidden = self.stack.pop() if self.stack else False
        if was_hidden:
            self.hidden_depth = max(0, self.hidden_depth - 1)
        if tag == "title" and self.in_title:
            text = " ".join("".join(self.title_chunks).split())
            if text:
                self.svg_titles.append(text)
            self.in_title = False
            self.title_chunks = []
        if tag == "svg" and self.svg_stack:
            self.svg_stack.pop()

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_chunks.append(data)


def icon_text_evidence(context: EnrichedContext) -> dict[str, object]:
    """Return captured, non-hidden text alternatives from inside an icon-only control."""
    target = context.target
    element = parse_element(target.outer_html)
    markup = element.inner_html if element is not None else ""
    collector = _IconTextCollector()
    try:
        collector.feed(markup)
        collector.close()
    except Exception:  # noqa: BLE001 - malformed markup yields whatever was captured
        pass
    labelledby = _reference_text_evidence(context, target.aria.aria_labelledby)

    def clean(items: list[str]) -> list[str]:
        return [" ".join(html_lib.unescape(item).split()) for item in items if item.strip()]

    img_alts = clean(collector.img_alts)
    svg_titles = clean(collector.svg_titles)
    icon_labels = clean(collector.icon_labels)
    source = None
    text = None
    if img_alts:
        source, text = "nested_img_alt", img_alts[0]
    elif svg_titles:
        source, text = "nested_svg_title", svg_titles[0]
    elif icon_labels:
        source, text = "nested_icon_aria_label", icon_labels[0]
    return {
        "source": source,
        "text": text,
        "nested_img_alt": img_alts[0] if img_alts else None,
        "nested_svg_title": svg_titles[0] if svg_titles else None,
        "nested_icon_aria_label": icon_labels[0] if icon_labels else None,
        "labelledby": labelledby,
    }


def button_name_evidence(context: EnrichedContext) -> dict[str, object] | None:
    """Return evidence relevant to a button-name or input-button-name repair."""
    target = context.target
    if target.tag not in {"button", "input"}:
        return None
    if target.tag == "input":
        input_type = (target.name_inputs.button_type or "").lower()
        if input_type not in {"button", "submit", "reset", "image"}:
            return None

    visible = target.name_inputs.visible_text.strip()
    aria_label = target.name_inputs.aria_label
    title = target.name_inputs.title
    role = target.aria.role
    value = target.name_inputs.value
    alt = target.name_inputs.alt
    icon = icon_text_evidence(context)
    described = describedby_evidence(context)
    labelledby = _reference_text_evidence(context, target.aria.aria_labelledby)

    present = {
        "visible_text": visible,
        "aria_label": aria_label,
        "title": title,
        "role": role,
        "value": value,
        "alt": alt,
        "labelledby_texts": labelledby["texts"],
        "describedby_texts": described["describedby"]["texts"],
        "describedby_ids": described["describedby"]["resolved_ids"],
        "nested_img_alt": icon["nested_img_alt"],
        "nested_svg_title": icon["nested_svg_title"],
        "nested_icon_aria_label": icon["nested_icon_aria_label"],
        "icon_source": icon["source"],
        "icon_text": icon["text"],
    }

    if visible:
        return {"present": present, "source": "visible_text", "label": visible}
    if aria_label:
        return {"present": present, "source": "aria_label", "label": aria_label}
    if labelledby["usable"] and labelledby["texts"]:
        return {"present": present, "source": "aria_labelledby", "label": " ".join(labelledby["texts"])}
    if icon["text"]:
        return {"present": present, "source": icon["source"], "label": icon["text"]}
    if title:
        return {"present": present, "source": "title", "label": title}
    if target.tag == "input" and alt and (target.name_inputs.button_type or "").lower() == "image":
        return {"present": present, "source": "alt", "label": alt}
    if target.tag == "input" and value:
        return {"present": present, "source": "value", "label": value}
    return {"present": present, "source": None, "label": None}


def link_name_evidence(context: EnrichedContext) -> dict[str, object] | None:
    """Return evidence relevant to a link-name repair."""
    target = context.target
    if target.tag != "a":
        return None
    icon = icon_text_evidence(context)
    described = describedby_evidence(context)
    labelledby = _reference_text_evidence(context, target.aria.aria_labelledby)
    return {
        "href": target.attribute("href"),
        "visible_text": target.name_inputs.visible_text,
        "aria_label": target.name_inputs.aria_label,
        "title": target.name_inputs.title,
        "labelledby_texts": labelledby["texts"],
        "describedby_texts": described["describedby"]["texts"],
        "describedby_ids": described["describedby"]["resolved_ids"],
        "icon_source": icon["source"],
        "icon_text": icon["text"],
        "present": {
            "visible_text": target.name_inputs.visible_text.strip(),
            "aria_label": target.name_inputs.aria_label,
            "title": target.name_inputs.title,
            "nested_img_alt": icon["nested_img_alt"],
            "nested_svg_title": icon["nested_svg_title"],
            "nested_icon_aria_label": icon["nested_icon_aria_label"],
            "describedby_texts": described["describedby"]["texts"],
        },
    }


def _locate_target_index(context: EnrichedContext) -> int | None:
    if not context.document:
        return None
    target = context.target
    elements = _all_elements(context.document)
    target_id = (target.attribute("id") or "").strip()
    matches: list[int] = []
    for index, element in enumerate(elements):
        if element.tag != target.tag:
            continue
        if target_id:
            if (element.attribute("id") or "").strip() == target_id:
                matches.append(index)
        elif element.outer_html == target.outer_html or element.start_tag == target.start_tag:
            matches.append(index)
    return matches[0] if len(matches) == 1 else None


def _matching_label_texts(context: EnrichedContext) -> list[str]:
    target = context.target
    control_id = target.name_inputs.input_id
    if not control_id or not context.document:
        return []
    texts: list[str] = []
    for element in _all_elements(context.document):
        if element.tag != "label":
            continue
        if (element.attribute("for") or "").strip().lower() != control_id.lower():
            continue
        if _is_directly_hidden(element):
            continue
        text = visible_text(element.outer_html).strip()
        if text:
            texts.append(text)
    return texts


def _orphan_label_evidence(context: EnrichedContext) -> dict[str, object] | None:
    target = context.target
    if target.tag not in {"input", "select", "textarea"}:
        return None
    if target.nearby_form.associated_label_text:
        return None
    index = _locate_target_index(context)
    if index is None or index == 0:
        return None
    elements = _all_elements(context.document)
    control_id = (target.name_inputs.input_id or "").strip()
    # Search a small neighborhood before the control, stopping at another control.
    for previous in reversed(elements[max(0, index - 4):index]):
        if previous.tag in {"input", "select", "textarea", "button", "a"}:
            return None
        if previous.tag != "label" or _is_directly_hidden(previous):
            continue
        text = visible_text(previous.outer_html).strip()
        if not text:
            continue
        for_value = (previous.attribute("for") or "").strip()
        if for_value:
            if control_id and for_value.lower() == control_id.lower():
                return None
            if _element_by_id(context.document, for_value) is not None:
                return None
        return {
            "text": text,
            "for": for_value or None,
            "start_tag": previous.start_tag,
            "id": previous.attribute("id"),
        }
    return None


def label_evidence(context: EnrichedContext) -> dict[str, object] | None:
    """Return evidence relevant to a label repair for a form control."""
    target = context.target
    if target.tag not in {"input", "select", "textarea"}:
        return None
    matching_labels = _matching_label_texts(context)
    orphan_label = _orphan_label_evidence(context)
    described = describedby_evidence(context)
    return {
        "tag": target.tag,
        "input_type": target.name_inputs.button_type or "",
        "input_name": target.name_inputs.input_name,
        "input_id": target.name_inputs.input_id,
        "associated_label_element": target.nearby_form.associated_label_element,
        "associated_label_text": target.nearby_form.associated_label_text,
        "label_for": target.nearby_form.label_for,
        "legend_text": target.name_inputs.associated_legend_text,
        "fieldset_element": target.nearby_form.fieldset_element,
        "form_element": target.nearby_form.form_element,
        "form_action": target.nearby_form.form_action,
        "matching_label_texts": matching_labels,
        "duplicate_label_texts": matching_labels if len(matching_labels) > 1 else [],
        "orphan_label": orphan_label,
        "orphan_label_text": orphan_label.get("text") if orphan_label else None,
        "orphan_label_for": orphan_label.get("for") if orphan_label else None,
        "orphan_label_element": orphan_label.get("start_tag") if orphan_label else None,
        "describedby": described["describedby"],
        "describedby_texts": described["describedby"]["texts"],
        "aria_errormessage": target.attribute("aria-errormessage"),
        "errormessage": described["errormessage"],
        "validation": {
            "aria_required": target.aria.aria_required,
            "aria_invalid": target.attribute("aria-invalid"),
            "aria_describedby": target.aria.aria_describedby,
            "aria_errormessage": target.attribute("aria-errormessage"),
        },
        "name_inputs": {
            "visible_text": target.name_inputs.visible_text,
            "aria_label": target.name_inputs.aria_label,
            "title": target.name_inputs.title,
            "placeholder": target.name_inputs.placeholder,
            "value": target.name_inputs.value,
            "labelledby_targets": target.name_inputs.labelledby_targets,
        },
    }


def label_content_name_mismatch_evidence(context: EnrichedContext) -> dict[str, object] | None:
    """Return evidence relevant to a label-content-name-mismatch repair.

    When the evidence is ambiguous, the repair should refuse rather than guess.
    """
    target = context.target
    if target.tag not in {"button", "a", "input", "select", "textarea"}:
        return None

    visible = target.name_inputs.visible_text.strip()
    aria_label = target.name_inputs.aria_label
    title = target.name_inputs.title
    labelledby_targets = target.name_inputs.labelledby_targets
    associated_label_text = target.nearby_form.associated_label_text
    associated_legend_text = target.name_inputs.associated_legend_text

    if not visible:
        return {
            "status": "insufficient_evidence",
            "reason": "The target element has no visible text in the captured markup.",
            "visible_text": "",
            "aria_label": aria_label,
            "title": title,
            "labelledby_targets": labelledby_targets,
            "associated_label_text": associated_label_text,
            "associated_legend_text": associated_legend_text,
        }

    existing_name = aria_label or title or ""
    name_contains_visible = (
        existing_name and _collapse(visible) in _collapse(existing_name)
    )

    return {
        "status": "ok",
        "visible_text": visible,
        "aria_label": aria_label,
        "title": title,
        "labelledby_targets": labelledby_targets,
        "associated_label_text": associated_label_text,
        "associated_legend_text": associated_legend_text,
        "name_contains_visible": name_contains_visible,
    }


def dialog_evidence(context: EnrichedContext) -> dict[str, object] | None:
    """Return captured naming and focus evidence for a dialog."""
    target = context.target
    role = (target.aria.role or "").strip().lower()
    is_dialog = target.tag == "dialog" or role in {"dialog", "alertdialog"}
    if not is_dialog or target.tag not in {"div", "dialog", "section", "form"}:
        return None

    headings: list[dict[str, object]] = []
    focusable: list[dict[str, object]] = []
    seen_focusable: set[str] = set()
    autofocus_present = False
    for index, element in enumerate(_all_elements(target.outer_html)):
        if index == 0 and element.tag == target.tag and element.outer_html == target.outer_html:
            continue
        if element.attribute("autofocus") is not None:
            autofocus_present = True
        element_role = (element.attribute("role") or "").strip().lower()
        if element.tag in {"h1", "h2", "h3", "h4", "h5", "h6"} or element_role == "heading":
            if _is_directly_hidden(element) or (element.attribute("aria-hidden") or "").strip().lower() == "true":
                continue
            text = visible_text(element.inner_html).strip() or (element.attribute("aria-label") or "").strip()
            if not text:
                continue
            level: int | None = None
            if element.tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
                level = int(element.tag[1])
            else:
                try:
                    level = int((element.attribute("aria-level") or "").strip())
                except ValueError:
                    level = None
            headings.append(
                {
                    "tag": element.tag,
                    "level": level,
                    "id": (element.attribute("id") or "").strip() or None,
                    "text": text,
                    "start_tag": element.start_tag,
                }
            )
        if _is_focusable(element):
            marker = element.start_tag
            if marker not in seen_focusable:
                seen_focusable.add(marker)
                focusable.append(
                    {
                        "tag": element.tag,
                        "id": element.attribute("id"),
                        "start_tag": marker,
                    }
                )

    selected_heading: dict[str, object] | None = None
    ambiguous_headings: list[dict[str, object]] = []
    if headings:
        ranked = [(item["level"] if isinstance(item["level"], int) else 99) for item in headings]
        top_level = min(ranked)
        top = [item for item, level in zip(headings, ranked) if level == top_level]
        distinct_text = {" ".join(str(item["text"]).split()).casefold() for item in top}
        if len(distinct_text) == 1:
            selected_heading = top[0]
        else:
            ambiguous_headings = top

    return {
        "is_dialog": True,
        "dialog_role": target.aria.role or ("dialog" if target.tag == "dialog" else None),
        "aria_label": target.aria.aria_label,
        "aria_labelledby": target.aria.aria_labelledby,
        "aria_modal": target.attribute("aria-modal"),
        "dialog_labelledby": context.nearby_interaction.dialog_labelledby,
        "headings": headings,
        "selected_heading": selected_heading,
        "ambiguous_headings": ambiguous_headings,
        "focusable_controls": focusable[:8],
        "autofocus_present": autofocus_present,
        "name_inputs": {
            "visible_text": target.name_inputs.visible_text,
            "title": target.name_inputs.title,
            "aria_label": target.name_inputs.aria_label,
            "labelledby_targets": target.name_inputs.labelledby_targets,
        },
    }


def hidden_focus_evidence(context: EnrichedContext) -> dict[str, object]:
    """Evidence about hidden containers and focusable controls for aria-hidden-focus."""
    target = context.target
    mechanism: str | None = None
    hidden_ancestor: str | None = None
    if (target.aria.aria_hidden or "").strip().lower() == "true":
        mechanism = "aria-hidden"
    elif target.attribute("hidden") is not None:
        mechanism = "hidden-attribute"
    else:
        for parent in reversed(context.parent_chain):
            if (parent.attribute("aria-hidden") or "").strip().lower() == "true":
                mechanism = "inherited-aria-hidden"
                hidden_ancestor = parent.start_tag
                break
            if parent.attribute("hidden") is not None:
                mechanism = "inherited-hidden"
                hidden_ancestor = parent.start_tag
                break
    focusable_descendants: list[dict[str, object]] = []
    seen: set[str] = set()
    for index, element in enumerate(_all_elements(target.outer_html)):
        if index == 0 and element.tag == target.tag and element.outer_html == target.outer_html:
            continue
        if _is_focusable(element) and element.start_tag not in seen:
            seen.add(element.start_tag)
            focusable_descendants.append(
                {
                    "tag": element.tag,
                    "id": element.attribute("id"),
                    "start_tag": element.start_tag,
                }
            )
    return {
        "hidden_mechanism": mechanism,
        "hidden_ancestor": hidden_ancestor,
        "is_target_focusable": context.nearby_interaction.is_target_focusable,
        "focusable_descendants": focusable_descendants[:8],
        "target_tag": target.tag,
        "target_id": target.attribute("id"),
    }


def _implicit_role(element: Any) -> str | None:
    tag = getattr(element, "tag", "")
    if tag == "button":
        return "button"
    if tag == "a" and element.attribute("href"):
        return "link"
    if tag == "option":
        return "option"
    if tag == "select":
        return "combobox"
    if tag == "textarea":
        return "textbox"
    if tag == "input":
        input_type = (element.attribute("type") or "text").strip().lower()
        if input_type in {"button", "submit", "reset", "image"}:
            return "button"
        if input_type == "checkbox":
            return "checkbox"
        if input_type == "radio":
            return "radio"
        if input_type in {"range"}:
            return "slider"
        if input_type in {"number"}:
            return "spinbutton"
        return "textbox"
    if tag in {"main", "nav", "header", "footer", "aside", "form"}:
        return {"main": "main", "nav": "navigation", "header": "banner", "footer": "contentinfo", "aside": "complementary", "form": "form"}[tag]
    return None


def aria_widget_evidence(context: EnrichedContext) -> dict[str, object]:
    """Captured role, child, parent and ARIA-state evidence for widget relationships."""
    target = context.target
    explicit_role = (target.aria.role or "").strip().lower() or None
    role = explicit_role or _implicit_role(target)
    children: list[dict[str, object]] = []
    for markup in context.direct_children:
        element = parse_element(markup)
        if element is None:
            continue
        explicit_child_role = (element.attribute("role") or "").strip().lower() or None
        children.append(
            {
                "tag": element.tag,
                "explicit_role": explicit_child_role,
                "role": explicit_child_role or _implicit_role(element),
                "id": element.attribute("id"),
                "text": visible_text(element.outer_html).strip(),
                "start_tag": element.start_tag,
                "outer_html": element.outer_html,
            }
        )
    parents = [
        {
            "tag": parent.tag,
            "role": (parent.attribute("role") or "").strip().lower() or _implicit_role(parent),
            "explicit_role": (parent.attribute("role") or "").strip().lower() or None,
            "id": parent.attribute("id"),
            "start_tag": parent.start_tag,
        }
        for parent in context.parent_chain
    ]
    aria_attributes = {
        name.lower(): (value or "")
        for name, value in target.attributes
        if name.lower().startswith("aria-")
    }
    return {
        "tag": target.tag,
        "role": role,
        "explicit_role": explicit_role,
        "aria_attributes": aria_attributes,
        "children": children,
        "parents": parents,
        "target_id": target.attribute("id"),
    }


_GLOBAL_ARIA_ATTRIBUTES = frozenset(
    {
        "aria-atomic",
        "aria-braillelabel",
        "aria-brailleroledescription",
        "aria-busy",
        "aria-controls",
        "aria-current",
        "aria-describedby",
        "aria-description",
        "aria-details",
        "aria-disabled",
        "aria-dropeffect",
        "aria-errormessage",
        "aria-flowto",
        "aria-grabbed",
        "aria-haspopup",
        "aria-hidden",
        "aria-invalid",
        "aria-keyshortcuts",
        "aria-label",
        "aria-labelledby",
        "aria-live",
        "aria-owns",
        "aria-relevant",
        "aria-roledescription",
    }
)

_ROLE_ARIA_ATTRIBUTES: dict[str, frozenset[str]] = {
    "button": frozenset({"aria-expanded", "aria-pressed"}),
    "checkbox": frozenset({"aria-checked", "aria-readonly", "aria-required", "aria-expanded"}),
    "link": frozenset({"aria-expanded"}),
    "tab": frozenset({"aria-selected", "aria-expanded", "aria-posinset", "aria-setsize"}),
    "tablist": frozenset({"aria-level", "aria-multiselectable", "aria-orientation"}),
    "option": frozenset({"aria-selected", "aria-checked", "aria-posinset", "aria-setsize"}),
    "listbox": frozenset({"aria-activedescendant", "aria-multiselectable", "aria-required", "aria-orientation", "aria-readonly"}),
    "dialog": frozenset(),
    "alertdialog": frozenset(),
    "heading": frozenset({"aria-level"}),
    "textbox": frozenset({"aria-activedescendant", "aria-autocomplete", "aria-multiline", "aria-placeholder", "aria-readonly", "aria-required"}),
    "combobox": frozenset({"aria-activedescendant", "aria-autocomplete", "aria-expanded", "aria-controls", "aria-required", "aria-readonly"}),
    "menuitem": frozenset({"aria-checked", "aria-posinset", "aria-setsize"}),
    "menu": frozenset({"aria-orientation"}),
    "menubar": frozenset({"aria-orientation"}),
    "radio": frozenset({"aria-checked", "aria-posinset", "aria-setsize"}),
    "switch": frozenset({"aria-checked", "aria-readonly", "aria-required"}),
    "slider": frozenset({"aria-valuemax", "aria-valuemin", "aria-valuenow", "aria-orientation"}),
    "spinbutton": frozenset({"aria-valuemax", "aria-valuemin", "aria-valuenow", "aria-valuetext", "aria-required"}),
    "tree": frozenset({"aria-multiselectable", "aria-orientation", "aria-required"}),
    "treeitem": frozenset({"aria-checked", "aria-expanded", "aria-selected", "aria-level", "aria-posinset", "aria-setsize"}),
    "grid": frozenset({"aria-multiselectable", "aria-readonly"}),
    "gridcell": frozenset({"aria-readonly", "aria-required", "aria-selected", "aria-expanded"}),
    "row": frozenset({"aria-level", "aria-selected", "aria-posinset", "aria-setsize"}),
    # Landmark & document-structure roles (global ARIA attributes only)
    "region": frozenset(),
    "main": frozenset(),
    "navigation": frozenset(),
    "banner": frozenset(),
    "contentinfo": frozenset(),
    "complementary": frozenset(),
    "search": frozenset(),
    "form": frozenset(),
    "article": frozenset(),
    "img": frozenset(),
    "list": frozenset(),
    "listitem": frozenset(),
    "status": frozenset(),
    "alert": frozenset(),
}

_INTERACTIVE_WIDGET_ROLES = frozenset(
    {
        "button",
        "checkbox",
        "radio",
        "switch",
        "tab",
        "menuitem",
        "option",
        "slider",
        "spinbutton",
        "combobox",
        "textbox",
        "gridcell",
        "treeitem",
    }
)
_LANDMARK_ROLES = frozenset(
    {"region", "main", "navigation", "banner", "contentinfo", "complementary", "search", "form"}
)


def aria_allowed_attr_evidence(context: EnrichedContext) -> dict[str, object]:
    """Identify ARIA attributes disallowed for the captured role/tag."""
    target = context.target
    explicit_role = (target.aria.role or "").strip().lower() or None
    role = explicit_role or _implicit_role(target)
    aria_attributes = {
        name.lower(): (value or "")
        for name, value in target.attributes
        if name.lower().startswith("aria-")
    }
    supported = role in _ROLE_ARIA_ATTRIBUTES
    allowed = (
        _GLOBAL_ARIA_ATTRIBUTES | _ROLE_ARIA_ATTRIBUTES.get(role or "", frozenset())
        if supported
        else frozenset()
    )
    disallowed = [
        {"name": name, "value": value}
        for name, value in sorted(aria_attributes.items())
        if supported and name not in allowed
    ]
    tabindex = (target.attribute("tabindex") or "").strip()
    is_interactive_widget = (
        target.tag in {"button", "a", "input", "select", "textarea"}
        or (role in _INTERACTIVE_WIDGET_ROLES)
        or (tabindex not in {"", "-1"} and role in _LANDMARK_ROLES)
    )
    # If a landmark role is focusable (tabindex>=0) and has widget state like aria-checked,
    # its intended role/semantics are ambiguous and must be refused for human review.
    ambiguous_semantics = (
        not supported
        or (role in _LANDMARK_ROLES and is_interactive_widget and bool(disallowed))
    )
    return {
        "tag": target.tag,
        "role": role,
        "explicit_role": explicit_role,
        "supported_role": supported,
        "is_interactive_widget": is_interactive_widget,
        "ambiguous_semantics": ambiguous_semantics,
        "aria_attributes": aria_attributes,
        "allowed_attributes": sorted(allowed),
        "disallowed_attributes": disallowed,
    }


def aria_validation_evidence(context: EnrichedContext) -> dict[str, object]:
    """Captured ARIA attributes and values relevant to validation/relationship failures."""
    target = context.target
    aria_attributes = {
        name.lower(): (value or "")
        for name, value in target.attributes
        if name.lower().startswith("aria-")
    }
    invalid_validation_values: dict[str, str] = {}
    invalid_value = aria_attributes.get("aria-invalid")
    if invalid_value is not None and invalid_value.strip().lower() not in {"", "true", "false", "grammar", "spelling"}:
        invalid_validation_values["aria-invalid"] = invalid_value
    return {
        "aria_attributes": aria_attributes,
        "invalid_validation_values": invalid_validation_values,
        "validation": {
            "aria_required": target.aria.aria_required,
            "aria_invalid": target.attribute("aria-invalid"),
            "aria_errormessage": target.attribute("aria-errormessage"),
            "aria_describedby": target.aria.aria_describedby,
        },
        "tag": target.tag,
        "target_id": target.attribute("id"),
    }


def heading_order_evidence(context: EnrichedContext) -> dict[str, object]:
    """Captured preceding heading in document order for heading-order repairs."""
    target = context.target
    target_level: int | None = int(target.tag[1]) if target.tag in {"h1", "h2", "h3", "h4", "h5", "h6"} else None
    target_info = {
        "tag": target.tag,
        "level": target_level,
        "id": target.attribute("id"),
        "text": target.name_inputs.visible_text.strip(),
        "start_tag": target.start_tag,
    }
    if not context.document:
        return {
            "document_available": False,
            "target": target_info,
            "previous": None,
            "previous_before_target": None,
            "recommended_level": None,
        }
    elements = _all_elements(context.document)
    target_index = _locate_target_index(context)
    headings: list[dict[str, object]] = []
    heading_positions: list[int] = []
    for index, element in enumerate(elements):
        level: int | None = None
        if element.tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            level = int(element.tag[1])
        elif (element.attribute("role") or "").strip().lower() == "heading":
            try:
                level = int((element.attribute("aria-level") or "").strip())
            except ValueError:
                level = None
        if level is None:
            continue
        headings.append(
            {
                "tag": element.tag,
                "level": level,
                "id": element.attribute("id"),
                "text": visible_text(element.outer_html).strip(),
                "start_tag": element.start_tag,
            }
        )
        heading_positions.append(index)
    previous: dict[str, object] | None = None
    previous_before_target: dict[str, object] | None = None
    if target_index is not None:
        for heading, position in zip(headings, heading_positions):
            if position < target_index:
                previous = heading
            elif position > target_index:
                previous_before_target = heading
                break
    recommended: int | None = None
    if isinstance(previous, dict) and isinstance(previous.get("level"), int) and target_level is not None:
        previous_level = int(previous["level"])
        candidate = min(previous_level + 1, 6)
        if target_level > previous_level + 1 and candidate < target_level:
            recommended = candidate
    return {
        "document_available": True,
        "target": target_info,
        "previous": previous,
        "previous_before_target": previous_before_target,
        "recommended_level": recommended,
    }


def landmark_evidence(context: EnrichedContext) -> dict[str, object]:
    """Captured landmarks and the target's content for landmark-region refusals."""
    target = context.target
    landmarks: list[dict[str, object]] = []
    landmark_tags = {"header", "nav", "main", "footer", "aside"}
    landmark_roles = {"banner", "main", "navigation", "contentinfo", "complementary", "search", "form", "region"}
    seen: set[str] = set()
    if context.document:
        for element in _all_elements(context.document):
            role = (element.attribute("role") or "").strip().lower()
            if element.tag not in landmark_tags and role not in landmark_roles:
                continue
            if element.start_tag in seen:
                continue
            seen.add(element.start_tag)
            landmarks.append(
                {
                    "tag": element.tag,
                    "role": role or _implicit_role(element),
                    "id": element.attribute("id"),
                    "start_tag": element.start_tag,
                }
            )
    return {
        "target": {
            "tag": target.tag,
            "id": target.attribute("id"),
            "text": target.name_inputs.visible_text.strip(),
            "start_tag": target.start_tag,
        },
        "landmarks": landmarks[:12],
    }


def language_attribute_evidence(context: EnrichedContext) -> dict[str, object]:
    """Captured lang attribute evidence for valid-lang and html-lang-valid."""
    target = context.target
    target_lang = target.attribute("lang")
    root_lang: str | None = None
    if context.root_tag:
        root_element = parse_element(context.root_tag)
        if root_element is not None:
            root_lang = root_element.attribute("lang")
    is_root = target.tag == "html" or (target_lang is None and root_lang is not None)
    captured_lang = target_lang if target_lang is not None else root_lang
    return {
        "captured_lang": captured_lang,
        "target_lang": target_lang,
        "root_lang": root_lang,
        "is_root": is_root,
        "root_tag": context.root_tag,
        "target_tag": target.tag,
    }


def _collapse(text: str) -> str:
    return " ".join((text or "").split()).casefold()
