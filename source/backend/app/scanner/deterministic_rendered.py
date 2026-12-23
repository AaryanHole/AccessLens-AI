"""Rendered-page helpers for the complementary deterministic checks.

These helpers use the live Chromium DOM so hiding defined only by stylesheet
classes is resolved from computed styles instead of guessed from markup. Every
result carries the same evidence shape as the static checks.
"""

from __future__ import annotations

from typing import Any

RENDERED_FOCUSABLE_JS = r"""
() => {
  const focusableRoles = new Set([
    "button", "checkbox", "columnheader", "combobox", "grid", "gridcell",
    "link", "listbox", "menuitem", "option", "radio", "radiogroup", "row",
    "rowheader", "searchbox", "slider", "spinbutton", "switch", "tab",
    "textbox", "tree", "treegrid", "treeitem"
  ]);
  const escapeId = (value) => {
    if (window.CSS && typeof window.CSS.escape === "function") {
      return window.CSS.escape(value);
    }
    return String(value).replace(/[^a-zA-Z0-9_-]/g, (ch) => String.fromCharCode(92) + ch);
  };
  const selectorFor = (el) => {
    if (el.id) return "#" + escapeId(el.id);
    const parts = [];
    let node = el;
    while (node && node.nodeType === 1) {
      let part = node.tagName.toLowerCase();
      if (node.id) {
        parts.unshift("#" + escapeId(node.id));
        break;
      }
      const parent = node.parentElement;
      if (parent) {
        const sameTag = Array.from(parent.children).filter(
          (child) => child.tagName === node.tagName
        );
        if (sameTag.length > 1) {
          part += ":nth-of-type(" + (sameTag.indexOf(node) + 1) + ")";
        }
      }
      parts.unshift(part);
      node = parent;
    }
    return parts.join(" > ");
  };
  const describeAncestor = (el) => {
    const parts = [el.tagName.toLowerCase()];
    const aria = el.getAttribute("aria-hidden");
    if (aria) parts.push("aria-hidden=" + aria);
    if (el.hasAttribute("hidden")) parts.push("hidden");
    return parts.join(" ");
  };
  const isFocusable = (el) => {
    const tag = el.tagName.toLowerCase();
    if (el.disabled) return false;
    if (tag === "a" || tag === "area") return el.hasAttribute("href");
    if (tag === "input") {
      return (el.getAttribute("type") || "").toLowerCase() !== "hidden";
    }
    if (tag === "button" || tag === "select" || tag === "textarea") return true;
    const tabindex = el.getAttribute("tabindex");
    if (tabindex !== null && tabindex.trim() !== "") {
      const parsed = parseInt(tabindex, 10);
      if (!Number.isNaN(parsed) && parsed >= 0) return true;
    }
    const role = (el.getAttribute("role") || "").trim().toLowerCase();
    if (role && focusableRoles.has(role)) return true;
    if (el.hasAttribute("contenteditable")) {
      const value = (el.getAttribute("contenteditable") || "").trim().toLowerCase();
      if (value === "" || value === "true" || value === "plaintext-only") return true;
    }
    return false;
  };
  const hiddenMechanism = (el) => {
    const style = getComputedStyle(el);
    if (el.hasAttribute("hidden")) {
      return {mechanism: "hidden-attribute", computed: {display: style.display, visibility: style.visibility}};
    }
    const aria = (el.getAttribute("aria-hidden") || "").trim().toLowerCase();
    if (aria === "true") {
      return {mechanism: "aria-hidden-true", computed: {display: style.display, visibility: style.visibility}};
    }
    if (style.display === "none") {
      return {mechanism: "display-none", computed: {display: style.display, visibility: style.visibility}};
    }
    if (style.visibility === "hidden") {
      return {mechanism: "visibility-hidden", computed: {display: style.display, visibility: style.visibility}};
    }
    return null;
  };
  const results = [];
  for (const el of Array.from(document.querySelectorAll("*"))) {
    if (!isFocusable(el)) continue;
    let hiding = null;
    for (let parent = el.parentElement; parent; parent = parent.parentElement) {
      const info = hiddenMechanism(parent);
      if (info) {
        hiding = {el: parent, info: info};
        break;
      }
    }
    if (!hiding) continue;
    const h = hiding.el;
    const info = hiding.info;
    const attrs = {};
    for (const attr of Array.from(h.attributes)) {
      attrs[attr.name.toLowerCase()] = attr.value;
    }
    const tag = el.tagName.toLowerCase();
    const role = (el.getAttribute("role") || "").trim().toLowerCase();
    const parts = [tag];
    if (role) parts.push("role=" + role);
    const tabindex = el.getAttribute("tabindex");
    if (tabindex !== null) parts.push("tabindex=" + tabindex);
    if (tag === "a" && el.getAttribute("href")) {
      parts.push("href=" + el.getAttribute("href"));
    }
    const text = (el.textContent || "").trim().replace(/\s+/g, " ").slice(0, 120);
    if (text) parts.push("text=" + text);
    results.push({
      rule: "focusable-inside-hidden",
      target: parts.join(" "),
      selector: selectorFor(el),
      target_id: el.id || "",
      hiding_ancestor: describeAncestor(h),
      hiding_mechanism: info.mechanism,
      hiding_ancestor_tag: h.tagName.toLowerCase(),
      hiding_ancestor_attrs: attrs,
      computed_style: info.computed,
      node_inside_hidden: true,
      note: "Computed from the rendered page DOM.",
    });
  }
  return results;
}
"""

RENDERED_VISIBILITY_JS = r"""
(ids) => {
  const out = {};
  for (const id of ids) {
    const el = document.getElementById(id);
    if (!el) {
      out[id] = {present: false, rendered: false};
      continue;
    }
    let hidden = false;
    for (let node = el; node; node = node.parentElement) {
      const style = getComputedStyle(node);
      if (node.hasAttribute("hidden")) { hidden = true; break; }
      if ((node.getAttribute("aria-hidden") || "").trim().toLowerCase() === "true") {
        hidden = true;
        break;
      }
      if (style.display === "none" || style.visibility === "hidden") {
        hidden = true;
        break;
      }
    }
    let width = 0;
    let height = 0;
    try {
      const rect = el.getBoundingClientRect();
      width = rect.width;
      height = rect.height;
    } catch (error) {
      width = 0;
      height = 0;
    }
    if (width === 0 || height === 0) hidden = true;
    out[id] = {present: true, rendered: !hidden};
  }
  return out;
}
"""

RESOLVE_SELECTORS_JS = r"""
(selectors) => {
  return selectors.map((selector) => {
    try {
      const el = document.querySelector(selector);
      if (el && el.id) return el.id;
      return null;
    } catch (error) {
      return null;
    }
  });
}
"""


async def find_focusable_inside_hidden_rendered(page: Any) -> list[dict[str, Any]]:
    """Return focusable-inside-hidden evidence from the rendered page."""
    payload = await page.evaluate(RENDERED_FOCUSABLE_JS)
    if not isinstance(payload, list):
        return []
    results: list[dict[str, Any]] = []
    for item in payload:
        if isinstance(item, dict):
            results.append(item)
    return results


async def rendered_visibility_map(page: Any, ids: list[str]) -> dict[str, dict[str, Any]]:
    """Return rendered state for each element id in the rendered page."""
    unique = sorted({item for item in ids if item})
    if not unique:
        return {}
    payload = await page.evaluate(RENDERED_VISIBILITY_JS, unique)
    if not isinstance(payload, dict):
        return {}
    return {str(key): value for key, value in payload.items() if isinstance(value, dict)}


async def resolve_selectors_to_ids(page: Any, selectors: list[str]) -> list[str | None]:
    """Resolve CSS selectors to element ids in the rendered page."""
    if not selectors:
        return []
    try:
        payload = await page.evaluate(RESOLVE_SELECTORS_JS, selectors)
    except Exception:
        return [None for _ in selectors]
    if not isinstance(payload, list):
        return [None for _ in selectors]
    return [str(item) if isinstance(item, str) and item else None for item in payload]


__all__ = [
    "RENDERED_FOCUSABLE_JS",
    "RENDERED_VISIBILITY_JS",
    "RESOLVE_SELECTORS_JS",
    "find_focusable_inside_hidden_rendered",
    "rendered_visibility_map",
    "resolve_selectors_to_ids",
]
