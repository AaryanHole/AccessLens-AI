"""Offline provider: deterministic repairs for the rules it can read safely.

Three groups are covered for every rule here: a valid case that produces a
patch, an ambiguous case that refuses instead of guessing, and an unsafe case
that the shared validator rejects before anything is stored.
"""

from __future__ import annotations

import asyncio

import pytest

from app.ai.base import RepairNode, RepairRequest
from app.ai.errors import AIInvalidOutputError, AIUnavailableError
from app.ai.providers.null_provider import NullProvider
from app.ai.validators import validate_repair
from app.scanner.node_context import complete_markup, parse_element, visible_text

BUTTON = (
    '<button type="button" class="model-selector" aria-expanded="false" '
    'aria-haspopup="listbox" aria-label="Change AI model" data-testid="chat.model">'
    '<span class="min-w-0 truncate">AI Chatbot</span>'
    '<svg aria-hidden="true" focusable="false"><path d="M6 7 12 13 17 7"></path></svg>'
    "</button>"
)

#: What axe actually stores: attribute values cut, children dropped.
TRUNCATED = (
    '<button type="button" class="model-sele..." aria-expanded="false" '
    'aria-haspopup="listbox" aria-label="Change AI model" data-testid="chat.mod...">'
)

DOCUMENT = f"<html><body><main><div>{BUTTON}</div></main></body></html>"


def _request(
    rule_id: str,
    snippet: str,
    *,
    mode: str = "minimal",
    node_count: int = 1,
    failure: str = "",
    language_tag: str | None = None,
    document_root_tag: str | None = None,
) -> RepairRequest:
    return RepairRequest(
        rule_id=rule_id,
        impact="serious",
        principle="perceivable",
        title="Automated check failed",
        description="The automated rule reported a violation.",
        help_url="",
        wcag_tags=("wcag2a", "wcag253"),
        node_count=node_count,
        nodes=(
            RepairNode(
                selectors=("#target",),
                html_snippet=snippet,
                failure_summary=failure,
            ),
        ),
        mode=mode,  # type: ignore[arg-type]
        page_title="Fixture",
        language_tag=language_tag,
        document_root_tag=document_root_tag,
    )


def _repair(rule_id: str, snippet: str, **kwargs) -> object:
    return asyncio.run(NullProvider().suggest_repair(_request(rule_id, snippet, **kwargs)))


# ---------------------------------------------------------------------------
# label-content-name-mismatch
# ---------------------------------------------------------------------------


def test_minimal_repair_uses_the_visible_text_as_the_accessible_name() -> None:
    draft = _repair("label-content-name-mismatch", BUTTON)

    assert draft.patch_kind == "markup"  # type: ignore[attr-defined]
    assert draft.language == "html"  # type: ignore[attr-defined]
    assert draft.code_before == BUTTON  # type: ignore[attr-defined]
    assert 'aria-label="AI Chatbot"' in draft.code_after  # type: ignore[attr-defined]
    assert 'aria-label="Change AI model"' not in draft.code_after  # type: ignore[attr-defined]
    # The children, the other attributes and the closing tag are untouched.
    assert '<span class="min-w-0 truncate">AI Chatbot</span>' in draft.code_after  # type: ignore[attr-defined]
    assert 'aria-haspopup="listbox"' in draft.code_after  # type: ignore[attr-defined]
    assert draft.code_after.endswith("</button>")  # type: ignore[attr-defined]
    assert draft.caveats  # type: ignore[attr-defined]


def test_recommended_repair_keeps_the_original_name_after_the_visible_text() -> None:
    draft = _repair("label-content-name-mismatch", BUTTON, mode="recommended")

    assert 'aria-label="AI Chatbot \u2014 Change AI model"' in draft.code_after  # type: ignore[attr-defined]


def test_a_name_that_already_contains_the_visible_text_is_not_patched() -> None:
    compliant = BUTTON.replace(
        'aria-label="Change AI model"', 'aria-label="AI Chatbot, change AI model"'
    )
    with pytest.raises(AIUnavailableError) as caught:
        _repair("label-content-name-mismatch", compliant)

    assert "already contains" in str(caught.value.details).lower() or "already contains" in caught.value.message.lower()


def test_a_name_from_aria_labelledby_is_ambiguous() -> None:
    snippet = '<button aria-labelledby="model-name"><span>AI Chatbot</span></button>'
    with pytest.raises(AIUnavailableError):
        _repair("label-content-name-mismatch", snippet)


def test_an_element_with_no_visible_text_is_ambiguous() -> None:
    snippet = (
        '<button aria-label="Change AI model">'
        '<svg aria-hidden="true"><path d="M0 0"></path></svg></button>'
    )
    with pytest.raises(AIUnavailableError) as caught:
        _repair("label-content-name-mismatch", snippet)

    assert "no visible text" in caught.value.message


def test_a_shortened_snippet_without_the_document_is_ambiguous() -> None:
    with pytest.raises(AIUnavailableError) as caught:
        _repair("label-content-name-mismatch", TRUNCATED)

    assert "shortened" in caught.value.message


def test_the_captured_document_supplies_the_full_element() -> None:
    rebuilt = complete_markup(TRUNCATED, DOCUMENT)

    assert rebuilt == BUTTON
    draft = _repair("label-content-name-mismatch", rebuilt)
    assert 'aria-label="AI Chatbot"' in draft.code_after  # type: ignore[attr-defined]


def test_a_document_with_two_matching_elements_is_ambiguous() -> None:
    doubled = f"<html><body>{BUTTON}{BUTTON}</body></html>"

    assert complete_markup(TRUNCATED, doubled) == TRUNCATED
    with pytest.raises(AIUnavailableError):
        _repair("label-content-name-mismatch", complete_markup(TRUNCATED, doubled))


def test_an_unsafe_child_reference_is_rejected_by_the_validator() -> None:
    snippet = (
        '<button aria-label="Open the catalogue">'
        '<img src="https://example.com/hero.png" alt="">Buy</button>'
    )
    with pytest.raises(AIInvalidOutputError) as caught:
        _repair("label-content-name-mismatch", snippet)

    assert caught.value.details["reference"] == "https://example.com/hero.png"


# ---------------------------------------------------------------------------
# tabindex
# ---------------------------------------------------------------------------


def test_positive_tabindex_is_removed_and_the_children_are_kept() -> None:
    snippet = '<div class="card" tabindex="2"><p>Text</p></div>'
    draft = _repair("tabindex", snippet)

    assert "tabindex" not in draft.code_after  # type: ignore[attr-defined]
    assert '<p>Text</p>' in draft.code_after  # type: ignore[attr-defined]
    assert 'class="card"' in draft.code_after  # type: ignore[attr-defined]


@pytest.mark.parametrize("value", ["0", "-1"])
def test_zero_or_negative_tabindex_is_left_alone(value: str) -> None:
    snippet = f'<div class="card" tabindex="{value}"><p>Text</p></div>'
    with pytest.raises(AIUnavailableError):
        _repair("tabindex", snippet)


# ---------------------------------------------------------------------------
# node context
# ---------------------------------------------------------------------------


def test_visible_text_skips_hidden_subtrees_and_scripts() -> None:
    markup = (
        "<span>AI Chatbot</span>"
        '<span aria-hidden="true">hidden</span>'
        "<script>ignored()</script>"
        " <b>Pro</b>"
    )
    assert visible_text(markup) == "AI Chatbot Pro"


def test_a_shortened_snippet_is_never_reported_as_complete() -> None:
    element = parse_element(TRUNCATED)

    assert element is not None
    assert element.complete is False
    assert parse_element("<div><span>Open</span></div>").complete is True  # type: ignore[union-attr]


# ---------------------------------------------------------------------------
# existing rules keep working
# ---------------------------------------------------------------------------


def test_existing_offline_rules_still_produce_patches() -> None:
    image = _repair("image-alt", '<img src="hero.png">')
    assert 'alt=""' in image.code_after  # type: ignore[attr-defined]

    label = _repair("label", '<input name="email" type="email">')
    assert 'aria-label="Email"' in label.code_after  # type: ignore[attr-defined]


def test_rules_without_a_safe_strategy_stay_unavailable() -> None:
    with pytest.raises(AIUnavailableError):
        _repair("region", "<div>Outside any landmark</div>")


# ---------------------------------------------------------------------------
# html-has-lang: the confirmed language is added to the root element
# ---------------------------------------------------------------------------


def test_the_confirmed_language_is_added_to_the_root_element() -> None:
    draft = _repair("html-has-lang", "<html>", language_tag="pt-BR")

    assert draft.patch_kind == "attribute"  # type: ignore[attr-defined]
    assert draft.language == "html"  # type: ignore[attr-defined]
    assert draft.code_before == "<html>"  # type: ignore[attr-defined]
    assert draft.code_after == '<html lang="pt-BR">'  # type: ignore[attr-defined]
    assert "pt-BR" in draft.rationale  # type: ignore[attr-defined]
    assert draft.caveats  # type: ignore[attr-defined]


def test_root_attributes_from_the_captured_document_are_preserved() -> None:
    draft = _repair(
        "html-has-lang",
        "<html>",
        language_tag="fr",
        document_root_tag='<html data-theme="dark" class="no-js">',
    )

    assert draft.code_before == '<html data-theme="dark" class="no-js">'  # type: ignore[attr-defined]
    assert draft.code_after == (  # type: ignore[attr-defined]
        '<html data-theme="dark" class="no-js" lang="fr">'
    )


def test_a_finding_without_a_root_element_is_refused() -> None:
    with pytest.raises(AIUnavailableError) as caught:
        _repair("html-has-lang", "<body></body>", language_tag="en")

    assert caught.value.details["reason"] == "no_root_element"


def test_a_document_that_already_declares_a_language_is_refused() -> None:
    with pytest.raises(AIUnavailableError) as caught:
        _repair(
            "html-has-lang",
            "<html>",
            language_tag="en",
            document_root_tag='<html lang="de">',
        )

    assert caught.value.details["reason"] == "language_already_declared"
    assert "de" in caught.value.message


def test_the_provider_never_guesses_a_language() -> None:
    with pytest.raises(AIUnavailableError) as caught:
        _repair("html-has-lang", "<html>")

    assert caught.value.details["reason"] == "invalid_language_tag"


@pytest.mark.parametrize("tag", ["english language", "en_US", "", "und"])
def test_an_invalid_tag_is_refused_inside_the_provider(tag: str) -> None:
    with pytest.raises(AIUnavailableError) as caught:
        _repair("html-has-lang", "<html>", language_tag=tag)

    assert caught.value.details["reason"] == "invalid_language_tag"


def test_a_language_patch_cannot_smuggle_a_second_attribute() -> None:
    with pytest.raises(AIInvalidOutputError):
        validate_repair(
            {
                "code_before": '<html class="no-js">',
                "code_after": '<html class="no-js" lang="en" onclick="alert(1)">',
                "language": "html",
                "rationale": "Adds a language and a handler.",
                "caveats": ["test"],
            },
            mode="minimal",
            original_snippet='<html class="no-js">',
        )


def test_a_root_attribute_patch_must_set_a_valid_lang() -> None:
    with pytest.raises(AIInvalidOutputError):
        validate_repair(
            {
                "code_before": "<html>",
                "code_after": '<html lang="en_US">',
                "language": "html",
                "rationale": "Adds an invalid tag.",
                "caveats": ["test"],
            },
            mode="minimal",
            original_snippet="<html>",
        )


def test_an_unchanged_root_tag_is_not_a_patch() -> None:
    with pytest.raises(AIInvalidOutputError):
        validate_repair(
            {
                "code_before": "<html>",
                "code_after": "<html>",
                "language": "html",
                "rationale": "Changes nothing.",
                "caveats": ["test"],
            },
            mode="minimal",
            original_snippet="<html>",
        )
