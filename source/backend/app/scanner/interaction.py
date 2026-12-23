"""Playwright-based interaction intelligence and rule metadata.

The interaction checks complement axe and the deterministic DOM checks. They
observe real keyboard, focus, dialog, form and dynamic-update behaviour in
Chromium. Every finding uses the same unified ``Finding`` model so it carries
source, rule identity, DOM evidence, WCAG criterion, observations, confidence,
uncertainty, duplicate relationships and a manual-review flag.

Only reliable, observable behaviour is reported as a confirmed failure. Cases
that need human judgement are recorded as manual-review findings. When a probe
cannot run or the page does not expose the behaviour, the caller records an
explicit uncertainty instead of guessing.
"""

from __future__ import annotations

from typing import Any

from app.scanner.deterministic import Finding

#: Detection source recorded on every Playwright interaction Finding.
INTERACTION_SOURCE = "playwright-interaction"

#: Interaction rules, in stable display order.
INTERACTION_RULES = (
    "interaction-keyboard-trap",
    "interaction-focus-order",
    "interaction-dialog-focus",
    "interaction-escape-close",
    "interaction-focus-restoration",
    "interaction-form-validation",
    "interaction-dynamic-update",
)

INTERACTION_RULE_TITLES = {
    "interaction-keyboard-trap": "Keyboard focus is trapped inside a subset of controls",
    "interaction-focus-order": "Positive tabindex reverses the focus order",
    "interaction-dialog-focus": "Dialog focus is not managed",
    "interaction-escape-close": "Dialog does not close on Escape",
    "interaction-focus-restoration": "Focus is not restored after a dialog closes",
    "interaction-form-validation": "Form validation feedback is not associated with its field",
    "interaction-dynamic-update": "Content updates outside a live region without a focus move",
}

INTERACTION_RULE_DESCRIPTIONS = {
    "interaction-keyboard-trap": (
        "Tab moves focus inside a small group of controls and never reaches other "
        "tabbable controls on the page (WCAG 2.1.2)."
    ),
    "interaction-focus-order": (
        "A positive tabindex moves an element ahead of earlier focusable elements "
        "in document order (WCAG 2.4.3)."
    ),
    "interaction-dialog-focus": (
        "A dialog opened by a trigger did not receive focus, or a dialog was "
        "already visible with no observable open transition (WCAG 2.4.3)."
    ),
    "interaction-escape-close": (
        "Escape did not close an observed dialog; this needs manual review "
        "(WCAG 2.1.1)."
    ),
    "interaction-focus-restoration": (
        "A dialog closed after Escape or a close control, but focus did not "
        "return to the trigger (WCAG 2.4.3)."
    ),
    "interaction-form-validation": (
        "Validation feedback appeared after a suppressed submit but was not "
        "programmatically associated with a field (WCAG 3.3.1)."
    ),
    "interaction-dynamic-update": (
        "Content changed after a safe interaction outside a live region, and "
        "focus did not move to the changed content (WCAG 4.1.3)."
    ),
}

INTERACTION_WCAG = {
    "interaction-keyboard-trap": "2.1.2 No Keyboard Trap",
    "interaction-focus-order": "2.4.3 Focus Order",
    "interaction-dialog-focus": "2.4.3 Focus Order",
    "interaction-escape-close": "2.1.1 Keyboard",
    "interaction-focus-restoration": "2.4.3 Focus Order",
    "interaction-form-validation": "3.3.1 Error Identification",
    "interaction-dynamic-update": "4.1.3 Status Messages",
}

INTERACTION_WCAG_TAGS = {
    "interaction-keyboard-trap": ["wcag212"],
    "interaction-focus-order": ["wcag243"],
    "interaction-dialog-focus": ["wcag243"],
    "interaction-escape-close": ["wcag211"],
    "interaction-focus-restoration": ["wcag243"],
    "interaction-form-validation": ["wcag331"],
    "interaction-dynamic-update": ["wcag413"],
}

#: Experimental visual-focus rules. These are reported separately from the
#: seven core interaction checks so their browser-specific evidence does not
#: change the core interaction counts.
VISUAL_FOCUS_RULES = (
    "interaction-focus-indicator",
    "interaction-focus-obscured",
    "interaction-focus-offscreen",
)

VISUAL_FOCUS_TITLES = {
    "interaction-focus-indicator": "Focus indicator is missing or has low contrast",
    "interaction-focus-obscured": "Focused element is covered by a fixed or sticky overlay",
    "interaction-focus-offscreen": "Focused element is outside the viewport",
}

VISUAL_FOCUS_WCAG = {
    "interaction-focus-indicator": "2.4.7 Focus Visible",
    "interaction-focus-obscured": "2.4.11 Focus Not Obscured (Minimum)",
    "interaction-focus-offscreen": "2.4.7 Focus Visible",
}

VISUAL_FOCUS_WCAG_TAGS = {
    "interaction-focus-indicator": ["wcag247"],
    "interaction-focus-obscured": ["wcag2411"],
    "interaction-focus-offscreen": ["wcag247"],
}


#: All rules this module can return, core rules first.
ALL_INTERACTION_RULES = INTERACTION_RULES + VISUAL_FOCUS_RULES

TITLES_BY_RULE = {**INTERACTION_RULE_TITLES, **VISUAL_FOCUS_TITLES}
WCAG_BY_RULE = {**INTERACTION_WCAG, **VISUAL_FOCUS_WCAG}
WCAG_TAGS_BY_RULE = {**INTERACTION_WCAG_TAGS, **VISUAL_FOCUS_WCAG_TAGS}


def interaction_equivalent_axe_rules(
    rule_id: str, dom_evidence: dict[str, Any] | None = None
) -> set[str]:
    """Return the scored axe rule identity that covers the same issue.

    Only confirmed focus-order inversion has a direct axe identity (``tabindex``).
    Other interaction findings stay outside the scored confusion matrix because
    the frozen dataset has no equivalent labelled rule for them.
    """
    if rule_id == "interaction-focus-order":
        return {"tabindex"}
    return set()


def make_interaction_finding(
    *,
    rule_id: str,
    selector: str,
    target_id: str = "",
    node_key: str | None = None,
    dom_evidence: dict[str, Any] | None = None,
    supporting_observations: list[str] | None = None,
    confidence: str = "high",
    uncertainty: str | None = None,
    manual_review_required: bool = False,
    severity_tier: str | None = None,
) -> Finding:
    """Build one unified Finding for an interaction rule with full evidence."""
    evidence: dict[str, Any] = dict(dom_evidence or {})
    if selector:
        evidence.setdefault("selector", selector)
    if target_id:
        evidence.setdefault("target_id", target_id)
    evidence.setdefault("rule", rule_id)
    if uncertainty:
        evidence.setdefault("uncertainty", uncertainty)
    key = node_key or target_id or selector or rule_id
    if manual_review_required or confidence != "high":
        default_severity = "moderate"
    else:
        default_severity = "serious"
    observations = [item for item in (supporting_observations or []) if item]
    return Finding(
        source=INTERACTION_SOURCE,
        rule_id=rule_id,
        node_key=key,
        dom_evidence=evidence,
        wcag_criterion=WCAG_BY_RULE.get(rule_id, ""),
        supporting_observations=observations,
        confidence=confidence,
        uncertainty=uncertainty,
        manual_review_required=manual_review_required,
        severity_tier=severity_tier or default_severity,
    )


def detect_keyboard_trap(
    sequence: list[dict[str, Any]],
    tabbables: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Detect a Tab focus cycle that never reaches some tabbable element.

    ``sequence`` is the ordered list of active-element records after each Tab
    press. ``tabbables`` is the initial list of rendered, enabled, tabbable
    elements in DOM order. A trap is reported only when a repeated element
    proves a cycle, at least one tabbable element was never reached, and the
    cycle is not wholly inside an open dialog (modal focus containment there is
    expected while the dialog is open).
    """
    tab_selectors = [
        str(item.get("selector") or "")
        for item in tabbables
        if isinstance(item, dict) and item.get("selector")
    ]
    if len(tab_selectors) < 2:
        return None
    tab_set = set(tab_selectors)
    filtered = [
        item
        for item in sequence
        if isinstance(item, dict) and str(item.get("selector") or "") in tab_set
    ]
    seen: dict[str, int] = {}
    for index, item in enumerate(filtered):
        selector = str(item.get("selector"))
        if selector in seen:
            start = seen[selector]
            cycle_infos = filtered[start:index]
            cycle_selectors = [str(entry.get("selector")) for entry in cycle_infos]
            cycle_set = set(cycle_selectors)
            visited = {str(entry.get("selector")) for entry in filtered[:index]}
            missing = [value for value in tab_selectors if value not in visited]
            if not cycle_set or not missing:
                continue
            if len(cycle_set) >= len(tab_set):
                continue
            if all(bool(entry.get("in_dialog")) for entry in cycle_infos):
                continue
            return {
                "cycle": cycle_selectors,
                "unreachable": missing,
                "sequence": [str(entry.get("selector")) for entry in filtered],
                "cycle_info": cycle_infos,
                "tabbable_count": len(tab_selectors),
            }
        else:
            seen[selector] = index
    return None


def form_feedback_changed(before: dict[str, Any], after: dict[str, Any]) -> bool:
    """Return True when DOM feedback appeared or changed after a form submit."""
    if not isinstance(before, dict) or not isinstance(after, dict):
        return False
    for key in ("form_text", "body_text", "alerts_text"):
        if str(before.get(key) or "") != str(after.get(key) or ""):
            return True
    before_controls = {
        str(item.get("selector") or ""): item
        for item in before.get("controls") or []
        if isinstance(item, dict)
    }
    for control in after.get("controls") or []:
        if not isinstance(control, dict):
            continue
        previous = before_controls.get(str(control.get("selector") or ""), {})
        if (
            str(control.get("aria_invalid") or "") == "true"
            and str(previous.get("aria_invalid") or "") != "true"
        ):
            return True
        if str(control.get("described_text") or "") != str(previous.get("described_text") or ""):
            return True
        if str(control.get("errormessage_text") or "") != str(
            previous.get("errormessage_text") or ""
        ):
            return True
    return False


def form_feedback_associated(before: dict[str, Any], after: dict[str, Any]) -> bool:
    """Return True when a field exposes programmatic error state or error text."""
    if not isinstance(before, dict) or not isinstance(after, dict):
        return False
    before_controls = {
        str(item.get("selector") or ""): item
        for item in before.get("controls") or []
        if isinstance(item, dict)
    }
    for control in after.get("controls") or []:
        if not isinstance(control, dict):
            continue
        previous = before_controls.get(str(control.get("selector") or ""), {})
        if (
            str(control.get("aria_invalid") or "") == "true"
            and str(previous.get("aria_invalid") or "") != "true"
        ):
            return True
        if str(control.get("described_text") or "").strip() and str(
            control.get("described_text") or ""
        ) != str(previous.get("described_text") or ""):
            return True
        if str(control.get("errormessage_text") or "").strip() and str(
            control.get("errormessage_text") or ""
        ) != str(previous.get("errormessage_text") or ""):
            return True
    return False


def dynamic_changes(
    before: dict[str, Any],
    after: dict[str, Any],
    *,
    exclude: list[str] | None = None,
) -> dict[str, Any]:
    """Return visible text changes outside live regions, excluding given selectors."""
    if not isinstance(before, dict) or not isinstance(after, dict):
        return {}
    excluded = {item for item in (exclude or []) if item}
    changed: dict[str, Any] = {}
    for selector, text in after.items():
        if selector in excluded:
            continue
        if str(before.get(selector) or "") != str(text or ""):
            changed[str(selector)] = {
                "before": before.get(selector),
                "after": text,
            }
    for selector, text in before.items():
        if selector in excluded or selector in after:
            continue
        if str(text or "").strip():
            changed[str(selector)] = {"before": text, "after": None}
    return changed


__all__ = [
    "INTERACTION_RULES",
    "INTERACTION_RULE_DESCRIPTIONS",
    "INTERACTION_RULE_TITLES",
    "INTERACTION_SOURCE",
    "INTERACTION_WCAG",
    "ALL_INTERACTION_RULES",
    "INTERACTION_WCAG_TAGS",
    "TITLES_BY_RULE",
    "VISUAL_FOCUS_WCAG",
    "VISUAL_FOCUS_RULES",
    "VISUAL_FOCUS_TITLES",
    "VISUAL_FOCUS_WCAG",
    "WCAG_BY_RULE",
    "WCAG_TAGS_BY_RULE",
    "detect_keyboard_trap",
    "dynamic_changes",
    "form_feedback_associated",
    "form_feedback_changed",
    "interaction_equivalent_axe_rules",
    "make_interaction_finding",
]
