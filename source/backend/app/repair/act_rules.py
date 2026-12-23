"""W3C ACT Rules Format 1.1 structured rule registry for AccessLens Phase 4.

The registry stores ACT rules as structured data, not as prose only. Selected
deterministic checks are implemented where the evidence AccessLens already
captures is sufficient and the outcome can be computed without guessing.

This registry does not claim complete WCAG compliance from partial automated
checks. Automated outcomes are one of:
- pass: the rule's expectations are met for the captured evidence
- fail: the rule's expectations are not met for the captured evidence
- incomplete: the captured evidence is not sufficient to decide
- notApplicable/none: the rule does not apply to the captured target

Manual review cases are tracked separately and are never reported as resolved
by automation alone.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any


# ---------------------------------------------------------------------------
# ACT rule data model
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ActRule:
    """One W3C ACT rule in the registry.

    Fields follow the ACT Rules Format 1.1 structure as far as AccessLens stores
    it: identifier, name, description, guidance, WCAG mapping, and the selected
    rule's applicability and expectations in structured form.
    """

    id: str
    name: str
    summary: str
    description: str
    guidance: str
    wcag_mapping: tuple[str, ...]
    level: str | None = None
    precision: str | None = None
    subsumed_by: tuple[str, ...] = field(default_factory=tuple)
    assistive_technology_agnostic: bool = True
    applies_to: tuple[str, ...] = field(default_factory=tuple)
    expectations: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    examples: tuple[dict[str, str], ...] = field(default_factory=tuple)
    references: tuple[str, ...] = field(default_factory=tuple)

    #: Outcome type produced by AccessLens for this rule when evidence is sufficient.
    #: One of "pass", "fail", "incomplete", "notApplicable".
    automated_outcome: str | None = None

    #: When True, AccessLens treats missing evidence as incomplete rather than fail.
    incomplete_from_missing_evidence: bool = False

    # --- ACT Rules Format 1.1 audit metadata (Phase 4B) --------------------
    source: str = "accesslens-internal"
    act_rule_id: str | None = None
    rule_status: str = "internal"
    rule_version: str = "AccessLens Phase 4B internal registry v1"
    format_version: str = "ACT Rules Format 1.1"
    source_url: str | None = None
    applicability: str = ""
    background: str = ""
    related_act_rules: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True, slots=True)
class ActOutcome:
    """An ACT rule outcome for one target element.

    This is intentionally separate from a WCAG pass/fail claim. ACT outcomes
    describe whether the selected rule's expectations were met for the captured
    evidence, and whether the rule was applicable to the target.
    """

    rule_id: str
    outcome: str  # pass | fail | incomplete | notApplicable
    target: str
    evidence: dict[str, Any]
    notes: list[str] = field(default_factory=list)
    manual_review: bool = False


# ---------------------------------------------------------------------------
# Selected ACT rules that AccessLens can support deterministically
# ---------------------------------------------------------------------------

# These are representative, approved ACT rules that map to rules AccessLens
# already captures, plus a few that AccessLens is extending in Phase 4. The
# values are structured enough to be readable and testable.

ACT_RULES: dict[str, ActRule] = {
    "button-name": ActRule(
        id="button-name",
        name="Button name from content",
        summary="A button has an accessible name from its content or an equivalent attribute.",
        description=(
            "This rule checks that each button element has an accessible name. "
            "The accessible name can come from the button's text content, an "
            "aria-label, an aria-labelledby pointing to visible text, or a title "
            "attribute used as a last resort. An empty button, an icon-only button "
            "with no text alternative, or a button whose only content is hidden or "
            "aria-hidden fails this rule."
        ),
        guidance=(
            "Check each button for text content or an authoritative accessible-name "
            "attribute. icon-only buttons need a text alternative that describes the "
            "action. A title attribute is a fallback and is weaker than visible text "
            "or aria-label."
        ),
        wcag_mapping=("wcag21412", "wcag21253"),
        level="AA",
        precision="high",
        applies_to=("button",),
        expectations=(
            {"description": "The button has visible text content that gives it an accessible name.", "partial": False},
            {"description": "The button has an aria-label that gives it an accessible name.", "partial": False},
            {"description": "The button has an aria-labelledby that references visible text.", "partial": False},
            {"description": "The button has a title attribute used as a fallback accessible name.", "partial": True},
        ),
        examples=(
            {"passed": "<button>Save changes</button>", "failed": "<button><svg aria-hidden='true'></svg></button>"},
        ),
        references=(
            "https://www.w3.org/WAI/ARIA/apg/practices/#button",
            "https://www.w3.org/TR/accname-1.1/",
        ),
        automated_outcome="fail",
        incomplete_from_missing_evidence=True,
    ),
    "link-name": ActRule(
        id="link-name",
        name="Link name from content",
        summary="A link has an accessible name from its content or an equivalent attribute.",
        description=(
            "This rule checks that each link has an accessible name. The accessible "
            "name can come from the link's text content, an aria-label, an "
            "aria-labelledby pointing to visible text, or a title attribute used as "
            "a last resort. An empty link, an image-only link with no alt text, or a "
            "link whose only content is hidden or aria-hidden fails this rule."
        ),
        guidance=(
            "Check each link for text content or an authoritative accessible-name "
            "attribute. Links that rely on a title attribute or placeholder text may "
            "pass the automated check but still fail WCAG 2.4.4 out of context. "
            "'click here' and 'read more' are weak link text and should be reviewed."
        ),
        wcag_mapping=("wcag21412", "wcag21244"),
        level="AA",
        precision="high",
        applies_to=("a",),
        expectations=(
            {"description": "The link has visible text content that gives it an accessible name.", "partial": False},
            {"description": "The link has an aria-label that gives it an accessible name.", "partial": False},
            {"description": "The link has an aria-labelledby that references visible text.", "partial": False},
            {"description": "The link has an image child with meaningful alt text.", "partial": False},
            {"description": "The link has a title attribute used as a fallback accessible name.", "partial": True},
        ),
        examples=(
            {"passed": "<a href='/docs'>Documentation</a>", "failed": "<a href='/x'><img alt=''></a>"},
        ),
        references=(
            "https://www.w3.org/TR/ACT-RULES-Format-1.1/",
            "https://www.w3.org/WAI/ARIA/apg/practices/#link",
        ),
        automated_outcome="fail",
        incomplete_from_missing_evidence=True,
    ),
    "label": ActRule(
        id="label",
        name="Label for form control",
        summary="Each form control has a programmatically associated label.",
        description=(
            "This rule checks that each input, select, and textarea has a "
            "programmatically associated label. A label can come from a label "
            "element with a for attribute that matches the control's id, from an "
            "aria-label, from an aria-labelledby pointing to visible text, or from "
            "wrapping the control in a label element. A placeholder alone is not a "
            "label because it disappears as soon as typing starts."
        ),
        guidance=(
            "Check each form control for a programmatically associated label. A "
            "placeholder, title, or nearby text is not a sufficient label by itself "
            "unless it is programmatically associated. Stronger patterns use a "
            "visible label element, aria-label, or aria-labelledby."
        ),
        wcag_mapping=("wcag21412", "wcag21332"),
        level="A",
        precision="high",
        applies_to=("input", "select", "textarea"),
        expectations=(
            {"description": "The control has a label element with a matching for attribute.", "partial": False},
            {"description": "The control is wrapped in a label element.", "partial": False},
            {"description": "The control has an aria-label that gives it a name.", "partial": False},
            {"description": "The control has an aria-labelledby that references visible text.", "partial": False},
        ),
        examples=(
            {"passed": "<label for='email'>Email</label><input id='email'>", "failed": "<input placeholder='Email'>"},
        ),
        references=(
            "https://www.w3.org/TR/ACT-RULES-Format-1.1/",
            "https://www.w3.org/WAI/ARIA/apg/practices/#form",
        ),
        automated_outcome="fail",
        incomplete_from_missing_evidence=True,
    ),
    "image-alt": ActRule(
        id="image-alt",
        name="Image alternative text",
        summary="Each image that is not purely decorative has a text alternative.",
        description=(
            "This rule checks that each img element has an alt attribute. A missing "
            "alt attribute fails the rule. An empty alt attribute pass for decorative "
            "images. A meaningful image needs a non-empty alt text that describes its "
            "purpose. An image with role='presentation' and empty alt is treated as "
            "decorative."
        ),
        guidance=(
            "Check each image for its purpose. Decorative images should have empty "
            "alt. Meaningful images need alt text that states their purpose. An image "
            "with role='img' and aria-label may still need an alt attribute for HTML "
            "validation; the automated check treats this as ambiguous and routes it "
            "to manual review."
        ),
        wcag_mapping=("wcag21111",),
        level="A",
        precision="high",
        applies_to=("img",),
        expectations=(
            {"description": "The image has a non-empty alt attribute that describes its purpose.", "partial": False},
            {"description": "The image has an empty alt attribute and is decorative.", "partial": False},
            {"description": "The image has role='presentation' and empty alt and is removed from the accessibility tree.", "partial": False},
        ),
        examples=(
            {"passed": "<img alt='Quarterly sales chart'>", "failed": "<img src='chart.png'>"},
        ),
        references=(
            "https://www.w3.org/TR/ACT-RULES-Format-1.1/",
            "https://www.w3.org/WAI/ARIA/apg/practices/#image",
        ),
        automated_outcome="fail",
        incomplete_from_missing_evidence=True,
    ),
    "label-content-name-mismatch": ActRule(
        id="label-content-name-mismatch",
        name="Label in name",
        summary="The accessible name of an element contains its visible label text.",
        description=(
            "This rule checks that the accessible name of an element contains the "
            "visible text that appears on it. This supports speech-input users who "
            "say the words they see. A mismatch between the visible label and the "
            "accessible name fails this rule."
        ),
        guidance=(
            "Compare the visible text on the element with the accessible name it "
            "exposes. The visible text must be part of the accessible name. WAI-ARIA "
            "practice recommends that the accessible name begin with the visible text "
            "when practical."
        ),
        wcag_mapping=("wcag21253",),
        level="A",
        precision="high",
        applies_to=("button", "a", "input", "select", "textarea"),
        expectations=(
            {"description": "The accessible name contains the visible label text.", "partial": False},
        ),
        examples=(
            {"passed": "<button aria-label='Save draft'>Save draft</button>", "failed": "<button aria-label='Remove'>Delete</button>"},
        ),
        references=(
            "https://www.w3.org/WAI/ARIA/apg/practices/#label-in-name",
            "https://www.w3.org/TR/accname-1.1/",
        ),
        automated_outcome="fail",
        incomplete_from_missing_evidence=True,
    ),
    "tabindex": ActRule(
        id="tabindex",
        name="No positive tabindex",
        summary="Positive tabindex values that reorder focus are not used.",
        description=(
            "This rule checks that no element has a positive tabindex value. A "
            "positive tabindex changes the focus order in a way that can break the "
            "reading order and keyboard navigation. Tabindex='0' and tabindex='-1' "
            "are allowed."
        ),
        guidance=(
            "Check each element for a positive tabindex. If one is present, remove "
            "it and fix the DOM order instead. Positive tabindex is rarely the right "
            "fix for focus order problems."
        ),
        wcag_mapping=("wcag21243",),
        level="A",
        precision="high",
        applies_to=("*",),
        expectations=(
            {"description": "The element does not have a positive tabindex value.", "partial": False},
        ),
        examples=(
            {"passed": "<button tabindex='0'>Go</button>", "failed": "<button tabindex='3'>Go</button>"},
        ),
        references=(
            "https://www.w3.org/TR/ACT-RULES-Format-1.1/",
            "https://www.w3.org/WAI/ARIA/apg/practices/#focus",
        ),
        automated_outcome="fail",
        incomplete_from_missing_evidence=False,
    ),
    "html-has-lang": ActRule(
        id="html-has-lang",
        name="HTML lang attribute",
        summary="The html element declares the page's primary language.",
        description=(
            "This rule checks that the html element has a lang attribute with a valid "
            "language tag. A missing or invalid lang attribute fails the rule. This "
            "affects screen reader pronunciation for the whole page."
        ),
        guidance=(
            "Check the html element for a valid lang attribute that matches the page's "
            "primary language. A missing lang attribute fails this rule. A wrong "
            "language can make a screen reader choose the wrong voice."
        ),
        wcag_mapping=("wcag311",),
        level="A",
        precision="high",
        applies_to=("html",),
        expectations=(
            {"description": "The html element has a valid lang attribute.", "partial": False},
        ),
        examples=(
            {"passed": "<html lang='en'>", "failed": "<html>"},
        ),
        references=(
            "https://www.w3.org/TR/ACT-RULES-Format-1.1/",
            "https://www.w3.org/TR/html-lang-valid/",
        ),
        automated_outcome="fail",
        incomplete_from_missing_evidence=False,
    ),
    "aria-dialog-name": ActRule(
        id="aria-dialog-name",
        name="Dialog name",
        summary="A dialog element or role has an accessible name.",
        description=(
            "This rule checks that each element with role='dialog' has an accessible "
            "name from aria-label, aria-labelledby, or title. A dialog without a name "
            "fails this rule because assistive technology cannot identify its purpose."
        ),
        guidance=(
            "Check each dialog for an accessible name. A dialog without a name fails "
            "this rule. The name should describe the dialog's purpose, not just repeat "
            "'dialog'."
        ),
        wcag_mapping=("wcag21412",),
        level="A",
        precision="high",
        applies_to=("dialog",),
        expectations=(
            {"description": "The dialog has an aria-label that gives it a name.", "partial": False},
            {"description": "The dialog has an aria-labelledby that references visible text.", "partial": False},
        ),
        examples=(
            {"passed": "<div role='dialog' aria-label='Confirmation'>", "failed": "<div role='dialog'>"},
        ),
        references=(
            "https://www.w3.org/TR/ACT-RULES-Format-1.1/",
            "https://www.w3.org/WAI/ARIA/apg/practices/#dialog",
        ),
        automated_outcome="fail",
        incomplete_from_missing_evidence=True,
    ),
    "form-field-multiple-labels": ActRule(
        id="form-field-multiple-labels",
        name="Form field has one label",
        summary="A form control has exactly one programmatic label.",
        description=(
            "This rule checks that each form control has at most one programmatic "
            "label. Multiple label elements, or a label plus an aria-label that "
            "conflicts, can make the accessible name ambiguous or duplicated."
        ),
        guidance=(
            "Check each form control for the number of programmatic labels. If there "
            "is more than one, keep the one that matches the visible text and remove "
            "or reconcile the other. Description text can supplement a label without "
            "becoming a second label."
        ),
        wcag_mapping=("wcag21332", "wcag21412"),
        level="A",
        precision="high",
        applies_to=("input", "select", "textarea"),
        expectations=(
            {"description": "The control has at most one programmatic label.", "partial": False},
        ),
        examples=(
            {"passed": "<label for='name'>Name</label><input id='name'>", "failed": "<label for='x'>A</label><label for='x'>B</label><input id='x'>"},
        ),
        references=(
            "https://www.w3.org/TR/ACT-RULES-Format-1.1/",
            "https://www.w3.org/WAI/ARIA/apg/practices/#form",
        ),
        automated_outcome="fail",
        incomplete_from_missing_evidence=True,
    ),
    "nested-interactive": ActRule(
        id="nested-interactive",
        name="No nested interactive controls",
        summary="An interactive control is not nested inside another interactive control.",
        description=(
            "This rule checks that no interactive element is nested inside another "
            "interactive element. Nested interactive controls can make focus and "
            "activation unpredictable for keyboard and screen reader users."
        ),
        guidance=(
            "Check each interactive element for interactive children or a interactive "
            "parent. If one is found, flatten the structure so only one element is "
            "interactive per gesture. This is frequently a manual-review case because "
            "the fix depends on the component's intent."
        ),
        wcag_mapping=("wcag21412", "wcag21211"),
        level="A",
        precision="high",
        applies_to=("a", "button", "input", "select", "textarea"),
        expectations=(
            {"description": "The target does not contain an interactive child element.", "partial": False},
            {"description": "The target is not nested inside another interactive element.", "partial": False},
        ),
        examples=(
            {"passed": "<button>Open menu</button>", "failed": "<a href='#'><button>Open menu</button></a>"},
        ),
        references=(
            "https://www.w3.org/TR/ACT-RULES-Format-1.1/",
            "https://www.w3.org/WAI/ARIA/apg/practices/#button",
        ),
        automated_outcome="fail",
        incomplete_from_missing_evidence=False,
    ),
    "aria-allowed-attr": ActRule(
        id="aria-allowed-attr",
        name="ARIA attribute allowed for role",
        summary="ARIA attributes on an element are allowed for its role.",
        description=(
            "This rule checks that ARIA attributes on an element are allowed for its "
            "role. An attribute that is not allowed for the role fails this rule."
        ),
        guidance=(
            "Check each ARIA attribute on the element against the role's allowed "
            "attributes. If an attribute is not allowed, remove it or change the role. "
            "Native HTML elements often carry the needed semantics without ARIA."
        ),
        wcag_mapping=("wcag21412",),
        level="A",
        precision="high",
        applies_to=("*",),
        expectations=(
            {"description": "Every ARIA attribute on the element is allowed for its role.", "partial": False},
        ),
        examples=(
            {"passed": "<button aria-label='Close'>", "failed": "<button aria-checked='true'>"},
        ),
        references=(
            "https://www.w3.org/TR/ACT-RULES-Format-1.1/",
            "https://www.w3.org/TR/wai-aria-1.2/",
        ),
        automated_outcome="fail",
        incomplete_from_missing_evidence=False,
    ),
    "aria-required-attr": ActRule(
        id="aria-required-attr",
        name="ARIA attribute required for role",
        summary="An element with an ARIA role has the attributes that role requires.",
        description=(
            "This rule checks that each element with an ARIA role has the attributes "
            "that the role requires. A missing required attribute fails this rule."
        ),
        guidance=(
            "Check each element's role for required attributes. If one is missing, add "
            "it or replace the element with the native HTML element that carries the "
            "semantics."
        ),
        wcag_mapping=("wcag21412",),
        level="A",
        precision="high",
        applies_to=("*",),
        expectations=(
            {"description": "The element has the attributes required by its role.", "partial": False},
        ),
        examples=(
            {"passed": "<div role='checkbox' aria-checked='false'>", "failed": "<div role='checkbox'>"},
        ),
        references=(
            "https://www.w3.org/TR/ACT-RULES-Format-1.1/",
            "https://www.w3.org/TR/wai-aria-1.2/",
        ),
        automated_outcome="fail",
        incomplete_from_missing_evidence=False,
    ),
    "color-contrast": ActRule(
        id="color-contrast",
        name="Color contrast minimum",
        summary="Text meets the minimum contrast ratio for its size and weight.",
        description=(
            "This rule checks that the contrast ratio between text and its background "
            "meets the WCAG 1.4.3 thresholds: 4.5:1 for normal text and 3:1 for large "
            "text. A text over a background image or gradient is an ambiguous case that "
            "often requires manual review."
        ),
        guidance=(
            "Check the computed foreground and background colors and compare the ratio "
            "with the appropriate threshold. Text over an image, gradient, or "
            "transparent background may need manual review because the rendered "
            "background cannot always be measured from CSS alone."
        ),
        wcag_mapping=("wcag21443",),
        level="AA",
        precision="medium",
        applies_to=("*",),
        expectations=(
            {"description": "The text meets the contrast threshold for its size and weight.", "partial": False},
        ),
        examples=(
            {"passed": "<p style='color:#111;background:#fff'>Text</p>", "failed": "<p style='color:#888;background:#fff'>Text</p>"},
        ),
        references=(
            "https://www.w3.org/TR/ACT-RULES-Format-1.1/",
            "https://www.w3.org/WAI/ARIA/apg/practices/#color-contrast",
        ),
        automated_outcome="fail",
        incomplete_from_missing_evidence=True,
    ),
    "region": ActRule(
        id="region",
        name="Landmark regions",
        summary="All content belongs to a landmark region.",
        description=(
            "This rule checks that all content is contained within a landmark region. "
            "Content outside any landmark may be hard to reach with landmark "
            "navigation."
        ),
        guidance=(
            "Check whether the content is inside a native landmark element or an "
            "element with an ARIA landmark role. If content is outside all landmarks, "
            "wrap it in or move it to an appropriate region."
        ),
        wcag_mapping=("wcag2131", "wcag21241"),
        level="A",
        precision="medium",
        applies_to=("*",),
        expectations=(
            {"description": "The content is inside a landmark region.", "partial": False},
        ),
        examples=(
            {"passed": "<main>...</main>", "failed": "<div class='content'>...</div> outside any landmark"},
        ),
        references=(
            "https://www.w3.org/TR/ACT-RULES-Format-1.1/",
            "https://www.w3.org/WAI/ARIA/apg/practices/#landmark",
        ),
        automated_outcome="fail",
        incomplete_from_missing_evidence=True,
    ),
}


# ---------------------------------------------------------------------------
# Phase 4B ACT audit metadata
# ---------------------------------------------------------------------------
# Official W3C ACT rule records are distinguished from internally authored
# AccessLens checks. IDs and URLs were checked against
# https://www.w3.org/WAI/standards-guidelines/act/rules/ on 2026-12-17.
_ACT_AUDIT_METADATA: dict[str, dict[str, Any]] = {
    "button-name": {
        "source": "w3c-act", "act_rule_id": "97a4e1", "rule_status": "approved",
        "rule_version": "W3C ACT rule 97a4e1 (accessed 2026-12-17)",
        "source_url": "https://www.w3.org/WAI/standards-guidelines/act/rules/97a4e1/",
        "applicability": "Elements in the accessibility tree with semantic role button, except input type=image.",
        "background": "A button without an accessible name cannot be identified by assistive technology. ACT 97a4e1 maps to WCAG 4.1.2.",
    },
    "link-name": {
        "source": "w3c-act", "act_rule_id": "c487ae", "rule_status": "approved",
        "rule_version": "W3C ACT rule c487ae latest version 31 August 2023",
        "source_url": "https://www.w3.org/WAI/standards-guidelines/act/rules/c487ae/",
        "applicability": "HTML elements in the accessibility tree with an inheriting semantic role of link.",
        "background": "Links need non-empty accessible names so users understand their purpose. ACT c487ae maps to WCAG 4.1.2, 2.4.4 and 2.4.9.",
    },
    "label": {
        "source": "w3c-act", "act_rule_id": "e086e5", "rule_status": "proposed",
        "rule_version": "W3C ACT rule e086e5 proposed/current page (accessed 2026-12-17)",
        "source_url": "https://www.w3.org/WAI/standards-guidelines/act/rules/e086e5/",
        "applicability": "Elements in the accessibility tree with form-field roles such as textbox, checkbox, radio, combobox, listbox, searchbox, slider, spinbutton or switch.",
        "background": "Form fields need non-empty accessible names so users know what to enter. ACT e086e5 maps to WCAG 4.1.2 and covers programmatic labels, not placeholders alone.",
    },
    "image-alt": {
        "source": "w3c-act", "act_rule_id": "23a2a8", "rule_status": "approved",
        "rule_version": "W3C ACT rule 23a2a8 (accessed 2026-12-17)",
        "source_url": "https://www.w3.org/WAI/standards-guidelines/act/rules/23a2a8/",
        "applicability": "HTML img elements and elements with semantic role img, except programmatically hidden elements.",
        "background": "Images need a non-empty accessible name or a decorative role. ACT 23a2a8 maps to WCAG 1.1.1; AccessLens also carries a manual-review path for meaningful images.",
        "related_act_rules": ("qt1vmo",),
    },
    "label-content-name-mismatch": {
        "source": "w3c-act", "act_rule_id": "2ee8b8", "rule_status": "proposed",
        "rule_version": "W3C ACT rule 2ee8b8 proposed (accessed 2026-12-17)",
        "source_url": "https://www.w3.org/WAI/standards-guidelines/act/rules/2ee8b8/",
        "applicability": "Widget-role elements with name from content, visible text, and aria-label or aria-labelledby.",
        "background": "The visible label should be part of the accessible name so speech-input users can address the control. ACT 2ee8b8 maps to WCAG 2.5.3.",
    },
    "tabindex": {
        "source": "accesslens-internal", "rule_status": "internal",
        "applicability": "Any HTML element with a tabindex attribute (AccessLens target check).",
        "background": "Internal AccessLens check for positive tabindex values that reorder focus. Not an official W3C ACT rule; aligned with WCAG 2.4.3.",
    },
    "html-has-lang": {
        "source": "w3c-act", "act_rule_id": "b5c3f8", "rule_status": "approved",
        "rule_version": "W3C ACT rule b5c3f8 latest 31 August 2023; related bf051a latest 28 January 2022",
        "source_url": "https://www.w3.org/WAI/standards-guidelines/act/rules/b5c3f8/",
        "applicability": "HTML document element in a top-level browsing context with an HTML document.",
        "background": "The page language must be declared so assistive technology chooses the right voice. ACT b5c3f8 tests presence of lang; ACT bf051a tests that the tag is valid. AccessLens combines both into this check.",
        "related_act_rules": ("bf051a",),
    },
    "aria-dialog-name": {
        "source": "accesslens-internal", "rule_status": "internal",
        "applicability": "Elements with role dialog or native dialog elements in the captured document.",
        "background": "Internal AccessLens check aligned with WCAG 4.1.2 and WAI-ARIA dialog naming practice. No verified official W3C ACT identifier is claimed.",
    },
    "form-field-multiple-labels": {
        "source": "accesslens-internal", "rule_status": "internal",
        "applicability": "Form controls (input, select, textarea) with one or more programmatic labels.",
        "background": "Internal AccessLens check for duplicate or conflicting labels. Not an official W3C ACT rule; WCAG 3.3.2 and 4.1.2 motivate the check.",
    },
    "nested-interactive": {
        "source": "accesslens-internal", "rule_status": "internal",
        "applicability": "Interactive elements (a, button, input, select, textarea) that contain or sit inside another interactive control.",
        "background": "Internal AccessLens check aligned with WCAG 4.1.2 and 2.1.1. No verified official W3C ACT identifier is claimed.",
    },
    "aria-allowed-attr": {
        "source": "w3c-act", "act_rule_id": "5c01ea", "rule_status": "proposed",
        "rule_version": "W3C ACT rule 5c01ea proposed, updated 20 August 2026",
        "source_url": "https://www.w3.org/WAI/standards-guidelines/act/rules/5c01ea/",
        "applicability": "WAI-ARIA states or properties specified on an HTML or SVG element included in the accessibility tree.",
        "background": "ARIA attributes must be allowed for the element's semantic role; invalid ARIA can create false states. ACT 5c01ea is proposed and is the closest official ACT record for this check.",
    },
    "aria-required-attr": {
        "source": "w3c-act", "act_rule_id": "4e8ab6", "rule_status": "proposed",
        "rule_version": "W3C ACT rule 4e8ab6 proposed (accessed 2026-12-17)",
        "source_url": "https://www.w3.org/WAI/standards-guidelines/act/rules/4e8ab6/",
        "applicability": "HTML or SVG elements included in the accessibility tree with an explicit semantic role.",
        "background": "Roles with required states must declare them; missing required ARIA breaks component semantics. ACT 4e8ab6 is proposed and covers required states and properties.",
    },
    "color-contrast": {
        "source": "w3c-act", "act_rule_id": "afw4f7", "rule_status": "approved",
        "rule_version": "W3C ACT rule afw4f7 (accessed 2026-12-17)",
        "source_url": "https://www.w3.org/WAI/standards-guidelines/act/rules/afw4f7/",
        "applicability": "Visible text characters that are children of an HTML element, except text in disabled components.",
        "background": "Text needs enough contrast to be readable. ACT afw4f7 maps to WCAG 1.4.3; text over images or gradients still needs rendered checking.",
    },
    "region": {
        "source": "accesslens-internal", "rule_status": "internal",
        "applicability": "Content elements in the captured document that are not inside a landmark region.",
        "background": "Internal AccessLens check aligned with WCAG 1.3.1 and 2.4.1. No verified official W3C ACT identifier is claimed.",
    },
}

for _rule_key, _metadata in _ACT_AUDIT_METADATA.items():
    if _rule_key in ACT_RULES:
        ACT_RULES[_rule_key] = replace(ACT_RULES[_rule_key], **_metadata)


def audit_act_registry() -> dict[str, Any]:
    """Audit every registry entry against ACT Rules Format 1.1 metadata needs."""
    required = (
        "id", "name", "description", "applicability", "expectations",
        "examples", "background", "references", "source", "rule_version",
        "wcag_mapping",
    )
    official: list[str] = []
    proposed: list[str] = []
    internal: list[str] = []
    missing: dict[str, list[str]] = {}
    for rule_id, rule in ACT_RULES.items():
        missing_fields = [name for name in required if not getattr(rule, name)]
        if rule.source == "w3c-act":
            if not rule.act_rule_id or not rule.source_url:
                missing_fields.append("act_rule_id/source_url")
            (proposed if rule.rule_status == "proposed" else official).append(rule_id)
        else:
            internal.append(rule_id)
        if missing_fields:
            missing[rule_id] = sorted(set(missing_fields))
    return {
        "format_version": "ACT Rules Format 1.1",
        "total_rules": len(ACT_RULES),
        "official_w3c_rules": sorted(official),
        "proposed_w3c_rules": sorted(proposed),
        "internal_accesslens_rules": sorted(internal),
        "missing_metadata": missing,
        "complete": not missing,
    }


# ---------------------------------------------------------------------------
# Phase 4 ACT rule helpers
# ---------------------------------------------------------------------------

def get_act_rule(rule_id: str) -> ActRule | None:
    """Return the registered ACT rule for the given identifier, if any."""
    return ACT_RULES.get(rule_id)


def act_outcome_from_evidence(rule_id: str, target: str, evidence: dict[str, Any]) -> ActOutcome:
    """Compute an ACT outcome for one target from the captured evidence.

    This intentionally returns an ACT rule outcome, not a WCAG conformance claim.
    Where the evidence is insufficient, the outcome is "incomplete" so the case
    can be routed to manual review instead of being reported as decided.
    """
    rule = get_act_rule(rule_id)
    if rule is None:
        return ActOutcome(
            rule_id=rule_id,
            outcome="notApplicable",
            target=target,
            evidence=evidence,
            notes=[f"No ACT rule registered for {rule_id!r} in AccessLens."],
            manual_review=True,
        )

    # An explicit notApplicable evidence status is its own ACT outcome; it is
    # never collapsed into incomplete/pass/fail.
    if evidence.get("status") == "notApplicable" or evidence.get("applicable") is False:
        return ActOutcome(
            rule_id=rule_id,
            outcome="notApplicable",
            target=target,
            evidence=evidence,
            notes=[f"Rule {rule_id!r} does not apply to this target."],
            manual_review=False,
        )

    # Deterministic pass/fail rules that AccessLens can decide from captured markup.
    if rule.automated_outcome == "fail":
        failed = evidence.get("failed") or evidence.get("violation")
        if failed:
            return ActOutcome(
                rule_id=rule_id,
                outcome="fail",
                target=target,
                evidence=evidence,
                notes=evidence.get("notes", []),
            )
        if evidence.get("passed") or evidence.get("ok"):
            return ActOutcome(
                rule_id=rule_id,
                outcome="pass",
                target=target,
                evidence=evidence,
                notes=evidence.get("notes", []),
            )
        return ActOutcome(
            rule_id=rule_id,
            outcome="incomplete",
            target=target,
            evidence=evidence,
            notes=["Evidence present but not sufficient to decide pass or fail."],
            manual_review=True,
        )

    # If the rule has a narrow applicability set and the target is not in it,
    # report notApplicable. For rules whose applicability set is "*", every target
    # is in scope.
    if rule.applies_to and "*" not in rule.applies_to:
        if target.lower() not in {t.lower() for t in rule.applies_to}:
            return ActOutcome(
                rule_id=rule_id,
                outcome="notApplicable",
                target=target,
                evidence=evidence,
                notes=[f"Target {target!r} is not in the rule's applicability set."],
            )

    # Incomplete-from-missing-evidence handling is evaluated after the deterministic
    # pass/fail rules so that an explicit evidence status still wins.
    if rule.incomplete_from_missing_evidence:
        reason = evidence.get("reason") or evidence.get("status")
        if reason in {"insufficient_evidence", "unknown", "ambiguous", None} and not (evidence.get("failed") or evidence.get("passed") or evidence.get("ok")):
            return ActOutcome(
                rule_id=rule_id,
                outcome="incomplete",
                target=target,
                evidence=evidence,
                notes=[f"Insufficient evidence to decide {rule_id!r}; manual review needed."],
                manual_review=True,
            )

    return ActOutcome(
        rule_id=rule_id,
        outcome="notApplicable",
        target=target,
        evidence=evidence,
        notes=[f"Rule {rule_id!r} is registered but has no automated outcome path yet."],
        manual_review=True,
    )


def act_manual_review_cases() -> tuple[ActRule, ...]:
    """Return the ACT rules that AccessLens currently routes to manual review."""
    return tuple(
        rule for rule in ACT_RULES.values() if rule.incomplete_from_missing_evidence or rule.automated_outcome is None
    )
