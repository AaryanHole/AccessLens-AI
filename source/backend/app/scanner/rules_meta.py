"""Rule metadata the UI needs: WCAG principle mapping and severity ordering.

axe reports a rule id, a help string and tags; it does not say which POUR
principle a rule belongs to. This maps the tags axe already emits, with an
explicit table for the rules whose tags are not principle-specific.
"""

from __future__ import annotations

import re

SEVERITY_ORDER = {"critical": 0, "serious": 1, "moderate": 2, "minor": 3}

_PRINCIPLES = {
    "1": "perceivable",
    "2": "operable",
    "3": "understandable",
    "4": "robust",
}

#: Rules that need an explicit principle because their tags do not carry one.
_EXPLICIT = {
    "aria-allowed-attr": "robust",
    "aria-hidden-body": "robust",
    "aria-required-attr": "robust",
    "aria-roles": "robust",
    "aria-valid-attr-value": "robust",
    "aria-valid-attr": "robust",
    "button-name": "robust",
    "color-contrast": "perceivable",
    "document-title": "understandable",
    "duplicate-id": "robust",
    "form-field-multiple-labels": "understandable",
    "frame-title": "robust",
    "html-has-lang": "understandable",
    "html-lang-valid": "understandable",
    "image-alt": "perceivable",
    "image-redundant-alt": "perceivable",
    "input-button-name": "robust",
    "label": "understandable",
    "link-name": "robust",
    "list": "understandable",
    "listitem": "understandable",
    "meta-viewport": "perceivable",
    "nested-interactive": "operable",
    "region": "perceivable",
    "select-name": "robust",
    "tabindex": "operable",
    "video-caption": "perceivable",
}

_WCAG_SC = re.compile(r"^wcag(\d)\d{2}$")


def principle_for(rule_id: str, tags: list[str] | None = None) -> str:
    """Map a rule to a WCAG 2.1 principle, defaulting to ``robust``."""
    explicit = _EXPLICIT.get(rule_id)
    if explicit:
        return explicit
    for tag in tags or []:
        match = _WCAG_SC.match(tag)
        if match:
            return _PRINCIPLES[match.group(1)]
    return "robust"


def severity_rank(impact: str) -> int:
    return SEVERITY_ORDER.get(impact, len(SEVERITY_ORDER))


__all__ = ["SEVERITY_ORDER", "principle_for", "severity_rank"]
