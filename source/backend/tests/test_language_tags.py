"""The language tag is the only user-supplied fact a language repair stores.

Every valid form is canonicalised; every invalid form is refused with a message a
person can act on, because a wrong tag is worse than no tag.
"""

from __future__ import annotations

import pytest

from app.ai.language_tags import (
    MAX_TAG_LENGTH,
    InvalidLanguageTag,
    normalize_language_tag,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("en", "en"),
        ("EN", "en"),
        (" fr ", "fr"),
        ("en-us", "en-US"),
        ("en-GB", "en-GB"),
        ("pt-br", "pt-BR"),
        ("zh-hant-tw", "zh-Hant-TW"),
        ("es-419", "es-419"),
        ("sr-Latn-RS", "sr-Latn-RS"),
        ("de-CH-1901", "de-CH-1901"),
        ("en-US-x-twain", "en-US-x-twain"),
        ("hi", "hi"),
    ],
)
def test_valid_tags_are_canonicalised(raw: str, expected: str) -> None:
    assert normalize_language_tag(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "english language",
        "e",
        "123",
        "en_US",
        "en--US",
        "-en",
        "en-",
        "en-<script>",
        "not a tag",
        "en-US; DROP",
        "x" * (MAX_TAG_LENGTH + 1),
        "und",
        "und-US",
        "zxx",
        "en-x",
    ],
)
def test_invalid_tags_are_refused_with_a_usable_message(raw: str) -> None:
    with pytest.raises(InvalidLanguageTag) as caught:
        normalize_language_tag(raw)

    message = str(caught.value)
    assert message
    assert len(message) < 400


def test_a_none_value_is_refused() -> None:
    with pytest.raises(InvalidLanguageTag):
        normalize_language_tag(None)


def test_the_message_never_echoes_markup_unescaped() -> None:
    with pytest.raises(InvalidLanguageTag) as caught:
        normalize_language_tag("<img src=x onerror=alert(1)>")

    assert "<img" not in str(caught.value)
