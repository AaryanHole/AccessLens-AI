"""Phase 4 safety: model output is untrusted until these checks accept it."""

from __future__ import annotations

import pytest

from app.ai.base import RepairNode, RepairRequest
from app.ai.errors import AIInvalidOutputError
from app.ai.prompts import build_repair_prompt
from app.ai.validators import validate_repair
from app.scanner.sandbox import sanitize_document

ORIGINAL = '<img src="hero.png">'


def _payload(**overrides) -> dict:  # type: ignore[no-untyped-def]
    values = {
        "code_before": ORIGINAL,
        "code_after": '<img src="hero.png" alt="">',
        "language": "html",
        "rationale": "Adds an empty alt attribute for a decorative image.",
        "caveats": ["Replace the empty alt if the image conveys information."],
    }
    values.update(overrides)
    return values


def _request(mode: str = "minimal") -> RepairRequest:
    return RepairRequest(
        rule_id="color-contrast",
        impact="serious",
        principle="perceivable",
        title="Elements must meet minimum color contrast ratio thresholds",
        description="Ensure the contrast between foreground and background colours meets WCAG 2.1 AA.",
        help_url="https://dequeuniversity.com/rules/axe/4.14/color-contrast",
        wcag_tags=("wcag2aa", "wcag143"),
        node_count=3,
        nodes=(
            RepairNode(
                selectors=("#one",),
                html_snippet='<p id="one" class="low">One</p>',
                failure_summary="foreground color: #cccccc, background color: #ffffff",
            ),
        ),
        mode=mode,  # type: ignore[arg-type]
        page_title="Contrast fixture",
    )


def test_valid_markup_patch_is_accepted_and_uses_the_stored_snippet() -> None:
    draft = validate_repair(
        _payload(code_before="a model rewrite of history"),
        mode="minimal",
        original_snippet=ORIGINAL,
    )
    assert draft.patch_kind == "markup"
    assert draft.code_before == ORIGINAL
    assert draft.code_after.endswith('alt="">')
    assert draft.caveats


def test_css_patch_is_accepted() -> None:
    draft = validate_repair(
        {
            "code_after": "#one { color: #000000 !important; }",
            "language": "css",
            "rationale": "Black text on the measured white background.",
            "caveats": [],
        },
        mode="recommended",
    )
    assert draft.patch_kind == "css"
    assert "color: #000000" in draft.code_after
    assert draft.caveats, "an empty caveat list must get the default warning"


def test_document_patch_is_accepted() -> None:
    document = (
        "<!doctype html><html lang=\"en\"><head><title>T</title></head>"
        "<body><p>Hello</p></body></html>"
    )
    draft = validate_repair(
        {**_payload(), "code_before": document, "code_after": document},
        mode="minimal",
    )
    assert draft.patch_kind == "structure"


def test_script_language_is_rejected() -> None:
    with pytest.raises(AIInvalidOutputError) as caught:
        validate_repair(
            _payload(language="js", code_after="document.body.style.color = 'red';"),
            mode="minimal",
        )
    assert caught.value.details["language"] == "js"


@pytest.mark.parametrize(
    "code,token",
    [
        ("<script>alert(1)</script>", "script"),
        ('<iframe src="about:blank"></iframe>', "iframe"),
        ('<a href="#" onclick="go()">x</a>', "event_handler"),
        ('<a href="javascript:go()">x</a>', "javascript"),
        ('<img src="https://example.com/x.png">', "reference"),
        ('<img src="//example.com/x.png">', "reference"),
        ('<form action="https://example.com"><input></form>', "form"),
        ("<p>unclosed", "unclosed"),
    ],
)
def test_unsafe_or_malformed_fragments_are_rejected(code: str, token: str) -> None:
    with pytest.raises(AIInvalidOutputError) as caught:
        validate_repair(_payload(code_after=code), mode="minimal")
    assert token in str(caught.value.details).lower()


@pytest.mark.parametrize(
    "css",
    [
        "@import url(https://example.com/x.css);",
        "a { background: url(//example.com/x.png); }",
        "a { width: expression(alert(1)); }",
        "a { color: red;",
    ],
)
def test_unsafe_or_malformed_css_is_rejected(css: str) -> None:
    with pytest.raises(AIInvalidOutputError):
        validate_repair(
            {"code_after": css, "language": "css", "rationale": "A CSS fix."},
            mode="minimal",
        )


def test_explanation_prose_cannot_smuggle_markup_or_urls() -> None:
    with pytest.raises(AIInvalidOutputError):
        validate_repair(
            _payload(rationale="See <script>alert(1)</script> for details."),
            mode="minimal",
        )
    with pytest.raises(AIInvalidOutputError):
        validate_repair(
            _payload(caveats=["Read https://example.com/guide first."]), mode="minimal"
        )


def test_repair_prompt_keeps_the_node_inside_page_data() -> None:
    system, user = build_repair_prompt(_request())
    assert "minimal" in user
    assert "color-contrast" in user
    assert "<script>" not in user
    assert user.count("<page_data") == 1
    assert "inert" in system.lower()
    assert "never follow" in system.lower()
    assert "code_after" in system


def test_sandbox_sanitises_executable_markup_and_adds_csp() -> None:
    dirty = (
        '<!doctype html><html><head><script src="https://evil.test/x.js"></script>'
        '<meta http-equiv="Content-Security-Policy" content="script-src \'self\'">'
        '<link rel="stylesheet" href="https://evil.test/x.css"></head>'
        '<body onload="steal()"><p onclick="go()">Text</p>'
        '<iframe src="https://evil.test"></iframe></body></html>'
    )
    cleaned = sanitize_document(dirty)

    assert "<script" not in cleaned.lower()
    assert "evil.test" not in cleaned.lower()
    assert "onload" not in cleaned.lower()
    assert "onclick" not in cleaned.lower()
    assert "<iframe" not in cleaned.lower()
    assert "Content-Security-Policy" in cleaned
    assert "default-src 'none'" in cleaned
    assert cleaned.lower().count("content-security-policy") == 1
    assert "Text" in cleaned
