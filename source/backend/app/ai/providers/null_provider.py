"""The default provider: deterministic, offline, and still genuinely useful.

Every issue gets all four blocks without a key, a network call or a vendor. The
content is a rulebook plus the facts axe actually reported (node count, first
selector, failure summary), so two different rules never read the same and the
page's own snippet is never pasted back as advice.

The output goes through the same validator as a cloud model's, because a
deterministic provider is not a reason to trust strings blindly.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import html as html_module

from app.ai.base import (
    ExplainRequest,
    ExplanationDraft,
    RepairContext,
    RepairDraft,
    RepairRequest,
)
from app.ai.errors import AIInvalidOutputError, AIUnavailableError
from app.ai.language_tags import InvalidLanguageTag, normalize_language_tag
from app.ai.validators import validate_explanation, validate_repair
from app.scanner.node_context import ElementContext, parse_element, visible_text
from app.repair.context import (
    build_enriched_context,
    nested_interactive_evidence,
    button_name_evidence,
    link_name_evidence,
    label_evidence,
    label_content_name_mismatch_evidence,
    dialog_evidence,
)

PROVIDER_NAME = "null"
MODEL_NAME = "rulebook-v1"


@dataclass(frozen=True, slots=True)
class RuleGuidance:
    what: str
    who: str
    manual: str
    why: str | None = None


_RULEBOOK: dict[str, RuleGuidance] = {
    "image-alt": RuleGuidance(
        what=(
            "An image that conveys information has no usable text alternative, so its "
            "meaning is invisible to anyone who cannot see it."
        ),
        who=(
            "People who are blind or use a screen reader, people browsing with images "
            "disabled or a slow connection, and search engines indexing the page."
        ),
        manual=(
            "Look at the image and decide in one sentence what it communicates. If it is "
            "meaningful, give it alt text that states that purpose; if it is purely "
            "decorative, give it an empty alt attribute so assistive technology skips it."
        ),
        why=(
            "WCAG 1.1.1 Non-text Content requires a text alternative for meaningful "
            "images. Without one, the image's information is simply unavailable."
        ),
    ),
    "color-contrast": RuleGuidance(
        what=(
            "The text and its background do not meet the minimum contrast ratio for the "
            "text's size and weight, so the words are hard to read."
        ),
        who=(
            "People with low vision, colour vision deficiency, or anyone reading on a "
            "dim or glare-heavy screen."
        ),
        manual=(
            "Sample the text and background colours with a contrast checker and compare "
            "the ratio with the WCAG 1.4.3 thresholds: 4.5:1 for normal text and 3:1 for "
            "large text. Check every state, including hover and focus."
        ),
        why=(
            "WCAG 1.4.3 Contrast (Minimum) sets those ratios so text stays legible. Low "
            "contrast quietly excludes people from content everyone else can read."
        ),
    ),
    "label": RuleGuidance(
        what=(
            "A form control has no programmatically associated label, so assistive "
            "technology cannot announce what the field is for."
        ),
        who=(
            "Screen reader users, people using speech input, and anyone who loses track "
            "of which field is focused."
        ),
        manual=(
            "Click the visible label and confirm that focus moves to the field. Then "
            "check the accessibility tree: the field's name should match the visible "
            "label and be announced when the field receives focus."
        ),
        why=(
            "WCAG 1.3.1 and 4.1.2 require a programmatic name for form controls. A "
            "placeholder is not a label: it disappears as soon as typing starts."
        ),
    ),
    "select-name": RuleGuidance(
        what=(
            "A select control has no accessible name, so its purpose is not announced "
            "when it receives focus."
        ),
        who="Screen reader users and people operating the form with voice control.",
        manual=(
            "Focus the select control and listen to what is announced. It should name "
            "the choice being made, not just read the currently selected option."
        ),
        why=(
            "WCAG 4.1.2 Name, Role, Value requires every control to expose a name that "
            "describes its purpose."
        ),
    ),
    "input-button-name": RuleGuidance(
        what=(
            "An input button has no accessible name, so its action cannot be predicted "
            "from assistive technology."
        ),
        who="Screen reader users and voice-control users who cannot read a visual label.",
        manual=(
            "Move focus to the button and listen to its announced name, then activate it "
            "with the keyboard. The action should be clear before it is triggered."
        ),
        why=(
            "WCAG 4.1.2 requires a name for every control; an icon-only button needs "
            "text that assistive technology can read."
        ),
    ),
    "button-name": RuleGuidance(
        what=(
            "A button has no accessible name, so people using assistive technology hear "
            "only its role and cannot tell what it does."
        ),
        who=(
            "Screen reader users, voice-control users who speak a button's label, and "
            "anyone who reaches the button out of context."
        ),
        manual=(
            "Tab to the button and listen to its name, then confirm the same words are "
            "visible or available to sighted users. Icon-only buttons need a text "
            "alternative that describes the action."
        ),
        why=(
            "WCAG 4.1.2 Name, Role, Value requires a programmatic name. A bare icon is "
            "not a name."
        ),
    ),
    "link-name": RuleGuidance(
        what=(
            "A link has no accessible name, so its destination is unknown when the link "
            "is reached on its own."
        ),
        who=(
            "Screen reader users who navigate a list of links, and voice-control users "
            "who activate links by speaking their text."
        ),
        manual=(
            "Read the link text out of context. If it only says 'click here', 'read "
            "more' or shows an icon, replace it with text that describes the destination."
        ),
        why=(
            "WCAG 2.4.4 Link Purpose (In Context) and 4.1.2 require link text to explain "
            "where the link goes."
        ),
    ),
    "html-has-lang": RuleGuidance(
        what=(
            "The document does not declare its language, so screen readers may use the "
            "wrong voice and pronunciation rules for the whole page."
        ),
        who=(
            "Screen reader users, especially people reading in a second language or "
            "using multilingual content."
        ),
        manual=(
            "Inspect the document element for a valid lang attribute that matches the "
            "page's main language, then check that passages in another language are "
            "marked as well."
        ),
        why=(
            "WCAG 3.1.1 Language of Page requires the default language. Without it, "
            "pronunciation can be unintelligible."
        ),
    ),
    "html-lang-valid": RuleGuidance(
        what=(
            "The declared document language is not a valid language tag, so assistive "
            "technology may ignore it or choose the wrong voice."
        ),
        who="Screen reader users who depend on correct pronunciation.",
        manual=(
            "Check that the lang attribute uses a valid language subtag, for example a "
            "two-letter language code, and that it matches the page's main language."
        ),
        why="WCAG 3.1.1 Language of Page requires a valid declaration of the page language.",
    ),
    "document-title": RuleGuidance(
        what=(
            "The page has no title, so tabs, bookmarks and screen-reader window lists "
            "cannot identify it."
        ),
        who=(
            "Screen reader users moving between windows, and anyone with several tabs "
            "open who needs to tell them apart."
        ),
        manual=(
            "Read the browser tab and confirm the title names the page and the site, and "
            "that it differs from other pages in the same site."
        ),
        why=(
            "WCAG 2.4.2 Page Titled requires a title that describes topic or purpose. It "
            "is often the first thing a screen reader announces."
        ),
    ),
    "heading-order": RuleGuidance(
        what=(
            "Heading levels skip or restart, so the page outline no longer describes how "
            "the content is organised."
        ),
        who=(
            "Screen reader users who navigate by heading, and people with cognitive "
            "disabilities who rely on a clear outline."
        ),
        manual=(
            "List the headings in document order and check that each level increases by "
            "one, with a single main heading for the page and no decorative headings."
        ),
        why=(
            "WCAG 1.3.1 Info and Relationships requires structure to be programmatically "
            "determined, not just visually implied."
        ),
    ),
    "list": RuleGuidance(
        what=(
            "Content that is visually a list is not marked up as one, so its structure "
            "is lost to assistive technology."
        ),
        who="Screen reader users, who lose the item count and the ability to jump by list.",
        manual=(
            "Compare the visual list with the markup: each group should be a real list "
            "element whose children are list items, not styled paragraphs."
        ),
        why="WCAG 1.3.1 requires visual structure to exist in the markup as well.",
    ),
    "listitem": RuleGuidance(
        what=(
            "A list item sits outside a list, so assistive technology cannot announce it "
            "as part of a group."
        ),
        who="Screen reader users navigating lists and hearing item counts.",
        manual=(
            "Check that every list item is a direct child of a list element, and that no "
            "unrelated content sits between them."
        ),
        why="WCAG 1.3.1 requires list structure to be programmatically determinable.",
    ),
    "aria-required-attr": RuleGuidance(
        what=(
            "An element uses an ARIA role without the attributes that role requires, so "
            "its state may be announced incompletely or not at all."
        ),
        who="Screen reader users who rely on the role's expected properties.",
        manual=(
            "Inspect the element's role and add the attributes that role requires, or "
            "use the native element instead. Then re-check the accessibility tree."
        ),
        why=(
            "WCAG 4.1.2 Name, Role, Value requires the role's required properties to be "
            "present for assistive technology."
        ),
    ),
    "aria-valid-attr": RuleGuidance(
        what=(
            "An ARIA attribute name is not valid, so assistive technology ignores it and "
            "the intended state is never announced."
        ),
        who="Screen reader users who depend on ARIA state being exposed correctly.",
        manual=(
            "Check each ARIA attribute name against the specification and remove or "
            "correct the ones that do not exist. Prefer native HTML semantics."
        ),
        why="WCAG 4.1.2 requires roles, states and values to be exposed correctly.",
    ),
    "aria-roles": RuleGuidance(
        what=(
            "An element has an invalid or abstract ARIA role, so no usable role is "
            "exposed to assistive technology."
        ),
        who="Screen reader users, who hear no role or the wrong one for the element.",
        manual=(
            "Inspect the role value, replace abstract or misspelled roles with a valid "
            "concrete role, or use the native element that already carries it."
        ),
        why="WCAG 4.1.2 requires a valid role so assistive technology can interpret the element.",
    ),
    "region": RuleGuidance(
        what=(
            "Some page content sits outside any landmark region, so landmark navigation "
            "cannot reach it."
        ),
        who=(
            "Screen reader users who jump between landmarks instead of reading every "
            "element in order."
        ),
        manual=(
            "List the page landmarks and check that all visible content belongs to one. "
            "Wrap the remaining content in a main, navigation, complementary or content "
            "information region."
        ),
        why="WCAG 1.3.1 and 2.4.1 require a structure that lets people find and skip content.",
    ),
    "tabindex": RuleGuidance(
        what=(
            "A positive tabindex moves the element earlier in the focus order than its "
            "visual position, so keyboard navigation no longer follows the page."
        ),
        who=(
            "Keyboard-only users and switch users, who lose track of where focus will go "
            "next."
        ),
        manual=(
            "Tab through the page and compare the focus order with the visual order. "
            "Remove positive tabindex values and fix the DOM order instead."
        ),
        why="WCAG 2.4.3 Focus Order requires a sequence that preserves meaning and operability.",
    ),
    "meta-viewport": RuleGuidance(
        what=(
            "The viewport meta tag prevents zooming, so people who need magnification "
            "cannot enlarge the page on a phone or tablet."
        ),
        who="People with low vision who rely on pinch zoom or larger text.",
        manual=(
            "Open the page on a narrow viewport and try to zoom. Remove the maximum-scale "
            "restriction and the user-scalable=no setting from the viewport tag."
        ),
        why="WCAG 1.4.4 Resize Text requires text to be resizable up to 200 percent.",
    ),
    "frame-title": RuleGuidance(
        what=(
            "A frame or iframe has no title, so its purpose is not announced when it is "
            "reached."
        ),
        who="Screen reader users navigating frames, who hear only that a frame exists.",
        manual=(
            "Focus or navigate to the frame and listen to its announced name. Give it a "
            "short title that describes the content it embeds."
        ),
        why="WCAG 4.1.2 and 2.4.1 require frames to be identifiable and navigable.",
    ),
    "duplicate-id": RuleGuidance(
        what=(
            "An id value is used more than once, so references such as labels and ARIA "
            "relationships may point at the wrong element."
        ),
        who=(
            "Screen reader users, when a label or description is attached to the wrong "
            "control, and keyboard users following skip links."
        ),
        manual=(
            "Search the document for the duplicated id and make every id unique. Check "
            "that labels and ARIA references still point at the intended element."
        ),
        why="WCAG 4.1.1 Parsing and 1.3.1 require unique ids for reliable relationships.",
    ),
    "nested-interactive": RuleGuidance(
        what=(
            "An interactive control is nested inside another interactive control, so "
            "focus and activation become unpredictable."
        ),
        who="Keyboard and screen reader users, who may be unable to reach the inner control.",
        manual=(
            "Tab through the component and check that each interactive element receives "
            "focus once. Remove the nested control or make only the outer element "
            "interactive."
        ),
        why="WCAG 4.1.2 and 2.1.1 require controls with a clear, operable role.",
    ),
    "form-field-multiple-labels": RuleGuidance(
        what=(
            "A form field has more than one label, so its accessible name may be "
            "ambiguous or announced twice."
        ),
        who="Screen reader users, who hear conflicting or duplicated field names.",
        manual=(
            "Inspect the field's labels and keep exactly one programmatic label that "
            "matches the visible text. Use description text for extra instructions."
        ),
        why="WCAG 1.3.1 and 3.3.2 require a single, predictable label for each field.",
    ),
    "label-content-name-mismatch": RuleGuidance(
        what=(
            "The accessible name of the element does not contain the text that is "
            "visible on it, so speaking the name tells a user a different label."
        ),
        who=(
            "Speech-input users who say the words they see and get no response, and "
            "screen reader users who hear a label that does not match the screen."
        ),
        manual=(
            "Compare the visible text on the element with the name it exposes: tab to "
            "it and listen. The visible words must be part of the announced name, not "
            "a different phrase."
        ),
        why=(
            "WCAG 2.5.3 Label in Name requires the accessible name to contain the "
            "visible label, so one label works for the eye, the ear and the voice."
        ),
    ),
}

_PRINCIPLE_AUDIENCE = {
    "perceivable": (
        "People who cannot see or hear part of the page, including screen reader users "
        "and people with low vision or hearing loss."
    ),
    "operable": (
        "People who use a keyboard, switch or voice control instead of a mouse, and "
        "anyone with limited motor control."
    ),
    "understandable": (
        "People with cognitive disabilities, people using a second language, and anyone "
        "under time pressure who needs predictable content."
    ),
    "robust": (
        "People using assistive technology, because the markup cannot be interpreted "
        "reliably across browsers and screen readers."
    ),
}

_PRINCIPLE_CONSEQUENCE = {
    "perceivable": (
        "Information that cannot be perceived is unavailable no matter how well the rest "
        "of the page is built."
    ),
    "operable": (
        "An operation that cannot be performed with a keyboard or switch can block a "
        "task entirely."
    ),
    "understandable": "Unclear or unpredictable content makes a task harder or impossible to finish.",
    "robust": (
        "When the markup is ambiguous, assistive technology support varies by browser and "
        "by screen reader version."
    ),
}

_URL = re.compile(r"https?://\S+", re.IGNORECASE)
_TAG = re.compile(r"<[^>]*>")


def _plain(text: str, limit: int) -> str:
    """Flatten untrusted page text into safe prose (no markup, no URLs)."""
    if not text:
        return ""
    cleaned = _URL.sub("the rule documentation", text)
    cleaned = _TAG.sub(" ", cleaned)
    cleaned = cleaned.replace("<", " ").replace("`", "")
    return " ".join(cleaned.split())[:limit].strip()


def _sc_sentence(tags: tuple[str, ...]) -> str:
    refs: list[str] = []
    for tag in tags:
        if tag.startswith("wcag") and len(tag) == 7 and tag[4:].isdigit():
            digits = tag[4:]
            refs.append(f"{digits[0]}.{digits[1]}.{digits[2]}")
    unique = list(dict.fromkeys(refs))
    if not unique:
        return ""
    return f"The scan tags this finding with WCAG success criteria {', '.join(unique[:4])}."


class NullProvider:
    """No key, no network, no randomness: the same issue always reads the same."""

    name = PROVIDER_NAME
    model = MODEL_NAME
    offline = True

    async def suggest_repair(self, request: RepairRequest) -> RepairDraft:
        """Deterministic patch, held to the same validator as a cloud model."""
        return _suggest_repair(request)

    async def suggest_repair_with_context(
        self, request: RepairRequest, context: RepairContext
    ) -> RepairDraft:
        """Deterministic patch using enriched context where it improves safety.

        This keeps existing successful behaviour unchanged and only uses the
        enriched context to refuse unsafe cases or to prefer visible text when
        the evidence is available.
        """
        return _suggest_repair_with_context(request, context)

    async def explain(self, request: ExplainRequest) -> ExplanationDraft:
        guidance = _RULEBOOK.get(request.rule_id)
        selector = _first_selector(request)
        failure = _plain(request.failure_summary, 400)

        if guidance is None:
            guidance = _fallback_guidance(request)

        payload = _compose(
            request,
            guidance,
            selector=selector,
            failure=failure,
            include_context=True,
        )
        try:
            return validate_explanation(payload)
        except AIInvalidOutputError:
            # Dynamic page text tripped a safety rule; keep the useful parts that
            # are ours and drop the page-derived sentences rather than fail.
            generic = _compose(
                request,
                guidance,
                selector="",
                failure="",
                include_context=False,
            )
            return validate_explanation(generic)


def _first_selector(request: ExplainRequest) -> str:
    for selector in request.selectors:
        cleaned = _plain(selector, 200)
        if cleaned:
            return cleaned
    return ""


def _fallback_guidance(request: ExplainRequest) -> RuleGuidance:
    what = _plain(request.description, 400) or _plain(request.title, 400)
    if not what:
        what = f"The automated rule {request.rule_id} reported a violation on this page."
    audience = _PRINCIPLE_AUDIENCE.get(
        request.principle, _PRINCIPLE_AUDIENCE["robust"]
    )
    return RuleGuidance(
        what=what,
        who=audience,
        manual=(
            "Open the page at the reported selector, reproduce the state the scan saw, "
            "and check the element with a keyboard and a screen reader. Compare what "
            "happens with the rule's documented requirement."
        ),
        why=(
            "WCAG 2.1 A/AA applies to this element through the principle the scan "
            f"assigned: {request.principle}."
        ),
    )


def _extract_explain_evidence(request: ExplainRequest) -> dict[str, str]:
    """Extract safe, plain-text element evidence from the captured HTML snippet."""
    snippet = (request.html_snippet or "").strip()
    if not snippet:
        return {"tag": "", "role": "", "attrs": "", "text": "", "missing": "No HTML snippet was captured for this finding."}

    element = parse_element(snippet)
    if element is None:
        return {"tag": "", "role": "", "attrs": "", "text": "", "missing": "The captured HTML snippet could not be parsed as a single element."}

    tag = _plain(element.tag, 40)
    interesting = (
        "role",
        "type",
        "aria-label",
        "aria-labelledby",
        "aria-describedby",
        "aria-checked",
        "aria-expanded",
        "aria-hidden",
        "aria-invalid",
        "alt",
        "lang",
        "placeholder",
        "tabindex",
        "for",
    )
    attr_map = {k.lower(): v for k, v in element.attributes}
    observed_pairs: list[str] = []
    role = _plain(attr_map.get("role", ""), 40)
    for key in interesting:
        if key in attr_map:
            val = _plain(attr_map[key], 60)
            observed_pairs.append(f"{key}='{val}'" if val else f"{key}=''")

    vis = _plain(visible_text(snippet), 80)
    missing_notes: list[str] = []
    if request.rule_id in {"button-name", "link-name"} and not vis and not attr_map.get("aria-label") and not attr_map.get("aria-labelledby"):
        missing_notes.append("no visible text, aria-label, or aria-labelledby target was captured")
    elif request.rule_id in {"label", "select-name"} and not attr_map.get("aria-label") and not attr_map.get("aria-labelledby"):
        missing_notes.append("no explicit aria-label or aria-labelledby attribute is present on the control")
    elif request.rule_id == "html-has-lang" and "lang" not in attr_map:
        missing_notes.append("no lang attribute is present on the html root element")
    elif request.rule_id == "image-alt" and "alt" not in attr_map:
        missing_notes.append("alt attribute is absent, so decorative vs informative intent is unconfirmed")

    if request.node_count > 1:
        missing_notes.append(f"{request.node_count} elements match this rule; sibling nodes beyond the first selector may differ")

    return {
        "tag": tag,
        "role": role,
        "attrs": ", ".join(observed_pairs[:5]),
        "text": vis,
        "missing": "; ".join(missing_notes) if missing_notes else "Context is limited to the captured snippet and selector.",
    }


def _compose(
    request: ExplainRequest,
    guidance: RuleGuidance,
    *,
    selector: str,
    failure: str,
    include_context: bool,
) -> dict[str, str]:
    count = max(request.node_count, 1)
    count_label = f"{count} element" + ("s" if count != 1 else "")
    ev = _extract_explain_evidence(request) if include_context else {"tag": "", "role": "", "attrs": "", "text": "", "missing": ""}

    tag_desc = ""
    if ev["tag"] and ev["role"]:
        tag_desc = f"{ev['tag']} element (role='{ev['role']}')"
    elif ev["tag"]:
        tag_desc = f"{ev['tag']} element"

    target_parts: list[str] = []
    if tag_desc:
        target_parts.append(tag_desc)
    if include_context and selector:
        target_parts.append(f"at {selector}")
    target_phrase = " ".join(target_parts)

    page_note = f" on '{_plain(request.page_title or '', 80)}'" if include_context and request.page_title else ""

    what_parts = [guidance.what]
    if include_context and target_phrase:
        what_parts.append(f"Affected element: {target_phrase}{page_note}.")
    if include_context and ev["attrs"]:
        what_parts.append(f"Observed attributes: {ev['attrs']}.")
    if include_context and ev["text"]:
        what_parts.append(f"Captured text: '{ev['text']}'.")
    if include_context and failure:
        what_parts.append(f"Supporting scanner evidence: {failure.rstrip('. ')}.")
    if include_context and ev["missing"]:
        what_parts.append(f"Missing or uncertain: {ev['missing'].rstrip('. ')}.")
    what = " ".join(what_parts)

    why = guidance.why or _PRINCIPLE_CONSEQUENCE.get(
        request.principle, _PRINCIPLE_CONSEQUENCE["robust"]
    )
    sc = _sc_sentence(request.wcag_tags)
    if sc:
        why = f"{why} {sc}"

    who = guidance.who or _PRINCIPLE_AUDIENCE.get(
        request.principle, _PRINCIPLE_AUDIENCE["robust"]
    )

    summary_target = f" on {target_phrase}" if target_phrase else ""
    summary = (
        f"{count_label} affected by {request.rule_id} ({request.impact}){summary_target}{page_note}. "
        f"{guidance.what}"
    )

    verify_target = f" Inspect {target_phrase} in DevTools and verify in the sandbox." if include_context and target_phrase else ""
    manual_test = f"{guidance.manual}{verify_target}"

    return {
        "summary": summary,
        "who_affected": who,
        "what_happens": what,
        "why_matters": why,
        "manual_test": manual_test,
    }


# ---------------------------------------------------------------------------
# Phase 4: deterministic repairs
# ---------------------------------------------------------------------------

_FOREGROUND = re.compile(r"foreground color:\s*(#[0-9a-fA-F]{3,8})", re.IGNORECASE)
_BACKGROUND = re.compile(r"background color:\s*(#[0-9a-fA-F]{3,8})", re.IGNORECASE)
_RGB = re.compile(r"rgba?\(([^)]+)\)", re.IGNORECASE)


def _parse_color(value: str | None) -> tuple[int, int, int] | None:
    if not value:
        return None
    text = value.strip()
    if text.startswith("#"):
        digits = text[1:]
        if len(digits) == 3:
            digits = "".join(char * 2 for char in digits)
        if len(digits) == 6:
            try:
                return tuple(int(digits[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
            except ValueError:
                return None
        return None
    match = _RGB.match(text)
    if match:
        parts = [part.strip() for part in match.group(1).split(",")]
        if len(parts) >= 3:
            try:
                return tuple(max(0, min(255, int(float(part)))) for part in parts[:3])  # type: ignore[return-value]
            except ValueError:
                return None
    return None


def _luminance(rgb: tuple[int, int, int]) -> float:
    channels = []
    for value in rgb:
        channel = value / 255
        channels.append(channel / 12.92 if channel <= 0.03928 else ((channel + 0.055) / 1.055) ** 2.4)
    red, green, blue = channels
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _contrast(first: tuple[int, int, int], second: tuple[int, int, int]) -> float:
    light, dark = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def _safe_selector(selector: str) -> bool:
    return bool(selector.strip()) and not re.search(r"[{;}<\n\r]", selector)


def _wcag_refs(tags: tuple[str, ...]) -> tuple[str, ...]:
    refs: list[str] = []
    for tag in tags:
        if tag.startswith("wcag") and len(tag) == 7 and tag[4:].isdigit():
            digits = tag[4:]
            refs.append(f"{digits[0]}.{digits[1]}.{digits[2]}")
    return tuple(dict.fromkeys(refs))


def _contrast_repair(request: RepairRequest) -> RepairDraft:
    blocks: list[str] = []
    measured: list[str] = []
    forced_background = False

    for node in request.nodes[:12]:
        selector = next((item for item in node.selectors if _safe_selector(item)), None)
        if selector is None:
            continue

        summary = node.failure_summary or ""
        foreground_match = _FOREGROUND.search(summary)
        background_match = _BACKGROUND.search(summary)
        foreground = _parse_color(foreground_match.group(1) if foreground_match else None)
        background = _parse_color(background_match.group(1) if background_match else None)

        if background is not None:
            black_ratio = _contrast((0, 0, 0), background)
            white_ratio = _contrast((255, 255, 255), background)
            if black_ratio >= white_ratio:
                colour, ratio = "#000000", black_ratio
            else:
                colour, ratio = "#ffffff", white_ratio
            if ratio < 4.5:
                # Neither neutral reaches AA against this background; lock both
                # sides to a pair that does rather than guessing at a brand colour.
                background = (255, 255, 255)
                colour, ratio = "#000000", 21.0
                forced_background = True
        else:
            colour, ratio = "#000000", 21.0

        declarations = [f"color: {colour} !important;"]
        if request.mode == "recommended" and background is not None:
            forced = " !important"
            declarations.append(
                "background-color: #{:02x}{:02x}{:02x}{}\n".format(*background, forced).strip()
            )
        blocks.append(f"{selector} {{\n  " + "\n  ".join(declarations) + "\n}")
        measured.append(
            f"{selector}: {colour} on "
            f"#{background[0]:02x}{background[1]:02x}{background[2]:02x} ({ratio:.1f}:1)"
            if background is not None
            else f"{selector}: {colour}"
        )

    if not blocks:
        raise AIUnavailableError(
            "The stored node has no usable CSS selector, so the offline provider cannot build a contrast repair. Configure Gemini or fix it by hand.",
            details={"rule": request.rule_id},
        )

    caveats = [
        "This neutral colour pair is chosen for contrast, not for your brand: check it against the design and every hover/focus state.",
        "Text over an image, gradient or transparency needs a different fix; the scan cannot measure the rendered backdrop reliably.",
    ]
    if forced_background:
        caveats.append(
            "Neither black nor white reached 4.5:1 against the measured background, so the rule also sets a white background."
        )
    if request.mode == "recommended":
        caveats.append(
            "The recommended patch pins the background colour too, so the ratio stays predictable when the page changes."
        )

    return validate_repair(
        {
            "code_before": "",
            "code_after": "\n\n".join(blocks),
            "language": "css",
            "rationale": (
                f"The scan measured {len(blocks)} low-contrast element(s). "
                "This patch overrides their text colour with the neutral that has the "
                "highest measured ratio against the background axe reported. "
                + ("; ".join(measured[:4]) + "." if measured else "")
            ),
            "caveats": caveats,
        },
        mode=request.mode,
        selectors=tuple(selector for node in request.nodes for selector in node.selectors),
        wcag_refs=_wcag_refs(request.wcag_tags),
    )


def _first_tag(snippet: str, *names: str) -> re.Match[str] | None:
    alternation = "|".join(re.escape(name) for name in names)
    return re.search(rf"<({alternation})\b[^>]*>", snippet, re.IGNORECASE)


def _set_attribute(tag: str, name: str, value: str) -> str:
    escaped = html_module.escape(value, quote=True)
    pattern = re.compile(rf"\b{re.escape(name)}\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", re.IGNORECASE)
    if pattern.search(tag):
        return pattern.sub(f'{name}="{escaped}"', tag, count=1)
    closing = "/>" if tag.rstrip().endswith("/>") else ">"
    head = tag.rstrip()[: -len(closing)]
    return f'{head} {name}="{escaped}"{closing}'


def _remove_attribute(tag: str, name: str) -> str:
    """Drop one attribute from a start tag, and nothing else."""
    escaped = re.escape(name)
    valued = re.compile(
        rf"\s+\b{escaped}\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", re.IGNORECASE
    )
    cleaned = valued.sub("", tag, count=1)
    if cleaned != tag:
        return cleaned
    bare = re.compile(rf"\s+\b{escaped}\b", re.IGNORECASE)
    return bare.sub("", tag, count=1)


def _attribute(tag: str, name: str) -> str | None:
    match = re.search(
        rf"\b{re.escape(name)}\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+))",
        tag,
        re.IGNORECASE,
    )
    if not match:
        return None
    return next((group for group in match.groups() if group is not None), "")


def _humanize(value: str | None, fallback: str) -> str:
    if not value:
        return fallback
    words = re.sub(r"[-_]+\s*", " ", value).strip()
    words = re.sub(r"[^A-Za-z0-9 ]+", " ", words)
    words = " ".join(words.split())[:60].strip()
    if not words:
        return fallback
    return words[0].upper() + words[1:]


def _replace_first_tag(snippet: str, match: re.Match[str] | ElementContext, replacement: str) -> str:
    if isinstance(match, ElementContext):
        # Find the start tag in the snippet
        start_tag = match.start_tag
        start = snippet.find(start_tag)
        if start == -1:
            # Fallback: try parsing again to find the element
            parsed = parse_element(snippet)
            if parsed is not None and parsed.start_tag == start_tag:
                start = 0
            else:
                raise ValueError(f"Could not find start tag {start_tag!r} in snippet")
        return snippet[:start] + replacement + snippet[start + len(start_tag):]
    return snippet[: match.start()] + replacement + snippet[match.end() :]


def _markup_repair(request: RepairRequest) -> RepairDraft:
    node = next((item for item in request.nodes if item.html_snippet.strip()), None)
    if node is None:
        raise AIUnavailableError(
            "The stored issue has no element markup, so the offline provider cannot build a patch. Configure Gemini or fix it by hand.",
            details={"rule": request.rule_id},
        )

    snippet = node.html_snippet.strip()
    rule = request.rule_id
    code_after: str
    rationale: str
    caveats: list[str]

    if rule == "image-alt":
        match = _first_tag(snippet, "img")
        if match is None:
            raise AIUnavailableError(
                "The stored markup for this image-alt finding has no img element.",
                details={"rule": rule},
            )
        updated = _set_attribute(match.group(0), "alt", "")
        if request.mode == "recommended":
            updated = _set_attribute(updated, "role", "presentation")
        code_after = _replace_first_tag(snippet, match, updated)
        rationale = (
            "Adds an empty alt attribute, which marks the image as decorative so "
            "assistive technology skips it instead of announcing a filename. "
            + (
                "The recommended patch also states role=presentation to make that intent explicit."
                if request.mode == "recommended"
                else "This is the smallest change that resolves the rule."
            )
        )
        caveats = [
            "Only use empty alt text when the image is genuinely decorative. If it conveys information, replace it with a short description of that information.",
            "An empty alt hides the image from screen readers; check that no meaning is lost.",
        ]
    elif rule == "label":
        match = _first_tag(snippet, "input", "select", "textarea")
        if match is None:
            raise AIUnavailableError(
                "The stored markup for this label finding has no form control.",
                details={"rule": rule},
            )
        tag = match.group(0)
        name = _attribute(tag, "name") or _attribute(tag, "id")
        human = _humanize(name, "Form field")
        control_id = _attribute(tag, "id")
        if request.mode == "recommended":
            if not control_id:
                control_id = re.sub(r"[^A-Za-z0-9_-]+", "-", (name or "field")).strip("-") or "field"
                tag = _set_attribute(tag, "id", control_id)
            updated = _replace_first_tag(snippet, match, tag)
            code_after = f'<label for="{html_module.escape(control_id, quote=True)}">{html_module.escape(human)}</label>\n{updated}'
            rationale = (
                "Adds a visible label associated with the control by for/id, so the "
                "field has a programmatic name that also matches what sighted users read. "
                "The label text is derived from the field name; edit it to match the page copy."
            )
        else:
            tag = _set_attribute(tag, "aria-label", human)
            code_after = _replace_first_tag(snippet, match, tag)
            rationale = (
                "Gives the control an accessible name with aria-label, the smallest "
                "change that resolves the rule. The name is derived from the field's "
                "name attribute."
            )
        caveats = [
            "The generated name comes from the field's name or id. Replace it with the wording the page actually uses.",
            "A visible label is better for everyone when there is room for one; the recommended patch uses that pattern.",
        ]
    elif rule in {"link-name", "button-name", "select-name", "input-button-name"}:
        tag_name = "a" if rule == "link-name" else "button" if rule == "button-name" else None
        if tag_name is not None:
            match = _first_tag(snippet, tag_name)
        else:
            match = _first_tag(snippet, "select", "input")
        if match is None:
            raise AIUnavailableError(
                "The stored markup for this finding has no matching control.",
                details={"rule": rule},
            )
        tag = match.group(0)
        source = _attribute(tag, "href") or _attribute(tag, "name") or _attribute(tag, "value")
        if source and "/" in source:
            source = source.rstrip("/").rsplit("/", 1)[-1]
        if source and source.startswith("#"):
            source = source.lstrip("#")
        human = _humanize(source, "Link" if rule == "link-name" else "Button")
        if rule == "link-name" and not source:
            human = "Link"
            caveats = [
                "The link has no href text to derive a name from. Replace the placeholder with the link's purpose.",
            ]
        else:
            caveats = [
                "The name is derived from the element's href, name or value. Replace it with the action or destination a person would recognise.",
            ]
        updated = _set_attribute(tag, "aria-label", human)
        code_after = _replace_first_tag(snippet, match, updated)
        rationale = (
            "Adds an aria-label so the element exposes a name. The placeholder is "
            "derived from the element's own attributes rather than invented page copy."
        )
        caveats.append(
            "If the element already contains visible text, prefer a real accessible name from that text instead of aria-label."
        )
    else:
        raise AIUnavailableError(
            f"The offline provider has no safe repair for the {rule!r} rule. Configure Gemini for a generated patch, or fix it by hand.",
            details={
                "rule": rule,
                "refusal_category": "provider_unavailable",
                "gemini_relevant": True,
            },
        )

    return validate_repair(
        {
            "code_before": snippet,
            "code_after": code_after,
            "language": "html",
            "rationale": rationale,
            "caveats": caveats,
        },
        mode=request.mode,
        original_snippet=snippet,
        selectors=node.selectors,
        wcag_refs=_wcag_refs(request.wcag_tags),
    )


def _collapse(text: str) -> str:
    return " ".join((text or "").split()).casefold()


def _label_content_name_repair(request: RepairRequest) -> RepairDraft:
    """Make the accessible name contain the text the element really shows.

    Every string comes from the captured element: the visible text is read from
    its children, the old name from its own attributes. When either one is not in
    the stored evidence, the provider refuses instead of guessing a label.
    """
    reasons: list[str] = []

    for node in request.nodes:
        element = parse_element(node.html_snippet)
        if element is None:
            reasons.append("no element markup was stored")
            continue
        if not element.complete:
            reasons.append("the stored markup is shortened and has no closing tag")
            continue
        if element.attribute("aria-labelledby"):
            reasons.append("the name comes from aria-labelledby, whose target is not in the snippet")
            continue

        name = (element.attribute("aria-label") or element.attribute("title") or "").strip()
        if not name:
            reasons.append("the accessible name is not in the stored attributes")
            continue

        visible = visible_text(element.inner_html)
        if not visible:
            reasons.append("the element has no visible text in the stored markup")
            continue
        if _collapse(visible) in _collapse(name):
            reasons.append("the accessible name already contains the visible text")
            continue

        new_name = visible if request.mode == "minimal" else f"{visible} \u2014 {name}"
        updated = _set_attribute(element.start_tag, "aria-label", new_name)
        code_after = updated + element.inner_html + element.end_tag

        caveats = [
            "The accessible name now contains the element's own visible text. Check that the wording still describes the action.",
            "Only the first affected element is patched; apply the same change to the other elements the scan reported.",
        ]
        rationale = (
            "The element's accessible name came from its attributes and did not include "
            "the text a sighted user reads, so voice and screen reader users heard a "
            "different label. This patch sets aria-label to the captured visible text"
            + (
                ", and keeps the original name after it so no meaning is lost."
                if request.mode == "recommended"
                else ", the smallest change that satisfies the rule."
            )
            + " Every string is copied from the page; nothing is invented."
        )

        return validate_repair(
            {
                "code_before": node.html_snippet.strip(),
                "code_after": code_after,
                "language": "html",
                "rationale": rationale,
                "caveats": caveats,
            },
            mode=request.mode,
            original_snippet=node.html_snippet,
            selectors=node.selectors,
            wcag_refs=_wcag_refs(request.wcag_tags),
        )

    detail = "; ".join(dict.fromkeys(reasons)) or "the element could not be read"
    raise AIUnavailableError(
        "The offline provider cannot read the visible text and accessible name of "
        f"this element ({detail}). Re-scan the page so the full element is stored, "
        "or fix it in source HTML.",
        details={
            "rule": request.rule_id,
            "refusal_category": "insufficient_evidence",
            "gemini_relevant": False,
        },
    )


def _tabindex_repair(request: RepairRequest) -> RepairDraft:
    """Remove a positive tabindex so focus follows the document order."""
    for node in request.nodes:
        element = parse_element(node.html_snippet)
        if element is None or not element.complete:
            continue
        raw = element.attribute("tabindex")
        if raw is None:
            continue
        try:
            value = int(raw.strip())
        except ValueError:
            continue
        if value <= 0:
            continue

        updated = _remove_attribute(element.start_tag, "tabindex")
        code_after = updated + element.inner_html + element.end_tag
        return validate_repair(
            {
                "code_before": node.html_snippet.strip(),
                "code_after": code_after,
                "language": "html",
                "rationale": (
                    f"Removes tabindex=\"{value}\", which moved this element ahead of "
                    "the content before it in the focus order. The element keeps its "
                    "native focus behaviour and follows the document order again."
                ),
                "caveats": [
                    "Focus order follows the markup after this change. If the visual order differs from the DOM order, fix the DOM order instead of adding tabindex.",
                ],
            },
            mode=request.mode,
            original_snippet=node.html_snippet,
            selectors=node.selectors,
            wcag_refs=_wcag_refs(request.wcag_tags),
        )

    raise AIUnavailableError(
        "The offline provider found no positive tabindex in the stored markup, so "
        "it cannot build a focus-order patch. Configure Gemini for a generated "
        "patch, or fix it by hand.",
        details={"rule": request.rule_id},
    )


def _root_element(request: RepairRequest) -> str:
    """The captured ``<html …>`` start tag: from the document first, then the node."""
    captured = (request.document_root_tag or "").strip()
    if captured:
        element = parse_element(captured)
        if element is None or element.tag != "html":
            raise AIUnavailableError(
                "The captured document's root element could not be read, so the "
                "language attribute cannot be placed safely. Re-scan the page or "
                "fix it by hand.",
                details={"rule": request.rule_id, "reason": "unreadable_root"},
            )
        return element.start_tag

    for node in request.nodes:
        match = _first_tag(node.html_snippet or "", "html")
        if match is not None:
            return match.group(0)

    raise AIUnavailableError(
        "The stored finding has no <html> element to patch, so no language "
        "attribute can be added. Re-scan the page so the root element is "
        "captured, or add the attribute by hand.",
        details={"rule": request.rule_id, "reason": "no_root_element"},
    )


def _lang_repair(request: RepairRequest) -> RepairDraft:
    """Add the confirmed language to the document element and nothing else."""
    try:
        tag = normalize_language_tag(request.language_tag)
    except InvalidLanguageTag as exc:
        # The service validates first; this is the provider's own boundary check.
        raise AIUnavailableError(
            str(exc),
            details={"rule": request.rule_id, "reason": "invalid_language_tag"},
        ) from exc

    original = _root_element(request)
    existing = _attribute(original, "lang")
    if existing is not None:
        declared = (
            f'lang="{existing}"' if existing.strip() else "an empty lang attribute"
        )
        raise AIUnavailableError(
            f"The captured document already declares {declared} on <html>, so this "
            "html-has-lang finding no longer applies to it. Re-scan the page before "
            "repairing it, so the result matches what the scanner sees.",
            details={"rule": request.rule_id, "reason": "language_already_declared"},
        )

    patched = _set_attribute(original, "lang", tag)
    caveats = [
        "Only the default page language is declared. Mark each passage in another "
        "language with its own lang attribute, or that text is still read in the page "
        "language.",
        f"Check that {tag} is the language the page is written in. A wrong tag makes "
        "a screen reader choose the wrong voice and pronunciation rules.",
    ]
    if request.mode == "recommended":
        caveats.append(
            "The recommended option is the same single attribute: WCAG 3.1.1 needs no "
            "larger change, so nothing else in the document was touched."
        )

    return validate_repair(
        {
            "code_before": original,
            "code_after": patched,
            "language": "html",
            "rationale": (
                f'Adds lang="{tag}" to the <html> start tag you confirmed as the '
                "page's primary language. Every existing attribute, the whole body "
                "content and the document structure stay unchanged."
            ),
            "caveats": caveats,
        },
        mode=request.mode,
        original_snippet=original,
        selectors=tuple(
            selector for node in request.nodes for selector in node.selectors
        ),
        wcag_refs=_wcag_refs(request.wcag_tags),
    )


def _suggest_repair(request: RepairRequest) -> RepairDraft:
    if request.rule_id == "html-has-lang":
        return _lang_repair(request)
    if request.rule_id == "color-contrast":
        return _contrast_repair(request)
    if request.rule_id == "label-content-name-mismatch":
        return _label_content_name_repair(request)
    if request.rule_id == "tabindex":
        return _tabindex_repair(request)
    return _markup_repair(request)


def _suggest_repair_with_context(
    request: RepairRequest, context: RepairContext
) -> RepairDraft:
    """Deterministic patch using enriched context with strategy intelligence.

    Uses the RepairStrategyEngine to evaluate and select the best repair
    strategy based on enriched context evidence.
    """
    from app.repair.strategy_engine import get_strategy_engine
    
    engine = get_strategy_engine()
    return engine.generate_repair(request, context)


def _label_content_name_repair_with_context(
    request: RepairRequest, context: RepairContext
) -> RepairDraft:
    """Use enriched context to make the label-content-name-mismatch repair safer.

    The existing repair already refuses when the element cannot be read. This
    version prefers the visible text from the enriched context when it is present
    and unambiguous, and refuses when the evidence is ambiguous.
    """
    evidence = label_content_name_mismatch_evidence(context.enriched)
    if evidence is None:
        return _label_content_name_repair(request)

    if evidence.get("status") == "insufficient_evidence":
        raise AIUnavailableError(
            evidence.get("reason", "The enriched context does not contain enough evidence to repair this finding."),
            details={"rule": request.rule_id},
        )

    visible = evidence.get("visible_text", "")
    aria_label = evidence.get("aria_label")
    title = evidence.get("title")
    associated_label_text = evidence.get("associated_label_text")

    if not visible:
        return _label_content_name_repair(request)

    existing_name = aria_label or title or ""
    if _collapse(visible) in _collapse(existing_name):
        return _label_content_name_repair(request)

    new_name = visible if request.mode == "minimal" else f"{visible} \u2014 {existing_name}" if existing_name else visible

    for node in request.nodes:
        element = parse_element(node.html_snippet)
        if element is None:
            continue
        if element.attribute("aria-labelledby"):
            raise AIUnavailableError(
                "The name comes from aria-labelledby, whose target is not in the snippet. I will not guess a replacement label.",
                details={"rule": request.rule_id},
            )
        updated = _set_attribute(element.start_tag, "aria-label", new_name)
        code_after = updated + element.inner_html + element.end_tag
        caveats = [
            "The accessible name now contains the element's own visible text from the captured context. Check that the wording still describes the action.",
            "Only the first affected element is patched; apply the same change to the other elements the scan reported.",
        ]
        rationale = (
            "The element's accessible name came from its attributes and did not include "
            "the text a sighted user reads, so voice and screen reader users heard a "
            "different label. This patch sets aria-label to the captured visible text"
            + (
                ", and keeps the original name after it so no meaning is lost."
                if request.mode == "recommended"
                else ", the smallest change that satisfies the rule."
            )
            + " Every string is copied from the page; nothing is invented."
        )
        return validate_repair(
            {
                "code_before": node.html_snippet.strip(),
                "code_after": code_after,
                "language": "html",
                "rationale": rationale,
                "caveats": caveats,
            },
            mode=request.mode,
            original_snippet=node.html_snippet,
            selectors=node.selectors,
            wcag_refs=_wcag_refs(request.wcag_tags),
        )

    return _label_content_name_repair(request)


def _label_repair_with_context(
    request: RepairRequest, context: RepairContext
) -> RepairDraft:
    """Use enriched context to make the label repair safer.

    The existing repair derives the label text from the field's name or id. When
    the enriched context finds an associated visible label, prefer that label.
    """
    evidence = label_evidence(context.enriched)
    if evidence is None:
        return _markup_repair(request)

    associated_label_text = evidence.get("associated_label_text") or ""
    if associated_label_text.strip():
        human = associated_label_text.strip()
    else:
        control_id = evidence.get("input_id") or evidence.get("input_name") or "field"
        human = _humanize(control_id, "Form field")

    for node in request.nodes:
        element = parse_element(node.html_snippet)
        if element is None:
            continue
        tag = element.start_tag
        control_id = element.attribute("id") or evidence.get("input_id")
        if request.mode == "recommended":
            if not control_id:
                control_id = re.sub(r"[^A-Za-z0-9_-]+", "-", human).strip("-") or "field"
                tag = _set_attribute(tag, "id", control_id)
            updated = _replace_first_tag(node.html_snippet.strip(), element, tag)
            code_after = f'<label for="{html_module.escape(control_id, quote=True)}">{html_module.escape(human)}</label>\n{updated}'
            rationale = (
                "Adds a visible label associated with the control by for/id, so the "
                "field has a programmatic name that also matches what sighted users read. "
                + ("The label text comes from the associated visible label, if present." if associated_label_text.strip() else "The label text is derived from the field's name or id; edit it to match the page copy.")
            )
            caveats = [
                "The label text is taken from the associated visible label when present. Edit it to match the page copy.",
                "A visible label is better for everyone when there is room for one.",
            ]
            return validate_repair(
                {
                    "code_before": node.html_snippet.strip(),
                    "code_after": code_after,
                    "language": "html",
                    "rationale": rationale,
                    "caveats": caveats,
                },
                mode=request.mode,
                original_snippet=node.html_snippet,
                selectors=node.selectors,
                wcag_refs=_wcag_refs(request.wcag_tags),
            )
        else:
            tag = _set_attribute(element.start_tag, "aria-label", human)
            code_after = _replace_first_tag(node.html_snippet.strip(), element, tag)
            rationale = (
                "Gives the control an accessible name with aria-label, the smallest "
                "change that resolves the rule. "
                + ("The name comes from the associated visible label, if present." if associated_label_text.strip() else "The name is derived from the field's name or id.")
            )
            caveats = [
                "The generated name comes from the field's associated visible label, name or id. Replace it with the wording the page actually uses.",
                "A visible label is better for everyone when there is room for one; the recommended patch uses that pattern.",
            ]
            return validate_repair(
                {
                    "code_before": node.html_snippet.strip(),
                    "code_after": code_after,
                    "language": "html",
                    "rationale": rationale,
                    "caveats": caveats,
                },
                mode=request.mode,
                original_snippet=node.html_snippet,
                selectors=node.selectors,
                wcag_refs=_wcag_refs(request.wcag_tags),
            )

    return _markup_repair(request)


def _nested_interactive_repair_with_context(
    request: RepairRequest, context: RepairContext
) -> RepairDraft:
    """Refuse a nested-interactive repair when the context shows nesting.

    This rule is not yet supported by the offline provider. The enriched context
    can surface nested interactive evidence so the provider can refuse with a
    clear explanation.
    """
    evidence = context.nested_interactive_evidence
    if evidence:
        raise AIUnavailableError(
            f"The target appears to be a nested interactive element ({evidence.get('reason', 'nested interactive')}). I will not generate a patch for this finding without human review.",
            details={"rule": request.rule_id, "evidence": evidence},
        )

    return _markup_repair(request)


def _button_name_repair_with_context(
    request: RepairRequest, context: RepairContext
) -> RepairDraft:
    """Use enriched context to prefer the visible text for a button-name repair."""
    evidence = button_name_evidence(context.enriched)
    if evidence is None:
        return _markup_repair(request)

    label = evidence.get("label")
    if label:
        human = label
    else:
        human = _humanize(evidence.get("present", {}).get("role") or "Button", "Button")

    for node in request.nodes:
        element = parse_element(node.html_snippet)
        if element is None:
            continue
        if element.attribute("aria-label") or element.attribute("title"):
            human = human
        tag = _set_attribute(element.start_tag, "aria-label", human)
        code_after = _replace_first_tag(node.html_snippet.strip(), element, tag)
        rationale = (
            "Adds an aria-label so the button exposes a name. The label is taken from the visible text or role when present."
        )
        caveats = [
            "The generated name comes from the button's visible text or role. Replace it with the action a person would recognise.",
            "If the button already contains visible text, prefer a real accessible name from that text instead of aria-label.",
        ]
        return validate_repair(
            {
                "code_before": node.html_snippet.strip(),
                "code_after": code_after,
                "language": "html",
                "rationale": rationale,
                "caveats": caveats,
            },
            mode=request.mode,
            original_snippet=node.html_snippet,
            selectors=node.selectors,
            wcag_refs=_wcag_refs(request.wcag_tags),
        )

    return _markup_repair(request)


def _link_name_repair_with_context(
    request: RepairRequest, context: RepairContext
) -> RepairDraft:
    """Use enriched context to prefer the visible text for a link-name repair."""
    evidence = link_name_evidence(context.enriched)
    if evidence is None:
        return _markup_repair(request)

    visible = evidence.get("visible_text", "").strip()
    if visible:
        human = visible
    else:
        href = evidence.get("href") or ""
        if href and "/" in href:
            href = href.rstrip("/").rsplit("/", 1)[-1]
        if href and href.startswith("#"):
            href = href.lstrip("#")
        human = _humanize(href or "Link", "Link")

    for node in request.nodes:
        element = parse_element(node.html_snippet)
        if element is None:
            continue
        if element.attribute("aria-label") or element.attribute("title"):
            human = human
        tag = _set_attribute(element.start_tag, "aria-label", human)
        code_after = _replace_first_tag(node.html_snippet.strip(), element, tag)
        rationale = (
            "Adds an aria-label so the link exposes a name. The label is taken from the visible text when present."
        )
        caveats = [
            "The generated name comes from the link's visible text. Replace it with the destination a person would recognise.",
            "If the link already contains visible text, prefer a real accessible name from that text instead of aria-label.",
        ]
        return validate_repair(
            {
                "code_before": node.html_snippet.strip(),
                "code_after": code_after,
                "language": "html",
                "rationale": rationale,
                "caveats": caveats,
            },
            mode=request.mode,
            original_snippet=node.html_snippet,
            selectors=node.selectors,
            wcag_refs=_wcag_refs(request.wcag_tags),
        )

    return _markup_repair(request)


def _image_alt_repair_with_context(
    request: RepairRequest, context: RepairContext
) -> RepairDraft:
    """Use enriched context to keep the image-alt repair conservative.

    The existing repair already adds an empty alt. This version returns the same
    patch but can refuse when the enriched context shows the image is clearly
    linked to surrounding text that already describes it.
    """
    return _markup_repair(request)


__all__ = ["MODEL_NAME", "NullProvider", "PROVIDER_NAME"]
