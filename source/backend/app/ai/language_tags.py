"""Validate the one string a language repair must never guess.

WCAG 3.1.1 asks the page to declare its own primary language. Only a person who
knows the page can answer that, so the studio asks for a BCP 47 tag and this
module decides whether the answer is usable.

A tag that is syntactically fine but names no language (``und``, ``zxx``) is
refused too: it would satisfy the automated check while telling a screen reader
nothing about pronunciation.
"""

from __future__ import annotations

import re

#: BCP 47 caps a tag at 35 characters.
MAX_TAG_LENGTH = 35

_LANGUAGE = r"[A-Za-z]{2,3}(?:-[A-Za-z]{3}){0,3}"
_SCRIPT = r"[A-Za-z]{4}"
_REGION = r"(?:[A-Za-z]{2}|[0-9]{3})"
_VARIANT = r"(?:[A-Za-z0-9]{5,8}|[0-9][A-Za-z0-9]{3})"
_EXTENSION = r"[0-9A-WY-Za-wy-z](?:-[A-Za-z0-9]{2,8})+"
_PRIVATE_USE = r"x(?:-[A-Za-z0-9]{1,8})+"

_TAG = re.compile(
    rf"^(?P<language>{_LANGUAGE})"
    rf"(?:-(?P<script>{_SCRIPT}))?"
    rf"(?:-(?P<region>{_REGION}))?"
    rf"(?P<variants>(?:-{_VARIANT})*)"
    rf"(?P<extensions>(?:-{_EXTENSION})*)"
    rf"(?P<private>(?:-{_PRIVATE_USE})?)$"
)

_CHARACTERS = re.compile(r"^[A-Za-z0-9-]+$")

#: Registrable subtags that do not name a language of a page.
NON_LANGUAGES = frozenset({"und", "zxx"})

EXAMPLES = "en, en-GB, pt-BR, es-419 or zh-Hant-TW"


class InvalidLanguageTag(ValueError):
    """The text cannot declare a page language. The message is user-facing."""


def _quote(text: str, limit: int = 40) -> str:
    """Echo user input inside a message without markup, control characters or length."""
    cleaned = re.sub(r"[^A-Za-z0-9-]+", " ", text)
    return f'"{" ".join(cleaned.split())[:limit]}"'


def normalize_language_tag(value: str | None) -> str:
    """Return the canonical tag, or raise ``InvalidLanguageTag``.

    Canonical form is the BCP 47 recommendation: language lowercase, script
    title case, region uppercase.
    """
    text = "" if value is None else str(value).strip()
    if not text:
        raise InvalidLanguageTag(
            "A language tag is required. Choose the page's primary language; "
            "AccessLens never guesses it."
        )
    if len(text) > MAX_TAG_LENGTH:
        raise InvalidLanguageTag(
            f"A language tag has at most {MAX_TAG_LENGTH} characters. "
            f"Use a shorter BCP 47 tag such as {EXAMPLES}."
        )
    if "--" in text or text.startswith("-") or text.endswith("-"):
        raise InvalidLanguageTag(
            f"{_quote(text)} is not a valid BCP 47 language tag. Use {EXAMPLES}."
        )
    if not _CHARACTERS.match(text):
        raise InvalidLanguageTag(
            "A language tag uses only letters, digits and single hyphens, so "
            f"{_quote(text)} is not valid. Use {EXAMPLES}."
        )

    match = _TAG.match(text)
    if match is None:
        raise InvalidLanguageTag(
            f"{_quote(text)} is not a valid BCP 47 language tag. Use {EXAMPLES}."
        )
    if match.group("language").lower() in NON_LANGUAGES:
        raise InvalidLanguageTag(
            f"{_quote(text)} does not name a language, so it cannot declare the "
            f"page language. Use {EXAMPLES}."
        )
    return _canonical(match)


def _canonical(match: re.Match[str]) -> str:
    parts = [match.group("language").lower()]
    if match.group("script"):
        parts.append(match.group("script").title())
    if match.group("region"):
        parts.append(match.group("region").upper())
    for group in ("variants", "extensions", "private"):
        value = match.group(group)
        if value:
            parts.append(value.lstrip("-").lower())
    return "-".join(parts)


__all__ = [
    "EXAMPLES",
    "InvalidLanguageTag",
    "MAX_TAG_LENGTH",
    "NON_LANGUAGES",
    "normalize_language_tag",
]
