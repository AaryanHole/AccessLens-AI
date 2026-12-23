"""Playwright interaction probes, deduplication and API/benchmark integration.

The collector loads the captured document into Chromium, runs bounded safe
interaction probes for keyboard traps, focus order, dialog focus, Escape close,
focus restoration, form validation and dynamic updates, and returns unified
``Finding`` records. Confirmed findings are separated from manual-review
findings. An interaction finding that matches an axe rule on the same element
is folded into a duplicate relationship instead of being emitted twice.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from app.scanner.deterministic import Finding, FindingCluster, triage_findings
from app.scanner.deterministic_pipeline import (
    _axe_keys_from_findings,
    finding_summary,
    id_from_selector,
    serialize_finding,
)
from app.scanner.deterministic_rendered import resolve_selectors_to_ids
from app.scanner.interaction import (
    INTERACTION_RULE_DESCRIPTIONS,
    INTERACTION_RULE_TITLES,
    INTERACTION_RULES,
    INTERACTION_SOURCE,
    INTERACTION_WCAG_TAGS,
    TITLES_BY_RULE,
    VISUAL_FOCUS_RULES,
    VISUAL_FOCUS_TITLES,
    VISUAL_FOCUS_WCAG_TAGS,
    WCAG_TAGS_BY_RULE,
    detect_keyboard_trap,
    dynamic_changes,
    form_feedback_associated,
    form_feedback_changed,
    interaction_equivalent_axe_rules,
    make_interaction_finding,
)
from app.scanner.normalizer import IssueDraft, NodeDraft
from app.scanner.rules_meta import principle_for
from app.scanner.url_guard import fingerprint_for


# ---------------------------------------------------------------------------
# Browser-side probe scripts
# ---------------------------------------------------------------------------

_JS_HELPERS = r"""
const escapeId = (value) => {
  if (window.CSS && typeof window.CSS.escape === "function") {
    return window.CSS.escape(value);
  }
  return String(value).replace(/[^a-zA-Z0-9_-]/g, (ch) => String.fromCharCode(92) + ch);
};
const selectorFor = (el) => {
  if (!el || el.nodeType !== 1) return "";
  if (el.id) return "#" + escapeId(el.id);
  if (el === document.body) return "body";
  if (el === document.documentElement) return "html";
  const parts = [];
  let node = el;
  while (node && node.nodeType === 1) {
    if (node.id) {
      parts.unshift("#" + escapeId(node.id));
      break;
    }
    let part = node.tagName.toLowerCase();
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
const isRendered = (el) => {
  if (!el || el.nodeType !== 1 || !el.isConnected) return false;
  if (el.hasAttribute("hidden") || el.closest("[hidden]")) return false;
  const style = getComputedStyle(el);
  if (style.display === "none" || style.visibility === "hidden") return false;
  const rect = el.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0;
};
const isAriaHidden = (el) => !!(el && el.closest('[aria-hidden="true"]'));
const tabAttr = (el) => {
  const raw = el.getAttribute("tabindex");
  if (raw === null) return null;
  const parsed = parseInt(raw, 10);
  return Number.isNaN(parsed) ? null : parsed;
};
const isDisabled = (el) => (
  el.disabled === true ||
  el.hasAttribute("disabled") ||
  (el.getAttribute("aria-disabled") || "").trim().toLowerCase() === "true"
);
const isTabbable = (el) => {
  if (!el || el.nodeType !== 1) return false;
  if (!isRendered(el)) return false;
  if (isDisabled(el)) return false;
  if (el.closest("[inert]")) return false;
  const ti = tabAttr(el);
  if (ti !== null && ti < 0) return false;
  const tag = el.tagName.toLowerCase();
  if (tag === "input") {
    const type = (el.getAttribute("type") || "text").trim().toLowerCase();
    if (type === "hidden") return false;
    if (type === "radio") {
      const name = el.getAttribute("name") || "";
      if (name) {
        const form = el.form;
        const root = form || document;
        const group = Array.from(root.querySelectorAll('input[type="radio"]')).filter(
          (other) => (
            (other.getAttribute("name") || "") === name &&
            other.form === form &&
            !isDisabled(other) &&
            isRendered(other)
          )
        );
        if (group.length > 1) {
          const checked = group.find((other) => other.checked);
          const chosen = checked || group[0];
          return el === chosen;
        }
      }
    }
    return true;
  }
  if (tag === "a" || tag === "area") {
    return el.hasAttribute("href") || (ti !== null && ti >= 0);
  }
  if (["button", "select", "textarea", "iframe", "summary"].includes(tag)) {
    return true;
  }
  if (el.isContentEditable) return true;
  return ti !== null && ti >= 0;
};
const describe = (el) => {
  if (!el || el.nodeType !== 1) return null;
  const tag = el.tagName.toLowerCase();
  const role = (el.getAttribute("role") || "").trim().toLowerCase();
  const rawText = el.innerText || el.textContent || "";
  const text = rawText.trim().replace(/\s+/g, " ").slice(0, 120);
  return {
    selector: selectorFor(el),
    id: el.id || "",
    tag,
    role,
    text,
    tabindex_attr: el.getAttribute("tabindex"),
    in_dialog: !!el.closest('[role="dialog"], [role="alertdialog"], dialog'),
  };
};
"""

FOCUS_ORDER_JS = "() => {" + _JS_HELPERS + r"""
  const items = [];
  const all = Array.from(document.querySelectorAll("*"));
  for (let domIndex = 0; domIndex < all.length; domIndex += 1) {
    const el = all[domIndex];
    if (!isTabbable(el)) continue;
    const info = describe(el);
    const raw = el.getAttribute("tabindex");
    const parsed = raw === null ? null : parseInt(raw, 10);
    items.push({
      ...info,
      dom_order_index: domIndex,
      tabindex_value: parsed,
      positive: parsed !== null && parsed > 0,
    });
  }
  const positiveItems = items.filter((item) => item.positive).sort((a, b) => {
    if (a.tabindex_value !== b.tabindex_value) return a.tabindex_value - b.tabindex_value;
    return a.dom_order_index - b.dom_order_index;
  });
  const normalItems = items.filter((item) => !item.positive);
  const focusOrder = positiveItems.concat(normalItems);
  const results = [];
  for (const positive of positiveItems) {
    const earlierNormal = normalItems.filter(
      (item) => item.dom_order_index < positive.dom_order_index
    );
    if (!earlierNormal.length) continue;
    results.push({
      selector: positive.selector,
      id: positive.id,
      tag: positive.tag,
      role: positive.role,
      text: positive.text,
      tabindex_attr: positive.tabindex_attr,
      tabindex_value: positive.tabindex_value,
      dom_order_index: positive.dom_order_index,
      focus_index: focusOrder.indexOf(positive),
      preceding_normal_selectors: earlierNormal.map((item) => item.selector),
    });
  }
  return results;
}"""

TABBABLES_JS = "() => {" + _JS_HELPERS + r"""
  const items = [];
  const all = Array.from(document.querySelectorAll("*"));
  for (let domIndex = 0; domIndex < all.length; domIndex += 1) {
    const el = all[domIndex];
    if (!isTabbable(el)) continue;
    const info = describe(el);
    const rect = el.getBoundingClientRect();
    items.push({
      ...info,
      dom_order_index: domIndex,
      rect: {
        top: rect.top,
        left: rect.left,
        right: rect.right,
        bottom: rect.bottom,
        width: rect.width,
        height: rect.height,
      },
    });
  }
  return items;
}"""

ACTIVE_INFO_JS = "() => {" + _JS_HELPERS + r"""
  const el = document.activeElement;
  if (!el) return null;
  return describe(el);
}"""

DIALOGS_JS = "() => {" + _JS_HELPERS + r"""
  const dialogSelector = '[role="dialog"], [role="alertdialog"], dialog';
  const dialogs = Array.from(document.querySelectorAll(dialogSelector));
  const visible = (el) => isRendered(el) && !isAriaHidden(el);
  const dialogInfos = dialogs.map((el) => {
    const info = describe(el);
    info.visible = visible(el);
    return info;
  });
  const dialogIds = new Set(dialogs.map((el) => el.id).filter(Boolean));
  const triggers = [];
  const candidates = Array.from(document.querySelectorAll(
    'button, a[href], [role="button"], input[type="button"], input[type="submit"]'
  ));
  for (const el of candidates) {
    if (!isRendered(el) || isDisabled(el)) continue;
    if (el.closest('[role="dialog"], dialog')) continue;
    const haspopup = (el.getAttribute("aria-haspopup") || "").trim().toLowerCase();
    const controls = (el.getAttribute("aria-controls") || "").split(/\s+/).filter(Boolean);
    const targetAttr = (
      el.getAttribute("data-dialog-target") ||
      el.getAttribute("data-opens-dialog") ||
      el.getAttribute("data-open-dialog") ||
      el.getAttribute("data-accesslens-dialog-trigger") ||
      ""
    ).trim();
    const controlsDialog = controls.some((id) => dialogIds.has(id));
    const isTrigger = (
      ["dialog", "alertdialog", "true"].includes(haspopup) ||
      controlsDialog ||
      !!targetAttr ||
      el.hasAttribute("data-accesslens-dialog-trigger")
    );
    if (!isTrigger) continue;
    let targetSelector = "";
    const targetId = controls.find((id) => dialogIds.has(id)) || targetAttr.replace(/^#/, "");
    if (targetId) {
      const target = document.getElementById(targetId);
      if (target) targetSelector = selectorFor(target);
    }
    if (!targetSelector && targetAttr) {
      try {
        const target = document.querySelector(targetAttr);
        if (target) targetSelector = selectorFor(target);
      } catch (error) {}
    }
    if (!targetSelector) {
      const hiddenDialog = dialogs.find((dialog) => !visible(dialog));
      if (hiddenDialog) targetSelector = selectorFor(hiddenDialog);
    }
    const info = describe(el);
    info.haspopup = haspopup;
    info.target_selector = targetSelector;
    triggers.push(info);
  }
  const candidates_fallback = Array.from(document.querySelectorAll('button, a[href]'))
    .filter((el) => isRendered(el) && !isDisabled(el) && !el.closest('[role="dialog"], dialog'))
    .slice(0, 5)
    .map((el) => describe(el));
  return {dialogs: dialogInfos, triggers: triggers, candidates: candidates_fallback};
}"""

VISIBLE_DIALOGS_JS = "() => {" + _JS_HELPERS + r"""
  return Array.from(document.querySelectorAll(
    '[role="dialog"], [role="alertdialog"], dialog'
  )).filter((el) => isRendered(el) && !isAriaHidden(el)).map((el) => selectorFor(el));
}"""

DIALOG_VISIBLE_JS = "(selector) => {" + _JS_HELPERS + r"""
  const el = document.querySelector(selector);
  if (!el) return false;
  return isRendered(el) && !isAriaHidden(el);
}"""

DIALOG_FOCUS_JS = "(selector) => {" + _JS_HELPERS + r"""
  const dialog = document.querySelector(selector);
  const active = document.activeElement;
  return {
    inside: !!(dialog && active && (dialog === active || dialog.contains(active))),
    active: describe(active),
  };
}"""

CLOSE_CONTROL_JS = "(selector) => {" + _JS_HELPERS + r"""
  const dialog = document.querySelector(selector);
  if (!dialog) return null;
  const nodes = Array.from(dialog.querySelectorAll(
    'button, [role="button"], input[type="button"]'
  )).filter((el) => isRendered(el) && !isDisabled(el) && el.tabIndex >= 0);
  const match = nodes.find((el) => {
    const text = (el.innerText || el.textContent || "").trim();
    const label = (el.getAttribute("aria-label") || "").trim();
    if (el.hasAttribute("data-close-dialog") || el.hasAttribute("data-dialog-close")) {
      return true;
    }
    if (/^(close|cancel|dismiss|×|x)$/i.test(text)) return true;
    return /close/i.test(label);
  });
  if (!match) return null;
  const info = describe(match);
  info.close_text = (match.innerText || match.textContent || "").trim().slice(0, 80);
  return info;
}"""

FORMS_INFO_JS = "() => {" + _JS_HELPERS + r"""
  const forms = Array.from(document.querySelectorAll("form")).filter((form) => isRendered(form));
  const out = [];
  for (const form of forms) {
    const controls = Array.from(form.querySelectorAll(
      'input:not([type="hidden"]), select, textarea'
    )).filter((el) => isRendered(el)).length;
    const submit = Array.from(form.querySelectorAll(
      'button, input[type="submit"], input[type="image"]'
    )).find((el) => {
      if (!isRendered(el) || isDisabled(el)) return false;
      const tag = el.tagName.toLowerCase();
      if (tag === "button") {
        return ((el.getAttribute("type") || "submit").trim().toLowerCase()) === "submit";
      }
      return ((el.getAttribute("type") || "").trim().toLowerCase()) === "submit";
    });
    if (!controls || !submit) continue;
    const info = describe(form);
    info.control_count = controls;
    info.submit_selector = selectorFor(submit);
    out.push(info);
  }
  return out;
}"""

FORM_SNAPSHOT_JS = "(formSelector) => {" + _JS_HELPERS + r"""
  const form = document.querySelector(formSelector);
  if (!form) return null;
  const textOf = (el) => {
    if (!el || !isRendered(el)) return "";
    return (el.innerText || el.textContent || "").trim().replace(/\s+/g, " ");
  };
  const controls = Array.from(form.querySelectorAll(
    'input, select, textarea'
  )).filter((el) => {
    if ((el.getAttribute("type") || "text").trim().toLowerCase() === "hidden") return false;
    return isRendered(el);
  });
  const states = controls.map((el) => {
    const descIds = (el.getAttribute("aria-describedby") || "").split(/\s+/).filter(Boolean);
    const errIds = (el.getAttribute("aria-errormessage") || "").split(/\s+/).filter(Boolean);
    const described = descIds.map((id) => textOf(document.getElementById(id))).join(" ").trim();
    const err = errIds.map((id) => textOf(document.getElementById(id))).join(" ").trim();
    return {
      selector: selectorFor(el),
      id: el.id || "",
      aria_invalid: (el.getAttribute("aria-invalid") || "").trim().toLowerCase(),
      described_text: described,
      errormessage_text: err,
    };
  });
  const liveText = Array.from(form.querySelectorAll(
    '[role="alert"], [role="status"], [aria-live]'
  )).map((el) => textOf(el)).join(" | ");
  return {
    form_text: textOf(form),
    body_text: textOf(document.body),
    controls: states,
    alerts_text: liveText,
  };
}"""

DYNAMIC_CONTROLS_JS = "() => {" + _JS_HELPERS + r"""
  const safeText = /^(show|hide|load|refresh|update|toggle|expand|collapse|next|previous|more|less)\b/i;
  const nodes = Array.from(document.querySelectorAll('button, [role="button"]'));
  const out = [];
  const seen = new Set();
  for (const el of nodes) {
    if (el.tagName.toLowerCase() !== "button") continue;
    if (!isRendered(el) || isDisabled(el)) continue;
    const form = el.closest("form");
    const type = (el.getAttribute("type") || "button").trim().toLowerCase();
    if (type !== "button" && form) continue;
    const text = (el.innerText || el.textContent || "").trim();
    const isSafe = el.hasAttribute("data-safe-interaction") || safeText.test(text);
    if (!isSafe) continue;
    const info = describe(el);
    if (seen.has(info.selector)) continue;
    seen.add(info.selector);
    out.push(info);
  }
  return out;
}"""

DYNAMIC_SNAPSHOT_JS = "() => {" + _JS_HELPERS + r"""
  const liveRoots = new Set(Array.from(document.querySelectorAll(
    '[aria-live]:not([aria-live="off"]), [role="status"], [role="log"], [role="alert"]'
  )));
  const inLive = (el) => {
    for (let node = el; node; node = node.parentElement) {
      if (liveRoots.has(node)) return true;
    }
    return false;
  };
  const map = {};
  for (const el of Array.from(document.querySelectorAll("*"))) {
    if (!isRendered(el) || inLive(el)) continue;
    const text = Array.from(el.childNodes)
      .filter((node) => node.nodeType === 3)
      .map((node) => (node.textContent || "").trim())
      .filter(Boolean)
      .join(" ");
    if (!text) continue;
    map[selectorFor(el)] = text.replace(/\s+/g, " ").slice(0, 200);
  }
  return map;
}"""

ACTIVE_IN_CHANGED_JS = "(selectors) => {" + _JS_HELPERS + r"""
  const active = document.activeElement;
  if (!active) return false;
  for (const selector of selectors) {
    try {
      const el = document.querySelector(selector);
      if (el && (el === active || el.contains(active) || active.contains(el))) {
        return true;
      }
    } catch (error) {}
  }
  return false;
}"""

SUBMIT_GUARD_JS = r"""
() => {
  if (!window.__accesslensSubmitGuard) {
    window.__accesslensSubmitGuard = true;
    document.addEventListener("submit", (event) => {
      event.preventDefault();
    }, true);
  }
}
"""

FOCUS_STYLE_JS = "(selector) => {" + _JS_HELPERS + r"""
  const el = document.querySelector(selector);
  if (!el) return null;
  const style = getComputedStyle(el);
  const rect = el.getBoundingClientRect();
  const snapshot = {
    outline_style: style.outlineStyle,
    outline_width: style.outlineWidth,
    outline_color: style.outlineColor,
    box_shadow: style.boxShadow,
    border_top: style.borderTopColor + "|" + style.borderTopWidth + "|" + style.borderTopStyle,
    border_bottom: style.borderBottomColor + "|" + style.borderBottomWidth + "|" + style.borderBottomStyle,
    border_left: style.borderLeftColor + "|" + style.borderLeftWidth + "|" + style.borderLeftStyle,
    border_right: style.borderRightColor + "|" + style.borderRightWidth + "|" + style.borderRightStyle,
    background_color: style.backgroundColor,
    color: style.color,
    text_decoration: style.textDecorationLine,
  };
  const width = Math.max(rect.width, 1);
  const height = Math.max(rect.height, 1);
  const area = width * height;
  const overlays = [];
  let maxCoverage = 0;
  for (const node of Array.from(document.querySelectorAll("*"))) {
    if (node === el || el.contains(node) || node.contains(el)) continue;
    if (!isRendered(node)) continue;
    const pos = getComputedStyle(node).position;
    if (pos !== "fixed" && pos !== "sticky") continue;
    const other = node.getBoundingClientRect();
    const overlapWidth = Math.max(0, Math.min(rect.right, other.right) - Math.max(rect.left, other.left));
    const overlapHeight = Math.max(0, Math.min(rect.bottom, other.bottom) - Math.max(rect.top, other.top));
    const coverage = (overlapWidth * overlapHeight) / area;
    if (coverage > 0.05) {
      overlays.push({selector: selectorFor(node), coverage: Math.round(coverage * 100) / 100});
      if (coverage > maxCoverage) maxCoverage = coverage;
    }
  }
  const cx = rect.left + rect.width / 2;
  const cy = rect.top + rect.height / 2;
  let topmost = null;
  let topmostIsOverlay = false;
  if (rect.width > 0 && rect.height > 0) {
    const stack = document.elementsFromPoint(cx, cy);
    topmost = stack.length ? selectorFor(stack[0]) : null;
    const cover = stack.find((node) => {
      if (node === el || el.contains(node) || node.contains(el)) return false;
      const pos = getComputedStyle(node).position;
      return pos === "fixed" || pos === "sticky";
    });
    topmostIsOverlay = !!cover && !!stack.length && stack.indexOf(cover) < stack.findIndex(
      (node) => node === el || el.contains(node) || node.contains(el)
    );
  }
  return {
    selector,
    style: snapshot,
    rect: {top: rect.top, left: rect.left, right: rect.right, bottom: rect.bottom, width: rect.width, height: rect.height},
    viewport: {width: window.innerWidth, height: window.innerHeight},
    overlay_coverage: Math.round(maxCoverage * 100) / 100,
    overlays,
    topmost_at_center: topmost,
    topmost_is_overlay: topmostIsOverlay,
    outside_viewport: rect.right <= 0 || rect.left >= window.innerWidth || rect.bottom <= 0 || rect.top >= window.innerHeight,
    rect_present: rect.width > 0 && rect.height > 0,
  };
}"""

UNFOCUSED_STYLES_JS = "(selectors) => {" + _JS_HELPERS + r"""
  const active = document.activeElement;
  if (active && active !== document.body && typeof active.blur === "function") active.blur();
  const out = {};
  for (const selector of selectors) {
    const el = document.querySelector(selector);
    if (!el) continue;
    const style = getComputedStyle(el);
    out[selector] = {
      outline_style: style.outlineStyle,
      outline_width: style.outlineWidth,
      outline_color: style.outlineColor,
      box_shadow: style.boxShadow,
      border_top: style.borderTopColor + "|" + style.borderTopWidth + "|" + style.borderTopStyle,
      border_bottom: style.borderBottomColor + "|" + style.borderBottomWidth + "|" + style.borderBottomStyle,
      border_left: style.borderLeftColor + "|" + style.borderLeftWidth + "|" + style.borderLeftStyle,
      border_right: style.borderRightColor + "|" + style.borderRightWidth + "|" + style.borderRightStyle,
      background_color: style.backgroundColor,
      color: style.color,
      text_decoration: style.textDecorationLine,
    };
  }
  return out;
}"""


def _parse_rgb(value: Any) -> tuple[int, int, int] | None:
    import re

    match = re.search(r"rgba?\((\d+),\s*(\d+),\s*(\d+)", str(value or ""))
    if not match:
        return None
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def _contrast_ratio(first: tuple[int, int, int], second: tuple[int, int, int]) -> float:
    def _lum(rgb: tuple[int, int, int]) -> float:
        channels = []
        for channel in rgb:
            value = channel / 255.0
            channels.append(value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4)
        return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]

    l1, l2 = _lum(first), _lum(second)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


# ---------------------------------------------------------------------------
# Result model and conversions
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class InteractionScanResult:
    findings: list[Finding] = field(default_factory=list)
    suppressed_duplicates: list[Finding] = field(default_factory=list)
    clusters: list[FindingCluster] = field(default_factory=list)
    page_used: bool = False
    checks: dict[str, dict[str, Any]] = field(default_factory=dict)
    uncertainties: list[str] = field(default_factory=list)
    visual_findings: list[Finding] = field(default_factory=list)
    visual_checks: dict[str, dict[str, Any]] = field(default_factory=dict)
    visual_uncertainties: list[str] = field(default_factory=list)

    @property
    def confirmed_findings(self) -> list[Finding]:
        return [finding for finding in self.findings if finding.confirmed_failure]

    @property
    def manual_review_findings(self) -> list[Finding]:
        return [finding for finding in self.findings if finding.manual_review_required]

    def counts_by_rule(self) -> dict[str, dict[str, Any]]:
        summary: dict[str, dict[str, Any]] = {}
        for rule_id in INTERACTION_RULES:
            summary[rule_id] = {
                "confirmed_findings": 0,
                "manual_review_findings": 0,
                "duplicates_suppressed": 0,
                "confidence_tiers": {},
            }
        for finding in list(self.findings) + list(self.suppressed_duplicates):
            entry = summary.setdefault(
                finding.rule_id,
                {
                    "confirmed_findings": 0,
                    "manual_review_findings": 0,
                    "duplicates_suppressed": 0,
                    "confidence_tiers": {},
                },
            )
            if finding in self.suppressed_duplicates:
                entry["duplicates_suppressed"] += 1
                continue
            if finding.confirmed_failure:
                entry["confirmed_findings"] += 1
            if finding.manual_review_required:
                entry["manual_review_findings"] += 1
            tiers = entry["confidence_tiers"]
            tiers[finding.confidence] = tiers.get(finding.confidence, 0) + 1
        return summary

    def visual_counts_by_rule(self) -> dict[str, dict[str, Any]]:
        summary: dict[str, dict[str, Any]] = {}
        for rule_id in VISUAL_FOCUS_RULES:
            summary[rule_id] = {
                "confirmed_findings": 0,
                "manual_review_findings": 0,
                "confidence_tiers": {},
            }
        for finding in self.visual_findings:
            entry = summary.setdefault(
                finding.rule_id,
                {"confirmed_findings": 0, "manual_review_findings": 0, "confidence_tiers": {}},
            )
            if finding.confirmed_failure:
                entry["confirmed_findings"] += 1
            if finding.manual_review_required:
                entry["manual_review_findings"] += 1
            tiers = entry["confidence_tiers"]
            tiers[finding.confidence] = tiers.get(finding.confidence, 0) + 1
        return summary

    def to_run_payload(self) -> dict[str, Any]:
        return {
            "page_used": self.page_used,
            "checks": {key: dict(value) for key, value in sorted(self.checks.items())},
            "uncertainties": list(self.uncertainties),
            "findings": [serialize_finding(finding) for finding in self.findings],
            "duplicates_suppressed": [
                serialize_finding(finding) for finding in self.suppressed_duplicates
            ],
            "counts_by_rule": self.counts_by_rule(),
            "visual_focus": {
                "checks": {
                    key: dict(value) for key, value in sorted(self.visual_checks.items())
                },
                "uncertainties": list(self.visual_uncertainties),
                "findings": [
                    serialize_finding(finding) for finding in self.visual_findings
                ],
                "counts_by_rule": self.visual_counts_by_rule(),
            },
        }


def _base_checks() -> dict[str, dict[str, Any]]:
    return {
        rule_id: {"status": "not_run", "note": None, "probe_count": 0}
        for rule_id in INTERACTION_RULES
    }


def _visual_base_checks() -> dict[str, dict[str, Any]]:
    return {
        rule_id: {"status": "not_run", "note": None, "probe_count": 0}
        for rule_id in VISUAL_FOCUS_RULES
    }


def interaction_manual_review_summary(result: InteractionScanResult) -> list[str]:
    lines: list[str] = []
    for finding in result.manual_review_findings:
        evidence = finding.dom_evidence or {}
        selector = evidence.get("selector") or finding.node_key
        lines.append(
            f"{finding.rule_id} on {selector} (confidence={finding.confidence}, manual review)"
        )
    return lines


def interaction_finding_to_benchmark_finding(finding: Finding) -> dict[str, Any]:
    """Convert one interaction Finding into the runner's finding shape."""
    evidence = finding.dom_evidence or {}
    selector = str(evidence.get("selector") or "")
    node_key = finding.node_key or selector
    kind = "manual_review" if finding.manual_review_required else "violation"
    return {
        "rule_id": finding.scored_rule_id or finding.rule_id,
        "interaction_rule_id": finding.rule_id,
        "node_id": node_key or None,
        "node": node_key or selector or None,
        "kind": kind,
        "selector": selector,
        "target": [selector] if selector else [],
        "help": INTERACTION_RULE_TITLES.get(finding.rule_id, finding.rule_id),
        "failure_summary": finding_summary(finding),
        "source": finding.source,
        "confidence": finding.confidence,
        "uncertainty": finding.uncertainty,
        "manual_review_required": finding.manual_review_required,
        "duplicate_of": list(finding.duplicate_of),
        "wcag_criterion": finding.wcag_criterion,
        "dom_evidence": finding.dom_evidence,
        "supporting_observations": list(finding.supporting_observations),
    }


def _draft_for_interaction_rule(rule_id: str, findings: list[Finding]) -> IssueDraft:
    interaction_rules = sorted({finding.rule_id for finding in findings})
    interaction_rule = interaction_rules[0] if interaction_rules else rule_id
    nodes: list[NodeDraft] = []
    selectors: list[str] = []
    observations: list[str] = []
    for finding in findings:
        evidence = finding.dom_evidence or {}
        selector = str(evidence.get("selector") or "")
        target = [selector] if selector else []
        if target:
            selectors.extend(target)
        nodes.append(
            NodeDraft(
                target=target,
                html_snippet="",
                failure_summary=finding_summary(finding)[:1000],
            )
        )
        summary = finding_summary(finding)
        if summary:
            observations.append(summary)
    if not nodes:
        nodes = [NodeDraft(target=[], html_snippet="", failure_summary="")]
    impact = (
        "serious"
        if any(f.severity_tier in {"serious", "critical"} for f in findings)
        else "moderate"
    )
    default_description = (
        "Playwright visual-focus probe observed this element while moving "
        "through the page with the keyboard."
    )
    description = (
        f"{INTERACTION_RULE_DESCRIPTIONS.get(interaction_rule, default_description)} "
        f"Interaction rule: {interaction_rule}. Source: {INTERACTION_SOURCE}. "
        f"Confidence: {findings[0].confidence}. "
        f"WCAG criterion: {findings[0].wcag_criterion}. "
        + " ".join(dict.fromkeys(observations))
    ).strip()
    return IssueDraft(
        rule_id=rule_id,
        impact=impact,
        principle=principle_for(rule_id),
        title=TITLES_BY_RULE.get(interaction_rule, rule_id),
        description=description[:2000],
        help_url="",
        wcag_tags=list(
            WCAG_TAGS_BY_RULE.get(interaction_rule)
            or INTERACTION_WCAG_TAGS.get(interaction_rule, [])
        ),
        fingerprint=fingerprint_for(rule_id, selectors or [rule_id]),
        nodes=nodes,
    )


def interaction_issue_drafts(result: InteractionScanResult) -> list[IssueDraft]:
    """Convert confirmed interaction findings into issue drafts for the API."""
    grouped: dict[str, list[Finding]] = {}
    for finding in result.confirmed_findings:
        key = finding.scored_rule_id or finding.rule_id
        grouped.setdefault(key, []).append(finding)
    return [
        _draft_for_interaction_rule(rule_id, grouped[rule_id])
        for rule_id in sorted(grouped)
    ]


def visual_focus_issue_drafts(result: InteractionScanResult) -> list[IssueDraft]:
    """Convert confirmed visual-focus findings into issue drafts for the API."""
    grouped: dict[str, list[Finding]] = {}
    for finding in result.visual_findings:
        if not finding.confirmed_failure:
            continue
        grouped.setdefault(finding.rule_id, []).append(finding)
    return [
        _draft_for_interaction_rule(rule_id, grouped[rule_id])
        for rule_id in sorted(grouped)
    ]


def visual_focus_manual_review_summary(result: InteractionScanResult) -> list[str]:
    lines: list[str] = []
    for finding in result.visual_findings:
        if not finding.manual_review_required:
            continue
        evidence = finding.dom_evidence or {}
        selector = evidence.get("selector") or finding.node_key
        lines.append(
            f"{finding.rule_id} on {selector} (confidence={finding.confidence}, manual review)"
        )
    return lines


def _interaction_selector(finding: Finding) -> str:
    evidence = finding.dom_evidence or {}
    selector = evidence.get("selector")
    if isinstance(selector, str) and selector.strip():
        return selector.strip()
    target_id = evidence.get("target_id")
    if isinstance(target_id, str) and target_id.strip():
        return f"#{target_id.strip()}"
    return ""


def _interaction_target_key(finding: Finding) -> str:
    evidence = finding.dom_evidence or {}
    for field_name in ("target_id", "trigger_id"):
        value = evidence.get(field_name)
        if isinstance(value, str) and value.strip():
            return value.strip()
    selector = _interaction_selector(finding)
    if selector:
        return id_from_selector(selector) or selector
    return finding.node_key or ""


async def _resolve_axe_ids(page: Any, axe_findings: list[dict[str, Any]]) -> dict[str, str | None]:
    selectors: list[str] = []
    for item in axe_findings:
        if not isinstance(item, dict):
            continue
        node = item.get("node_id") or item.get("node")
        if isinstance(node, str) and node.strip():
            continue
        selector = item.get("selector")
        if not selector:
            target = item.get("target")
            if isinstance(target, list):
                selector = next((part for part in target if isinstance(part, str)), None)
        if (
            isinstance(selector, str)
            and selector.strip()
            and not selector.strip().startswith("#")
        ):
            selectors.append(selector.strip())
    if not selectors:
        return {}
    try:
        resolved = await resolve_selectors_to_ids(page, selectors)
    except Exception:
        return {}
    return {selector: node_id for selector, node_id in zip(selectors, resolved)}


# ---------------------------------------------------------------------------
# Collector
# ---------------------------------------------------------------------------

async def collect_interaction_scan(
    page: Any | None,
    document: str,
    axe_findings: list[dict[str, Any]] | None = None,
) -> InteractionScanResult:
    """Run all interaction probes against a fresh copy of ``document``."""
    checks = _base_checks()
    visual_checks = _visual_base_checks()
    uncertainties: list[str] = []
    visual_uncertainties: list[str] = []
    raw_findings: list[Finding] = []
    visual_findings: list[Finding] = []
    axe_list = list(axe_findings or [])

    if page is None:
        for entry in checks.values():
            entry["status"] = "skipped"
            entry["note"] = "No rendered page was supplied."
        for entry in visual_checks.values():
            entry["status"] = "skipped"
            entry["note"] = "No rendered page was supplied."
        return InteractionScanResult(
            page_used=False,
            checks=checks,
            uncertainties=[
                "No rendered page was supplied; Playwright interaction checks did not run."
            ],
            visual_checks=visual_checks,
            visual_uncertainties=[
                "No rendered page was supplied; visual focus checks did not run."
            ],
        )

    async def load_fresh() -> None:
        await page.set_content(document or "", wait_until="load")
        await page.wait_for_timeout(40)

    try:
        await load_fresh()
        resolved_ids = await _resolve_axe_ids(page, axe_list)
    except Exception as exc:  # noqa: BLE001 - keep the scan alive with uncertainty
        message = (
            "Playwright interaction checks could not load the captured document "
            f"({type(exc).__name__})."
        )
        for entry in checks.values():
            entry["status"] = "failed"
            entry["note"] = message
        return InteractionScanResult(
            page_used=False, checks=checks, uncertainties=[message]
        )

    # -- focus order -----------------------------------------------------
    try:
        await load_fresh()
        focus_evidence = await page.evaluate(FOCUS_ORDER_JS)
        tabbable_info = await page.evaluate(TABBABLES_JS)
        tabbable_info = [
            item for item in (tabbable_info or []) if isinstance(item, dict)
        ]
        checks["interaction-focus-order"]["status"] = "ran"
        checks["interaction-focus-order"]["probe_count"] = 1
        # Record the real keyboard order. Claims are confirmed only when the
        # observed Tab sequence shows the order change, not from DOM alone.
        actual_order: list[str] = []
        if tabbable_info:
            await page.evaluate(
                "() => { const el = document.activeElement; if (el && el.blur) el.blur(); window.focus(); }"
            )
            focus_presses = min(max(len(tabbable_info) + 3, 6), 40)
            for _ in range(focus_presses):
                await page.keyboard.press("Tab")
                info = await page.evaluate(ACTIVE_INFO_JS)
                if isinstance(info, dict) and info.get("selector"):
                    selector = str(info["selector"])
                    if selector not in actual_order:
                        actual_order.append(selector)
        checks["interaction-focus-order"]["note"] = (
            f"Pressed Tab {min(max(len(tabbable_info) + 3, 6), 40)} time(s); "
            f"observed {len(actual_order)} unique focus stop(s)."
        )
        order_index = {selector: index for index, selector in enumerate(actual_order)}
        tabbable_selectors = {
            str(item.get("selector") or "") for item in tabbable_info if item.get("selector")
        }
        visual_mismatch_reported: set[str] = set()
        for item in focus_evidence or []:
            if not isinstance(item, dict):
                continue
            selector = str(item.get("selector") or "")
            target_id = str(item.get("id") or "")
            earlier = [
                str(entry)
                for entry in (item.get("preceding_normal_selectors") or [])
                if entry
            ]
            observed_before: list[str] = []
            if selector in order_index:
                for normal in earlier:
                    if normal in order_index and order_index[selector] < order_index[normal]:
                        observed_before.append(normal)
            if actual_order and actual_order != [] and observed_before:
                raw_findings.append(
                    make_interaction_finding(
                        rule_id="interaction-focus-order",
                        selector=selector,
                        target_id=target_id,
                        node_key=target_id or selector,
                        dom_evidence={
                            "selector": selector,
                            "target_id": target_id,
                            "tag": item.get("tag"),
                            "text": item.get("text"),
                            "tabindex": item.get("tabindex_value"),
                            "tabindex_attr": item.get("tabindex_attr"),
                            "dom_order_index": item.get("dom_order_index"),
                            "focus_index": item.get("focus_index"),
                            "preceding_normal_selectors": earlier,
                            "observed_keyboard_order": actual_order,
                            "observed_before_normal_selectors": observed_before,
                            "cause": "positive-tabindex-before-normal",
                        },
                        supporting_observations=[
                            f"Element has tabindex={item.get('tabindex_value')}, which moves it "
                            "ahead of earlier focusable element(s) in document order.",
                            "Observed Tab order reached " + selector + " before "
                            + ", ".join(observed_before[:5]) + ".",
                            "Earlier normal-order element(s): " + ", ".join(earlier[:5]) + ".",
                        ],
                        confidence="high",
                        manual_review_required=False,
                    )
                )
            elif not actual_order:
                raw_findings.append(
                    make_interaction_finding(
                        rule_id="interaction-focus-order",
                        selector=selector,
                        target_id=target_id,
                        node_key=target_id or selector,
                        dom_evidence={
                            "selector": selector,
                            "target_id": target_id,
                            "tabindex": item.get("tabindex_value"),
                            "preceding_normal_selectors": earlier,
                            "cause": "positive-tabindex-before-normal",
                        },
                        supporting_observations=[
                            f"Element has tabindex={item.get('tabindex_value')} and appears "
                            "before earlier normal-order elements in document order.",
                            "Actual keyboard navigation could not be observed, so the order "
                            "change is not confirmed.",
                        ],
                        confidence="low",
                        uncertainty=(
                            "No Tab stop was observed; positive tabindex is present but the "
                            "actual focus order change could not be confirmed."
                        ),
                        manual_review_required=True,
                    )
                )

        # Visual order vs actual keyboard order. This is a manual-review signal:
        # layout can reorder content without creating a WCAG failure on its own.
        rect_by_selector = {
            str(item.get("selector") or ""): item.get("rect")
            for item in tabbable_info
            if item.get("selector") and isinstance(item.get("rect"), dict)
        }
        positive_selectors = {
            str(item.get("selector") or "")
            for item in (focus_evidence or [])
            if isinstance(item, dict)
        }
        observed_stops = [value for value in actual_order if value in tabbable_selectors]
        for first, second in zip(observed_stops, observed_stops[1:]):
            if first in positive_selectors or second in positive_selectors:
                continue
            if second in visual_mismatch_reported:
                continue
            a = rect_by_selector.get(first)
            b = rect_by_selector.get(second)
            if not a or not b or not a.get("width") or not b.get("width"):
                continue
            same_row = min(a["bottom"], b["bottom"]) - max(a["top"], b["top"]) > 4
            visually_before = (
                (same_row and b["right"] <= a["left"] + 4)
                or b["bottom"] <= a["top"] + 4
            )
            if not visually_before:
                continue
            visual_mismatch_reported.add(second)
            second_info = next(
                (item for item in tabbable_info if str(item.get("selector") or "") == second),
                {},
            )
            raw_findings.append(
                make_interaction_finding(
                    rule_id="interaction-focus-order",
                    selector=second,
                    target_id=str(second_info.get("id") or ""),
                    node_key=str(second_info.get("id") or second),
                    dom_evidence={
                        "selector": second,
                        "target_id": str(second_info.get("id") or ""),
                        "previous_focus_stop": first,
                        "observed_keyboard_order": observed_stops,
                        "previous_rect": a,
                        "current_rect": b,
                        "cause": "visual-order-mismatch",
                    },
                    supporting_observations=[
                        f"Tab moved from {first} to {second}, while {second} is visually "
                        f"before {first}.",
                        "Layout-driven visual reordering is not automatically a WCAG failure; "
                        "manual review decides whether the reading order is confusing.",
                    ],
                    confidence="low",
                    uncertainty=(
                        "Focus order differs from visual position without a positive tabindex; "
                        "this needs manual review."
                    ),
                    manual_review_required=True,
                )
            )
    except Exception as exc:  # noqa: BLE001
        checks["interaction-focus-order"]["status"] = "failed"
        checks["interaction-focus-order"]["note"] = f"Probe failed: {type(exc).__name__}"
        uncertainties.append(
            f"interaction-focus-order could not complete ({type(exc).__name__})."
        )

    # -- keyboard trap ---------------------------------------------------
    try:
        await load_fresh()
        tabbables = await page.evaluate(TABBABLES_JS)
        tabbables = [item for item in (tabbables or []) if isinstance(item, dict)]
        checks["interaction-keyboard-trap"]["status"] = "ran"
        checks["interaction-keyboard-trap"]["probe_count"] = 1
        if tabbables:
            await page.evaluate(
                "() => { const el = document.activeElement; if (el && el.blur) el.blur(); window.focus(); }"
            )
            presses = min(max(len(tabbables) + 5, 6), 60)
            sequence: list[dict[str, Any]] = []
            for _ in range(presses):
                await page.keyboard.press("Tab")
                info = await page.evaluate(ACTIVE_INFO_JS)
                if isinstance(info, dict) and info.get("selector"):
                    sequence.append(info)
            trap = detect_keyboard_trap(sequence, tabbables)
            checks["interaction-keyboard-trap"]["note"] = (
                f"Pressed Tab {presses} time(s) across {len(tabbables)} tabbable element(s); "
                + ("focus cycle detected." if trap else "no trap cycle detected.")
            )
            if trap:
                cycle = [str(item) for item in trap.get("cycle") or []]
                unreachable = [str(item) for item in trap.get("unreachable") or []]
                cycle_info = trap.get("cycle_info") or []
                first = cycle_info[0] if cycle_info else {}
                selector = cycle[0] if cycle else str(first.get("selector") or "")
                target_id = str(first.get("id") or "")
                raw_findings.append(
                    make_interaction_finding(
                        rule_id="interaction-keyboard-trap",
                        selector=selector,
                        target_id=target_id,
                        node_key=target_id or selector,
                        dom_evidence={
                            "selector": selector,
                            "target_id": target_id,
                            "cycle": cycle,
                            "unreachable_tabbables": unreachable,
                            "sequence": trap.get("sequence"),
                            "tabbable_count": trap.get("tabbable_count"),
                        },
                        supporting_observations=[
                            "Tab focus repeated inside this cycle: " + ", ".join(cycle) + ".",
                            "Tab never reached other tabbable element(s): "
                            + ", ".join(unreachable[:5])
                            + ".",
                        ],
                        confidence="high",
                        manual_review_required=False,
                    )
                )
        else:
            checks["interaction-keyboard-trap"]["note"] = (
                "No tabbable elements were present; trap check had nothing to probe."
            )
    except Exception as exc:  # noqa: BLE001
        checks["interaction-keyboard-trap"]["status"] = "failed"
        checks["interaction-keyboard-trap"]["note"] = f"Probe failed: {type(exc).__name__}"
        uncertainties.append(
            f"interaction-keyboard-trap could not complete ({type(exc).__name__})."
        )

    # -- dialogs, Escape, focus restoration -----------------------------
    try:
        await load_fresh()
        snapshot = await page.evaluate(DIALOGS_JS)
        snapshot = snapshot if isinstance(snapshot, dict) else {}
        dialogs = [
            item for item in (snapshot.get("dialogs") or []) if isinstance(item, dict)
        ]
        triggers = [
            item for item in (snapshot.get("triggers") or []) if isinstance(item, dict)
        ]
        explicit_selectors = {
            str(item.get("selector") or "") for item in triggers
        }
        for candidate in snapshot.get("candidates") or []:
            if not isinstance(candidate, dict):
                continue
            selector = str(candidate.get("selector") or "")
            if not selector or selector in explicit_selectors:
                continue
            fallback = dict(candidate)
            fallback["target_selector"] = ""
            triggers.append(fallback)
        for rule_id in (
            "interaction-dialog-focus",
            "interaction-escape-close",
            "interaction-focus-restoration",
        ):
            checks[rule_id]["status"] = "ran"

        visible_initial = [
            item for item in dialogs if item.get("visible") and item.get("selector")
        ]
        for dialog in visible_initial[:10]:
            selector = str(dialog.get("selector") or "")
            target_id = str(dialog.get("id") or "")
            uncertainty = (
                "Dialog is visible on initial load with no observable open transition; "
                "initial focus management could not be confirmed."
            )
            raw_findings.append(
                make_interaction_finding(
                    rule_id="interaction-dialog-focus",
                    selector=selector,
                    target_id=target_id,
                    node_key=target_id or selector,
                    dom_evidence={
                        "selector": selector,
                        "target_id": target_id,
                        "tag": dialog.get("tag"),
                        "role": dialog.get("role"),
                        "text": dialog.get("text"),
                        "visible_on_load": True,
                        "observed_open_transition": False,
                    },
                    supporting_observations=[
                        "Dialog is visible when the document loads; no trigger opened it "
                        "during the probe."
                    ],
                    confidence="low",
                    uncertainty=uncertainty,
                    manual_review_required=True,
                )
            )

        processed_triggers = 0
        for trigger in triggers:
            if processed_triggers >= 3:
                break
            trigger_selector = str(trigger.get("selector") or "")
            target_selector = str(trigger.get("target_selector") or "")
            if not trigger_selector:
                continue
            target_info = None
            if target_selector:
                target_info = next(
                    (
                        item
                        for item in dialogs
                        if str(item.get("selector") or "") == target_selector
                    ),
                    None,
                )
                if target_info is not None and target_info.get("visible"):
                    continue
            processed_triggers += 1
            await load_fresh()
            try:
                before_visible = set(await page.evaluate(VISIBLE_DIALOGS_JS) or [])
            except Exception:
                before_visible = set()
            try:
                await page.locator(trigger_selector).first.click(timeout=1500)
            except Exception:
                continue
            await page.wait_for_timeout(120)
            after_visible = await page.evaluate(VISIBLE_DIALOGS_JS) or []
            new_visible = [
                str(item) for item in after_visible if str(item) not in before_visible
            ]
            if not new_visible:
                continue
            dialog_selector = new_visible[0]
            # Test keyboard activation separately. A click-only trigger is recorded
            # as an observation instead of a focus-management failure.
            keyboard_activation_opened = False
            try:
                await load_fresh()
                await page.locator(trigger_selector).first.focus(timeout=1000)
                await page.keyboard.press("Enter")
                await page.wait_for_timeout(120)
                keyboard_visible = await page.evaluate(VISIBLE_DIALOGS_JS) or []
                keyboard_activation_opened = dialog_selector in [
                    str(item) for item in keyboard_visible
                ]
            except Exception:
                keyboard_activation_opened = False
            if not keyboard_activation_opened:
                await load_fresh()
                try:
                    await page.locator(trigger_selector).first.click(timeout=1500)
                except Exception:
                    continue
                await page.wait_for_timeout(120)
            checks["interaction-dialog-focus"]["probe_count"] += 1
            checks["interaction-escape-close"]["probe_count"] += 1
            checks["interaction-focus-restoration"]["probe_count"] += 1
            dialog_info = next(
                (
                    item
                    for item in dialogs
                    if str(item.get("selector") or "") == dialog_selector
                ),
                {},
            )
            dialog_id = str(dialog_info.get("id") or "")
            focus_info = await page.evaluate(DIALOG_FOCUS_JS, dialog_selector)
            focus_info = focus_info if isinstance(focus_info, dict) else {}
            active_info = focus_info.get("active") or {}
            if not focus_info.get("inside"):
                raw_findings.append(
                    make_interaction_finding(
                        rule_id="interaction-dialog-focus",
                        selector=dialog_selector,
                        target_id=dialog_id,
                        node_key=dialog_id or dialog_selector,
                        dom_evidence={
                            "selector": dialog_selector,
                            "target_id": dialog_id,
                            "dialog_role": dialog_info.get("role"),
                            "trigger_selector": trigger_selector,
                            "trigger_text": trigger.get("text"),
                            "observed_open_transition": True,
                            "keyboard_activation_opened": keyboard_activation_opened,
                            "focus_inside_dialog": False,
                            "active_selector": active_info.get("selector"),
                            "active_tag": active_info.get("tag"),
                            "active_text": active_info.get("text"),
                        },
                        supporting_observations=[
                            f"Activating trigger {trigger_selector} made the dialog visible, "
                            "but focus did not move inside the dialog.",
                            "Focus stayed on: "
                            + str(active_info.get("tag") or "unknown")
                            + " "
                            + str(active_info.get("selector") or "")
                            + ".",
                        ],
                        confidence="high",
                        manual_review_required=False,
                    )
                )

            async def check_restoration(close_method: str) -> None:
                active_after = await page.evaluate(ACTIVE_INFO_JS) or {}
                active_selector = str(active_after.get("selector") or "") if isinstance(active_after, dict) else ""
                if active_selector == trigger_selector:
                    return
                raw_findings.append(
                    make_interaction_finding(
                        rule_id="interaction-focus-restoration",
                        selector=trigger_selector,
                        target_id=str(trigger.get("id") or ""),
                        node_key=str(trigger.get("id") or trigger_selector),
                        dom_evidence={
                            "selector": trigger_selector,
                            "target_id": str(trigger.get("id") or ""),
                            "trigger_selector": trigger_selector,
                            "trigger_text": trigger.get("text"),
                            "dialog_selector": dialog_selector,
                            "dialog_id": dialog_id,
                            "close_method": close_method,
                            "active_selector_after_close": active_selector,
                            "active_tag_after_close": active_after.get("tag") if isinstance(active_after, dict) else None,
                            "focus_restored_to_trigger": False,
                        },
                        supporting_observations=[
                            f"The dialog closed by {close_method}, but focus did not return "
                            f"to the trigger {trigger_selector}.",
                            "Focus after close: "
                            + str(active_selector or "none")
                            + ".",
                        ],
                        confidence="high",
                        manual_review_required=False,
                    )
                )

            await page.keyboard.press("Escape")
            await page.wait_for_timeout(80)
            still_open = await page.evaluate(DIALOG_VISIBLE_JS, dialog_selector)
            if still_open:
                close_info = await page.evaluate(CLOSE_CONTROL_JS, dialog_selector)
                keyboard_close = (
                    isinstance(close_info, dict) and bool(close_info.get("selector"))
                )
                if not keyboard_close:
                    raw_findings.append(
                        make_interaction_finding(
                            rule_id="interaction-escape-close",
                            selector=dialog_selector,
                            target_id=dialog_id,
                            node_key=dialog_id or dialog_selector,
                            dom_evidence={
                                "selector": dialog_selector,
                                "target_id": dialog_id,
                                "trigger_selector": trigger_selector,
                                "trigger_text": trigger.get("text"),
                                "observed_open_transition": True,
                                "escape_closed_dialog": False,
                                "keyboard_close_control_found": False,
                            },
                            supporting_observations=[
                                "The dialog opened from a trigger, but pressing Escape left it open.",
                                "No keyboard-focusable close control was found inside the dialog.",
                            ],
                            confidence="high",
                            manual_review_required=False,
                        )
                    )
                else:
                    raw_findings.append(
                        make_interaction_finding(
                            rule_id="interaction-escape-close",
                            selector=dialog_selector,
                            target_id=dialog_id,
                            node_key=dialog_id or dialog_selector,
                            dom_evidence={
                                "selector": dialog_selector,
                                "target_id": dialog_id,
                                "trigger_selector": trigger_selector,
                                "trigger_text": trigger.get("text"),
                                "observed_open_transition": True,
                                "escape_closed_dialog": False,
                                "keyboard_close_control_found": True,
                                "close_control_selector": str(close_info.get("selector")),
                            },
                            supporting_observations=[
                                "The dialog opened from a trigger, but pressing Escape left it open.",
                                "A keyboard-focusable close control is present inside the dialog.",
                            ],
                            confidence="medium",
                            uncertainty=(
                                "Escape may not be the intended close method, but a keyboard "
                                "close control exists; manual review is required."
                            ),
                            manual_review_required=True,
                        )
                    )
                    try:
                        await page.locator(str(close_info["selector"])).first.click(timeout=1000)
                        await page.wait_for_timeout(80)
                    except Exception:
                        pass
                    now_open = await page.evaluate(DIALOG_VISIBLE_JS, dialog_selector)
                    if not now_open:
                        await check_restoration("close-control")
            else:
                await check_restoration("escape")
    except Exception as exc:  # noqa: BLE001
        for rule_id in (
            "interaction-dialog-focus",
            "interaction-escape-close",
            "interaction-focus-restoration",
        ):
            checks[rule_id]["status"] = "failed"
            checks[rule_id]["note"] = f"Probe failed: {type(exc).__name__}"
        uncertainties.append(
            f"Dialog interaction checks could not complete ({type(exc).__name__})."
        )

    # -- form validation -------------------------------------------------
    try:
        await load_fresh()
        forms = await page.evaluate(FORMS_INFO_JS)
        forms = [item for item in (forms or []) if isinstance(item, dict)]
        checks["interaction-form-validation"]["status"] = "ran"
        probed_forms = 0
        observed_feedback = False
        for index, form in enumerate(forms[:3]):
            form_selector = str(form.get("selector") or "")
            submit_selector = str(form.get("submit_selector") or "")
            if not form_selector or not submit_selector:
                continue
            if index > 0:
                await load_fresh()
            await page.evaluate(SUBMIT_GUARD_JS)
            checks["interaction-form-validation"]["probe_count"] += 1
            probed_forms += 1
            before = await page.evaluate(FORM_SNAPSHOT_JS, form_selector)
            try:
                await page.locator(submit_selector).first.click(timeout=1500)
            except Exception:
                continue
            await page.wait_for_timeout(100)
            after = await page.evaluate(FORM_SNAPSHOT_JS, form_selector)
            if not isinstance(before, dict) or not isinstance(after, dict):
                continue
            if not form_feedback_changed(before, after):
                continue
            observed_feedback = True
            if form_feedback_associated(before, after):
                continue
            form_id = str(form.get("id") or "")
            after_text = str(after.get("form_text") or before.get("form_text") or "")
            raw_findings.append(
                make_interaction_finding(
                    rule_id="interaction-form-validation",
                    selector=form_selector,
                    target_id=form_id,
                    node_key=form_id or form_selector,
                    dom_evidence={
                        "selector": form_selector,
                        "target_id": form_id,
                        "control_count": form.get("control_count"),
                        "feedback_observed": True,
                        "programmatic_association": False,
                        "feedback_excerpt": after_text[:240],
                        "controls_after": after.get("controls") or [],
                    },
                    supporting_observations=[
                        "Submitting the form with validation suppressed changed visible feedback "
                        "inside the page.",
                        "No field exposed aria-invalid=true or aria-describedby/aria-errormessage "
                        "that changed to the new feedback.",
                    ],
                    confidence="medium",
                    uncertainty=(
                        "Validation feedback appeared in the DOM after submit, but no field "
                        "programmatically associated it; manual review is required."
                    ),
                    manual_review_required=True,
                )
            )
        if probed_forms and not observed_feedback:
            checks["interaction-form-validation"]["note"] = (
                f"Probed {probed_forms} form(s); no DOM feedback change was observed after "
                "a prevented submit."
            )
            uncertainties.append(
                "interaction-form-validation observed no DOM feedback after a prevented submit; "
                "native, server-side or click-driven validation may not be observable."
            )
        elif not forms:
            checks["interaction-form-validation"]["note"] = (
                "No rendered form with controls and a submit control was found."
            )
    except Exception as exc:  # noqa: BLE001
        checks["interaction-form-validation"]["status"] = "failed"
        checks["interaction-form-validation"]["note"] = f"Probe failed: {type(exc).__name__}"
        uncertainties.append(
            f"interaction-form-validation could not complete ({type(exc).__name__})."
        )

    # -- dynamic interface updates --------------------------------------
    try:
        await load_fresh()
        controls = await page.evaluate(DYNAMIC_CONTROLS_JS)
        controls = [item for item in (controls or []) if isinstance(item, dict)]
        checks["interaction-dynamic-update"]["status"] = "ran"
        for index, control in enumerate(controls[:3]):
            control_selector = str(control.get("selector") or "")
            if not control_selector:
                continue
            if index > 0:
                await load_fresh()
            checks["interaction-dynamic-update"]["probe_count"] += 1
            before_active = await page.evaluate(ACTIVE_INFO_JS) or {}
            before = await page.evaluate(DYNAMIC_SNAPSHOT_JS) or {}
            try:
                await page.locator(control_selector).first.click(timeout=1500)
            except Exception:
                continue
            await page.wait_for_timeout(100)
            after_active = await page.evaluate(ACTIVE_INFO_JS) or {}
            after = await page.evaluate(DYNAMIC_SNAPSHOT_JS) or {}
            changes = dynamic_changes(
                before if isinstance(before, dict) else {},
                after if isinstance(after, dict) else {},
                exclude=[control_selector],
            )
            if not changes:
                continue
            before_selector = str(before_active.get("selector") or "") if isinstance(before_active, dict) else ""
            after_selector = str(after_active.get("selector") or "") if isinstance(after_active, dict) else ""
            focus_moved = after_selector != before_selector
            focus_in_changes = False
            if focus_moved and after_selector:
                try:
                    focus_in_changes = bool(
                        await page.evaluate(
                            ACTIVE_IN_CHANGED_JS, list(changes.keys())[:10]
                        )
                    )
                except Exception:
                    focus_in_changes = False
            if focus_moved and focus_in_changes:
                continue
            changed_summary = list(changes.items())[:5]
            raw_findings.append(
                make_interaction_finding(
                    rule_id="interaction-dynamic-update",
                    selector=control_selector,
                    target_id=str(control.get("id") or ""),
                    node_key=str(control.get("id") or control_selector),
                    dom_evidence={
                        "selector": control_selector,
                        "target_id": str(control.get("id") or ""),
                        "control_text": control.get("text"),
                        "changed_elements": [
                            {
                                "selector": selector,
                                "before": detail.get("before"),
                                "after": detail.get("after"),
                            }
                            for selector, detail in changed_summary
                        ],
                        "focus_before_selector": before_selector,
                        "focus_after_selector": after_selector,
                        "focus_moved_to_change": False,
                        "outside_live_region": True,
                    },
                    supporting_observations=[
                        "A safe interaction changed visible content outside a live region.",
                        "Focus did not move to the changed content and no live region contained it.",
                    ],
                    confidence="medium",
                    uncertainty=(
                        "Content changed outside a live region without a focus move; the update "
                        "may be intentionally visual, so manual review is required."
                    ),
                    manual_review_required=True,
                )
            )
        if not controls:
            checks["interaction-dynamic-update"]["note"] = (
                "No safe interaction controls were found to probe."
            )
    except Exception as exc:  # noqa: BLE001
        checks["interaction-dynamic-update"]["status"] = "failed"
        checks["interaction-dynamic-update"]["note"] = f"Probe failed: {type(exc).__name__}"
        uncertainties.append(
            f"interaction-dynamic-update could not complete ({type(exc).__name__})."
        )

    # -- visual focus experiments ----------------------------------------
    try:
        await load_fresh()
        visual_tabbables = await page.evaluate(TABBABLES_JS) or []
        visual_tabbables = [
            item for item in visual_tabbables if isinstance(item, dict) and item.get("selector")
        ]
        for rule_id in VISUAL_FOCUS_RULES:
            visual_checks[rule_id]["status"] = "ran"
        if visual_tabbables:
            await page.evaluate(
                "() => { const el = document.activeElement; if (el && el.blur) el.blur(); window.focus(); }"
            )
            focus_states: list[tuple[str, dict[str, Any]]] = []
            seen_stops: set[str] = set()
            visual_tabbable_selectors = {
                str(item.get("selector") or "") for item in visual_tabbables
            }
            visual_presses = min(max(len(visual_tabbables) + 2, 4), 25)
            for _ in range(visual_presses):
                await page.keyboard.press("Tab")
                active = await page.evaluate(ACTIVE_INFO_JS)
                if not isinstance(active, dict) or not active.get("selector"):
                    continue
                selector = str(active["selector"])
                if selector not in visual_tabbable_selectors:
                    continue
                if selector in seen_stops:
                    continue
                seen_stops.add(selector)
                state = await page.evaluate(FOCUS_STYLE_JS, selector)
                if isinstance(state, dict):
                    focus_states.append((selector, state))
            unfocused_styles = await page.evaluate(
                UNFOCUSED_STYLES_JS, [selector for selector, _ in focus_states]
            )
            unfocused_styles = unfocused_styles if isinstance(unfocused_styles, dict) else {}
            for selector, state in focus_states:
                for rule_id in VISUAL_FOCUS_RULES:
                    visual_checks[rule_id]["probe_count"] += 1
                focus_style = state.get("style") or {}
                viewport = state.get("viewport") or {}
                rect = state.get("rect") or {}
                if state.get("outside_viewport"):
                    visual_findings.append(
                        make_interaction_finding(
                            rule_id="interaction-focus-offscreen",
                            selector=selector,
                            dom_evidence={
                                "selector": selector,
                                "rect": rect,
                                "viewport": viewport,
                                "outside_viewport": True,
                            },
                            supporting_observations=[
                                f"Keyboard focus reached {selector}, but its bounding box lies "
                                "completely outside the viewport.",
                            ],
                            confidence="high",
                            manual_review_required=False,
                        )
                    )
                elif (
                    float(state.get("overlay_coverage") or 0) >= 0.5
                    or bool(state.get("topmost_is_overlay"))
                ):
                    visual_findings.append(
                        make_interaction_finding(
                            rule_id="interaction-focus-obscured",
                            selector=selector,
                            dom_evidence={
                                "selector": selector,
                                "rect": rect,
                                "overlay_coverage": state.get("overlay_coverage"),
                                "overlays": state.get("overlays") or [],
                                "topmost_at_center": state.get("topmost_at_center"),
                                "topmost_is_overlay": bool(state.get("topmost_is_overlay")),
                            },
                            supporting_observations=[
                                f"Keyboard focus reached {selector}, but a fixed or sticky "
                                "overlay covers at least half of its visible box.",
                            ],
                            confidence="high",
                            manual_review_required=False,
                        )
                    )
                base_style = unfocused_styles.get(selector)
                if isinstance(base_style, dict):
                    indicator_present = any(
                        base_style.get(key) != focus_style.get(key)
                        for key in set(base_style) | set(focus_style)
                    )
                    if not indicator_present:
                        visual_findings.append(
                            make_interaction_finding(
                                rule_id="interaction-focus-indicator",
                                selector=selector,
                                dom_evidence={
                                    "selector": selector,
                                    "indicator_detected": False,
                                    "unfocused_style": base_style,
                                    "focused_style": focus_style,
                                },
                                supporting_observations=[
                                    "Computed outline, border, shadow, background and text "
                                    "decoration did not change when the element received focus.",
                                    "A pseudo-element or image indicator cannot be ruled out, so "
                                    "manual review is required.",
                                ],
                                confidence="medium",
                                uncertainty=(
                                    "No style-based focus indicator was detected; pseudo-element "
                                    "or background-image indicators are not measured."
                                ),
                                manual_review_required=True,
                            )
                        )
                    else:
                        indicator_color = None
                        background_color = _parse_rgb(focus_style.get("background_color"))
                        if background_color == (0, 0, 0):
                            background_color = None
                        outline_style = str(focus_style.get("outline_style") or "")
                        outline_width = str(focus_style.get("outline_width") or "0px")
                        has_outline = outline_style not in {"none", ""} and outline_width not in {"0px", "0"}
                        if has_outline:
                            indicator_color = _parse_rgb(focus_style.get("outline_color"))
                        else:
                            indicator_color = _parse_rgb(focus_style.get("box_shadow"))
                        if indicator_color and background_color and background_color != (0, 0, 0):
                            ratio = _contrast_ratio(indicator_color, background_color)
                            if ratio < 3.0:
                                visual_findings.append(
                                    make_interaction_finding(
                                        rule_id="interaction-focus-indicator",
                                        selector=selector,
                                        dom_evidence={
                                            "selector": selector,
                                            "indicator_detected": True,
                                            "measured_contrast_ratio": round(ratio, 2),
                                            "indicator_color": focus_style.get("outline_color") or focus_style.get("box_shadow"),
                                            "background_color": focus_style.get("background_color"),
                                        },
                                        supporting_observations=[
                                            f"Focus indicator colour contrast against the element "
                                            f"background measured about {ratio:.2f}:1.",
                                            "Indicator area and adjacent-colour rules are not fully "
                                            "measured; manual review is required.",
                                        ],
                                        confidence="medium",
                                        uncertainty=(
                                            "Measured outline or shadow contrast is below 3:1; "
                                            "indicator thickness and adjacency need manual review."
                                        ),
                                        manual_review_required=True,
                                    )
                                )
        else:
            note = "No tabbable elements were present; visual focus checks had nothing to probe."
            for rule_id in VISUAL_FOCUS_RULES:
                visual_checks[rule_id]["note"] = note
    except Exception as exc:  # noqa: BLE001
        for rule_id in VISUAL_FOCUS_RULES:
            visual_checks[rule_id]["status"] = "failed"
            visual_checks[rule_id]["note"] = f"Probe failed: {type(exc).__name__}"
        visual_uncertainties.append(
            f"Visual focus checks could not complete ({type(exc).__name__})."
        )

    # -- deduplicate against axe and build the result -------------------
    axe_keys = _axe_keys_from_findings(axe_list, resolved_ids)
    emitted: list[Finding] = []
    suppressed: list[Finding] = []
    for finding in raw_findings:
        equivalents = interaction_equivalent_axe_rules(finding.rule_id, finding.dom_evidence)
        target_key = _interaction_target_key(finding)
        duplicate_key: tuple[str, str] | None = None
        if target_key:
            for rule in sorted(equivalents):
                if (rule, target_key) in axe_keys:
                    duplicate_key = (rule, target_key)
                    break
        if duplicate_key is not None:
            finding.duplicate_of.append(f"axe::{duplicate_key[0]}::{duplicate_key[1]}")
            suppressed.append(finding)
        else:
            if finding.confirmed_failure and equivalents:
                finding.scored_rule_id = sorted(equivalents)[0]
            emitted.append(finding)

    return InteractionScanResult(
        findings=emitted,
        suppressed_duplicates=suppressed,
        clusters=triage_findings(emitted),
        page_used=True,
        checks=checks,
        uncertainties=uncertainties,
        visual_findings=visual_findings,
        visual_checks=visual_checks,
        visual_uncertainties=visual_uncertainties,
    )


async def collect_interaction_scan_isolated(
    browser: Any,
    document: str,
    *,
    viewport: dict[str, int] | None = None,
    axe_findings: list[dict[str, Any]] | None = None,
) -> InteractionScanResult:
    """Run interaction checks in a fresh isolated context with all egress blocked.

    The API uses this so interaction clicks, focus changes and form probes never
    mutate the main scan page or its evidence capture.
    """
    from app.scanner.network_guard import block_everything

    context: Any | None = None
    try:
        context = await browser.new_context(viewport=viewport)
        page = await context.new_page()
        await block_everything(page)
        await page.set_content(document or "", wait_until="load")
        return await collect_interaction_scan(page, document, axe_findings=axe_findings)
    except Exception as exc:  # noqa: BLE001 - keep the scan alive with uncertainty
        message = (
            "Playwright interaction checks could not run in an isolated context "
            f"({type(exc).__name__})."
        )
        checks = _base_checks()
        for entry in checks.values():
            entry["status"] = "failed"
            entry["note"] = message
        return InteractionScanResult(
            page_used=False, checks=checks, uncertainties=[message]
        )
    finally:
        if context is not None:
            try:
                await asyncio.wait_for(context.close(), timeout=5.0)
            except Exception:
                pass


__all__ = [
    "InteractionScanResult",
    "collect_interaction_scan",
    "collect_interaction_scan_isolated",
    "interaction_finding_to_benchmark_finding",
    "interaction_issue_drafts",
    "interaction_manual_review_summary",
    "visual_focus_issue_drafts",
    "visual_focus_manual_review_summary",
]
