"""Structured manual-review guidance for refused or ambiguous repairs.

Manual-review guidance is advisory. It never creates a patch and never overrides
the real verification result. Every refused or ambiguous repair should carry a
reason, the missing evidence, the affected elements, a recommended developer
action and the steps needed to verify a manual fix.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class ManualReviewGuidance:
    rule_id: str
    target: str
    reason: str
    refusal_reason: str
    missing_evidence: tuple[str, ...] = field(default_factory=tuple)
    affected_elements: tuple[str, ...] = field(default_factory=tuple)
    recommended_action: str = ""
    verification_steps: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "target": self.target,
            "reason": self.reason,
            "refusal_reason": self.refusal_reason,
            "missing_evidence": list(self.missing_evidence),
            "affected_elements": list(self.affected_elements),
            "recommended_action": self.recommended_action,
            "verification_steps": list(self.verification_steps),
        }


_ACTIONS: dict[str, str] = {
    "button-name": (
        "Give the button a short accessible name that describes its action. Prefer "
        "visible text; use aria-label only when the visible icon or symbol needs "
        "a text alternative. Do not add a generic label such as 'Button'."
    ),
    "input-button-name": (
        "Set a specific value or aria-label that describes what the input button "
        "does. Do not use a generic 'Submit' or 'Button' label when the page "
        "context does not make the action clear."
    ),
    "link-name": (
        "Add link text that names the destination or purpose. If the link contains "
        "only an image or icon, give that content an equivalent text alternative."
    ),
    "label": (
        "Add a programmatically associated label with a label element, aria-label "
        "or aria-labelledby. A placeholder is not a label."
    ),
    "select-name": (
        "Associate a visible label with the select control. State what the list "
        "chooses between, not just the control type."
    ),
    "label-content-name-mismatch": (
        "Make the accessible name contain the visible label text so speech-input "
        "users can say what they see. Keep the wording aligned with the visible "
        "text."
    ),
    "image-alt": (
        "Decide whether the image is decorative or meaningful. Use empty alt for "
        "decorative images; write a short alt that states the image's purpose for "
        "meaningful images. Do not assume an informative image is decorative."
    ),
    "nested-interactive": (
        "Remove the nested interactive control by flattening the markup or "
        "changing the outer element to a non-interactive container. Keep one "
        "interactive control per gesture."
    ),
    "aria-dialog-name": (
        "Give the dialog an accessible name with aria-labelledby pointing to its "
        "visible heading, or an aria-label that describes the dialog's purpose."
    ),
    "form-field-multiple-labels": (
        "Keep one programmatic label that matches the visible text. Remove or "
        "reconcile duplicate label elements or conflicting aria-label values."
    ),
    "tabindex": (
        "Remove the positive tabindex value and fix the DOM order so the focus "
        "order follows the visual and reading order."
    ),
    "color-contrast": (
        "Check the foreground and background colours with a contrast analyser and "
        "choose colours that meet 4.5:1 for normal text or 3:1 for large text. "
        "For text over images or gradients, verify the rendered result in a browser."
    ),
    "html-has-lang": (
        "Add a valid lang attribute to the html element that matches the page's "
        "primary language. Do not guess the language from content alone."
    ),
    "region": (
        "Place all page content inside a landmark region (main, header, nav, "
        "footer, aside or an equivalent ARIA landmark role)."
    ),
    "aria-allowed-attr": (
        "Remove ARIA attributes that are not supported by the element's role, "
        "or use a role and pattern that supports the state you need. Do not add "
        "a different state without checking real widget behaviour."
    ),
    "aria-valid-attr": (
        "Check the intended ARIA attribute name against the WAI-ARIA specification, "
        "correct the spelling if needed, and re-scan the page. Do not rename attributes automatically."
    ),
    "aria-valid-attr-value": (
        "Set the ARIA value to a valid token for that attribute, or point the IDREF "
        "at an element that exists. Confirm the live validation or widget state before editing."
    ),
    "aria-required-attr": (
        "Add the required ARIA state or value for the element's role, using the "
        "component's real checked, selected or value state. Do not guess state from text alone."
    ),
    "aria-required-children": (
        "Use the required child roles for the widget pattern (for example option in a listbox or tab in a tablist), or change the container to a role that fits its actual children. Keep keyboard behaviour consistent with the widget."
    ),
    "aria-required-parent": (
        "Place the widget inside its required owning role (for example a tab in a tablist or an option in a listbox), or choose a role that does not require that parent. Do not wrap or move one child without reviewing the whole widget."
    ),
    "aria-roles": (
        "Replace the invalid role with a valid ARIA role that matches the element's behaviour, or use a native semantic element."
    ),
    "aria-allowed-role": (
        "Use a role that is allowed on this element, or use a native element with the wanted semantics. Confirm the widget's keyboard and screen-reader behaviour."
    ),
    "aria-hidden-focus": (
        "Decide whether the region should be exposed to assistive technology. If it stays hidden, remove its controls from the keyboard tab order (for example with the hidden attribute or inert); if it is interactive, remove aria-hidden."
    ),
    "html-lang-valid": (
        "Set the html lang attribute to a valid BCP 47 tag for the page's primary language. Confirm the language with a person who knows the page; do not guess it."
    ),
    "valid-lang": (
        "Set the lang attribute to a valid BCP 47 tag that matches the language of this passage. Confirm the language and test screen-reader pronunciation."
    ),
    "heading-order": (
        "Choose the heading level from the surrounding document outline so the level steps by one from the preceding heading. Re-check the headings that follow."
    ),
    "empty-heading": (
        "Either give the heading real section text that matches the content, or remove the heading if it has no semantic role. Do not invent heading text."
    ),
    "page-has-heading-one": (
        "Add or promote one clear top-level heading that names the page or main view, using the page's existing content."
    ),
}

_RULE_VERIFICATION: dict[str, tuple[str, ...]] = {
    "button-name": (
        "Check icon-only controls with a screen reader and voice control; the accessible name must describe the action, not the icon shape or a generic placeholder.",
    ),
    "input-button-name": (
        "Check icon-only controls with a screen reader and voice control; the accessible name must describe the action, not a generic placeholder.",
    ),
    "link-name": (
        "Check icon-only links with a screen reader and voice control; the accessible name must describe the destination or purpose.",
    ),
    "label": (
        "Check the accessible name, description and error message in the browser accessibility tree, and test the validation state.",
    ),
    "select-name": (
        "Check the accessible name and description in the browser accessibility tree, and test keyboard selection.",
    ),
    "form-field-multiple-labels": (
        "Check the field's accessible name and visible label together; keep exactly one programmatic label that matches the visible text.",
    ),
    "aria-dialog-name": (
        "Verify initial focus moves into the dialog, Tab and Shift+Tab stay inside it, and focus returns to the trigger on close.",
    ),
    "aria-hidden-focus": (
        "Test keyboard Tab order and screen-reader navigation: hidden content must not receive focus, and exposed controls must be reachable.",
    ),
    "aria-allowed-attr": (
        "Test the widget with keyboard and screen reader in Chromium and Firefox after changing or removing ARIA attributes.",
    ),
    "aria-valid-attr": (
        "Check the corrected ARIA attribute in the accessibility tree and confirm the widget still exposes the intended state.",
    ),
    "aria-valid-attr-value": (
        "Test the valid and invalid states of the control and confirm the ARIA state and referenced message are exposed correctly.",
    ),
    "aria-required-attr": (
        "Test the widget's real state changes (checked, selected, value) with keyboard and screen reader in Chromium and Firefox.",
    ),
    "aria-required-children": (
        "Test the full widget with keyboard and screen reader, including arrow keys, selection state and activation behavior.",
    ),
    "aria-required-parent": (
        "Test the full widget with keyboard and screen reader, including focus order and selection state.",
    ),
    "aria-roles": (
        "Check the corrected role in the accessibility tree and test keyboard and screen-reader behaviour in Chromium and Firefox.",
    ),
    "aria-allowed-role": (
        "Check the corrected role in the accessibility tree and test keyboard and screen-reader behaviour in Chromium and Firefox.",
    ),
    "valid-lang": (
        "Have a speaker of the language confirm the BCP 47 tag and check screen-reader pronunciation.",
    ),
    "html-lang-valid": (
        "Have a speaker of the page language confirm the BCP 47 tag and check screen-reader pronunciation.",
    ),
    "heading-order": (
        "Check the final heading outline with a screen reader or headings list, including headings after the patched one.",
    ),
    "empty-heading": (
        "Check the final heading outline with a screen reader or headings list.",
    ),
    "region": (
        "Check the landmark outline with a screen reader or landmarks list, and confirm unrelated layout did not change.",
    ),
}

_DEFAULT_ACTION = (
    "Review the affected element manually and apply a fix that preserves the "
    "page's meaning. Do not use a speculative automated patch."
)

_COMMON_VERIFICATION = (
    "Re-run the Accessibility Lens scan in Chromium and Firefox and confirm the target rule no longer fails on the affected element.",
    "Confirm the patch or manual edit introduces no new accessibility violations and leaves unrelated markup unchanged.",
    "Complete a keyboard and screen-reader check of the affected component on the live page before release.",
)


def build_manual_review_guidance(
    rule_id: str,
    *,
    target: str = "",
    reason: str = "",
    missing_evidence: tuple[str, ...] | list[str] = (),
    affected_elements: tuple[str, ...] | list[str] = (),
    refusal_reason: str = "",
) -> ManualReviewGuidance:
    """Build complete manual-review guidance for one refused or ambiguous repair."""
    elems = tuple(str(item) for item in affected_elements if str(item).strip())
    reason_text = reason.strip() or refusal_reason.strip() or (
        "Automated repair needs human review before a safe change can be made."
    )
    refusal_text = refusal_reason.strip() or reason_text
    steps = list(_COMMON_VERIFICATION)
    if rule_id in {"image-alt", "label-content-name-mismatch", "aria-dialog-name"}:
        steps.append(
            "Check that any text you add matches the page's meaning and the element's real purpose."
        )
    steps.extend(_RULE_VERIFICATION.get(rule_id, ()))
    missing = tuple(str(item) for item in missing_evidence if str(item).strip())
    if not missing:
        missing = ("no automated evidence is sufficient for a safe patch",)
    return ManualReviewGuidance(
        rule_id=rule_id,
        target=target,
        reason=reason_text,
        refusal_reason=refusal_text,
        missing_evidence=missing,
        affected_elements=elems,
        recommended_action=_ACTIONS.get(rule_id, _DEFAULT_ACTION),
        verification_steps=tuple(steps),
    )


def guidance_from_request(
    request: Any,
    *,
    reason: str = "",
    refusal_reason: str = "",
    missing_evidence: tuple[str, ...] | list[str] = (),
) -> ManualReviewGuidance:
    """Build guidance from a RepairRequest-shaped object."""
    nodes = getattr(request, "nodes", ()) or ()
    selectors: list[str] = []
    target = ""
    for node in nodes:
        for selector in getattr(node, "selectors", ()) or ():
            selectors.append(str(selector))
        if not target:
            snippet = str(getattr(node, "html_snippet", "") or "").strip()
            if snippet:
                target = snippet[:160]
    if not target and selectors:
        target = selectors[0]
    return build_manual_review_guidance(
        str(getattr(request, "rule_id", "") or ""),
        target=target,
        reason=reason,
        refusal_reason=refusal_reason,
        missing_evidence=missing_evidence,
        affected_elements=selectors or ([target] if target else []),
    )


__all__ = [
    "ManualReviewGuidance",
    "build_manual_review_guidance",
    "guidance_from_request",
]
