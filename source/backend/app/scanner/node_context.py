"""Recover the element behind an axe node snippet.

axe-core shortens ``node.html``: long attribute values are cut with an ellipsis,
and the element's children are dropped when the start tag alone is long. The
stored finding is still honest, but a repair that must read the visible text (for
example ``label-content-name-mismatch``) cannot guess it from that snippet.

This module reads the captured document instead, with stdlib parsing only: no
network, no dependency and no invented text. Every string it returns is copied
from the captured markup.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from html.parser import HTMLParser

VOID_ELEMENTS = frozenset(
    {
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr",
    }
)

#: axe replaces the cut part of an attribute value with one of these markers.
_TRUNCATION_MARKERS = ("...", "\u2026")

#: Elements whose text is never rendered as visible text.
_HIDDEN_TAGS = frozenset({"script", "style", "template", "noscript", "title"})


@dataclass(frozen=True, slots=True)
class ElementContext:
    """One element split into the parts a patch needs to keep unchanged."""

    tag: str
    start_tag: str
    inner_html: str
    end_tag: str
    attributes: tuple[tuple[str, str | None], ...]
    truncated: bool

    @property
    def outer_html(self) -> str:
        return self.start_tag + self.inner_html + self.end_tag

    @property
    def complete(self) -> bool:
        if self.truncated:
            return False
        return bool(self.end_tag) or self.tag in VOID_ELEMENTS

    def attribute(self, name: str) -> str | None:
        lowered = name.lower()
        for key, value in self.attributes:
            if key.lower() == lowered:
                return value
        return None


@dataclass(frozen=True, slots=True)
class TagToken:
    """One tag found in a document, with the offsets that copy its source."""

    tag: str
    closing: bool
    self_closing: bool
    start: int
    end: int
    text: str


class _StartTagParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tag: str | None = None
        self.attrs: list[tuple[str, str | None]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.tag is None:
            self.tag = tag.lower()
            self.attrs = list(attrs)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)


def _start_tag_parts(start_tag: str) -> tuple[str, list[tuple[str, str | None]]]:
    parser = _StartTagParser()
    try:
        parser.feed(start_tag)
        parser.close()
    except Exception:  # noqa: BLE001 - malformed input is reported by the caller
        return "", []
    return parser.tag or "", parser.attrs


def _tag_end(text: str, start: int = 0) -> int:
    """Return the index just after the ``>`` that closes the tag, or -1."""
    quote = ""
    for index in range(start, len(text)):
        char = text[index]
        if quote:
            if char == quote:
                quote = ""
        elif char in {'"', "'"}:
            quote = char
        elif char == ">":
            return index + 1
    return -1


def parse_element(markup: str) -> ElementContext | None:
    """Split one element into start tag, children and end tag.

    ``complete`` is false when the fragment was shortened or the close tag is
    missing, which is the signal that the snippet alone cannot be patched.
    """
    text = (markup or "").strip()
    if not text.startswith("<"):
        return None
    name = re.match(r"<\s*([A-Za-z][\w:-]*)", text)
    if name is None:
        return None

    tag = name.group(1).lower()
    end = _tag_end(text)
    if end == -1:
        return None

    start_tag = text[:end]
    parsed_tag, attributes = _start_tag_parts(start_tag)
    if not parsed_tag:
        return None
    truncated = any(
        marker in (value or "")
        for _key, value in attributes
        for marker in _TRUNCATION_MARKERS
    )

    if tag in VOID_ELEMENTS or start_tag.rstrip().endswith("/>"):
        return ElementContext(tag, start_tag, "", "", tuple(attributes), truncated)

    close = re.search(rf"</\s*{re.escape(tag)}\s*>\s*$", text, re.IGNORECASE)
    if close is None:
        return ElementContext(tag, start_tag, "", "", tuple(attributes), truncated)

    return ElementContext(
        tag=tag,
        start_tag=start_tag,
        inner_html=text[end : close.start()],
        end_tag=text[close.start() :].strip(),
        attributes=tuple(attributes),
        truncated=truncated,
    )


def is_complete(markup: str) -> bool:
    element = parse_element(markup)
    return element is not None and element.complete


class _VisibleText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hidden_depth = 0
        self.stack: list[bool] = []
        self.parts: list[str] = []

    @staticmethod
    def _hidden_here(tag: str, attrs: list[tuple[str, str | None]]) -> bool:
        if tag in _HIDDEN_TAGS:
            return True
        for name, value in attrs:
            if name.lower() == "aria-hidden" and (value or "").strip().lower() == "true":
                return True
        return False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in VOID_ELEMENTS:
            return
        hidden = self.hidden_depth > 0 or self._hidden_here(tag, attrs)
        self.stack.append(hidden)
        if hidden:
            self.hidden_depth += 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        return

    def handle_endtag(self, tag: str) -> None:
        if tag in VOID_ELEMENTS or not self.stack:
            return
        if self.stack.pop():
            self.hidden_depth = max(0, self.hidden_depth - 1)

    def handle_data(self, data: str) -> None:
        if self.hidden_depth == 0:
            self.parts.append(data)


def visible_text(markup: str) -> str:
    """Text a sighted user reads, ignoring ``aria-hidden`` and scripts."""
    if not markup:
        return ""
    parser = _VisibleText()
    try:
        parser.feed(markup)
        parser.close()
    except Exception:  # noqa: BLE001 - fall back to the text collected so far
        pass
    return " ".join("".join(parser.parts).split())


def iter_tags(document: str) -> list[TagToken]:
    """List the tags of a document with their exact source offsets."""
    tokens: list[TagToken] = []
    index = 0
    length = len(document)
    while index < length:
        position = document.find("<", index)
        if position == -1:
            break
        name = re.match(r"</?\s*([A-Za-z][\w:-]*)", document[position : position + 100])
        if name is None:
            index = position + 1
            continue
        end = _tag_end(document, position)
        if end == -1:
            break
        text = document[position:end]
        closing = text.startswith("</")
        tokens.append(
            TagToken(
                tag=name.group(1).lower(),
                closing=closing,
                self_closing=text.rstrip().endswith("/>"),
                start=position,
                end=end,
                text=text,
            )
        )
        index = end
    return tokens


def _trusted_attributes(element: ElementContext) -> list[tuple[str, str]]:
    """Attributes copied in full, so they can identify the element in a document."""
    trusted: list[tuple[str, str]] = []
    for name, value in element.attributes:
        if not value:
            continue
        if any(marker in value for marker in _TRUNCATION_MARKERS):
            continue
        trusted.append((name.lower(), value))
    return trusted


def locate_in_document(document: str, snippet: str) -> str | None:
    """Return the full element markup from the captured document, or None.

    The element is matched by its tag and by the attributes axe copied without
    truncation. Two matches make the lookup ambiguous, and ambiguity is not
    guessed away: the caller gets None.
    """
    element = parse_element(snippet)
    if element is None or not document:
        return None

    trusted = _trusted_attributes(element)
    if not trusted:
        return None

    tokens = iter_tags(document)
    matches: list[int] = []
    for position, token in enumerate(tokens):
        if token.closing or token.tag != element.tag:
            continue
        _tag, attributes = _start_tag_parts(token.text)
        found = {key.lower(): value for key, value in attributes}
        if all(found.get(name) == value for name, value in trusted):
            matches.append(position)
            if len(matches) > 1:
                return None
    if not matches:
        return None

    position = matches[0]
    opening = tokens[position]
    if opening.self_closing or opening.tag in VOID_ELEMENTS:
        return document[opening.start : opening.end]

    depth = 0
    for token in tokens[position + 1 :]:
        if token.tag != opening.tag or token.self_closing:
            continue
        if token.closing:
            if depth == 0:
                return document[opening.start : token.end]
            depth -= 1
        else:
            depth += 1
    return None


def document_root_tag(document: str) -> str | None:
    """The captured ``<html …>`` start tag of a document, or None.

    A language patch needs the real root tag, so the attributes the page already
    carries are copied exactly instead of being replaced.
    """
    for token in iter_tags(document or ""):
        if token.closing or token.tag != "html":
            continue
        return token.text
    return None


def complete_markup(snippet: str, document: str | None = None) -> str:
    """The best honest markup for a stored snippet.

    A complete snippet is returned untouched. A shortened one is replaced by the
    same element from the captured document when that element is found exactly
    once. Otherwise the original snippet is returned so the caller can refuse
    instead of inventing content.
    """
    text = (snippet or "").strip()
    if not text:
        return ""
    element = parse_element(text)
    if element is not None and element.complete:
        return text
    if document:
        located = locate_in_document(document, text)
        if located:
            return located.strip()
    return text


__all__ = [
    "ElementContext",
    "TagToken",
    "VOID_ELEMENTS",
    "complete_markup",
    "document_root_tag",
    "is_complete",
    "iter_tags",
    "locate_in_document",
    "parse_element",
    "visible_text",
]
