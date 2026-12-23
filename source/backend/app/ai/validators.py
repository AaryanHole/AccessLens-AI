"""Reject malformed or unsafe model output before it is stored.

Architecture §9.3: schema validation, length caps, a forbidden-token scan and a
JSON-only retry. A validation failure is a 422 at the API boundary, never a silent
store, and the deterministic provider is held to the same rules as a cloud model.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from html.parser import HTMLParser
from typing import Any

from app.ai.base import (
    REPAIR_MODES,
    ExplanationDraft,
    PatchKind,
    RepairDraft,
    RepairMode,
)
from app.ai.errors import AIInvalidOutputError
from app.ai.language_tags import InvalidLanguageTag, normalize_language_tag
from app.scanner.node_context import ElementContext, parse_element

#: Per-field caps. Longer text is truncated, not rejected: a verbose but useful
#: answer should not cost a second API call. Empty text is rejected.
FIELD_LIMITS: dict[str, int] = {
    "summary": 600,
    "who_affected": 800,
    "what_happens": 1200,
    "why_matters": 900,
    "manual_test": 1200,
}

REQUIRED_FIELDS = tuple(FIELD_LIMITS)

#: Content that a remediation assistant must never emit. External URLs are
#: forbidden too (outside allowlisted help URLs), so a reply cannot smuggle a
#: network reference into copy a developer might paste.
_FORBIDDEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("script_tag", re.compile(r"<\s*script\b", re.IGNORECASE)),
    ("iframe_tag", re.compile(r"<\s*iframe\b", re.IGNORECASE)),
    ("object_tag", re.compile(r"<\s*object\b", re.IGNORECASE)),
    ("embed_tag", re.compile(r"<\s*embed\b", re.IGNORECASE)),
    ("event_handler", re.compile(r"\bon[a-z]+\s*=", re.IGNORECASE)),
    ("javascript_url", re.compile(r"\bjavascript\s*:", re.IGNORECASE)),
    ("fetch_call", re.compile(r"\bfetch\s*\(", re.IGNORECASE)),
    ("xhr_call", re.compile(r"\bXMLHttpRequest\b", re.IGNORECASE)),
    ("external_url", re.compile(r"https?://", re.IGNORECASE)),
)

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def _clean_text(value: str, limit: int) -> str:
    collapsed = " ".join(value.split())
    return collapsed[:limit].strip()


def parse_json_object(raw: str) -> Mapping[str, Any]:
    """Extract one JSON object from a model reply.

    Models occasionally wrap JSON in markdown fences or add a sentence before it;
    the first balanced object is accepted and everything else is ignored.
    """
    text = _FENCE.sub("", raw.strip())
    try:
        loaded = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end <= start:
            raise AIInvalidOutputError("The provider did not return a JSON object.") from None
        try:
            loaded = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            raise AIInvalidOutputError("The provider returned invalid JSON.") from exc

    if not isinstance(loaded, dict):
        raise AIInvalidOutputError("The provider returned JSON that is not an object.")
    return loaded


def validate_explanation(payload: Mapping[str, Any]) -> ExplanationDraft:
    """Return a clean draft, or raise ``AIInvalidOutputError`` with field details."""
    if not isinstance(payload, Mapping):
        raise AIInvalidOutputError("The explanation payload is not an object.")

    missing = [field for field in REQUIRED_FIELDS if not isinstance(payload.get(field), str)]
    if missing:
        raise AIInvalidOutputError(
            "The explanation is missing required text fields.",
            details={"fields": missing},
        )

    cleaned: dict[str, str] = {}
    for field, limit in FIELD_LIMITS.items():
        text = _clean_text(str(payload[field]), limit)
        if not text:
            raise AIInvalidOutputError(
                f"The explanation field {field!r} is empty.",
                details={"fields": [field]},
            )
        cleaned[field] = text

    forbidden: dict[str, list[str]] = {}
    for field, text in cleaned.items():
        hits = [label for label, pattern in _FORBIDDEN_PATTERNS if pattern.search(text)]
        if hits:
            forbidden[field] = hits
    if forbidden:
        raise AIInvalidOutputError(
            "The explanation contained content a remediation reply must not include.",
            details={"forbidden": forbidden},
        )

    return ExplanationDraft(**cleaned)


# ---------------------------------------------------------------------------
# Phase 4: repair patches
# ---------------------------------------------------------------------------

REPAIR_CODE_LIMIT = 8_000
REPAIR_RATIONALE_LIMIT = 1_600
REPAIR_CAVEAT_LIMIT = 400
MAX_CAVEATS = 6
DEFAULT_CAVEAT = "Review this patch against the real page before applying it."

_VOID_ELEMENTS = frozenset(
    {
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr",
    }
)

#: Elements that can execute, navigate, or pull something from outside the patch.
_FORBIDDEN_FRAGMENT_TAGS = frozenset(
    {"script", "style", "link", "meta", "base", "iframe", "object", "embed", "form"}
)
_FORBIDDEN_DOCUMENT_TAGS = frozenset(
    {"script", "link", "base", "iframe", "object", "embed", "form"}
)
_REFRESH = re.compile(r"http-equiv\s*=\s*[\"']?refresh", re.IGNORECASE)
_SRCDOC = re.compile(r"\bsrcdoc\s*=", re.IGNORECASE)
_EXTERNAL_REF = re.compile(
    r"\b(?:src|href|action|formaction|poster|data|srcset|xlink:href)\s*=\s*"
    r"(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+))",
    re.IGNORECASE,
)
_EXTERNAL_SCHEME = re.compile(
    r"^\s*(?:https?:|//|file:|javascript:|vbscript:|data:text/html)", re.IGNORECASE
)
_CSS_UNSAFE = re.compile(
    r"(?:@import\b|expression\s*\(|javascript\s*:|vbscript\s*:|-moz-binding\s*:|"
    r"behavior\s*:|url\s*\(\s*[\"']?\s*(?:https?:|//))",
    re.IGNORECASE,
)
_EVENT_ATTRIBUTE = re.compile(r"\s+on[a-z]+\s*=", re.IGNORECASE)


class _HtmlCheck(HTMLParser):
    """A small, strict well-formedness check for a patch fragment."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []
        self.tags: list[str] = []
        self.errors: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lower = tag.lower()
        self.tags.append(lower)
        if lower in _VOID_ELEMENTS:
            return
        self.stack.append(lower)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append(tag.lower())

    def handle_endtag(self, tag: str) -> None:
        lower = tag.lower()
        if lower in _VOID_ELEMENTS:
            return
        if self.stack and self.stack[-1] == lower:
            self.stack.pop()
            return
        self.errors.append(f"unexpected closing tag </{lower}>")
        if lower in self.stack:
            while self.stack and self.stack.pop() != lower:
                continue

    def close(self) -> None:
        super().close()
        if self.stack:
            self.errors.append("unclosed element(s): " + ", ".join(self.stack))


def _html_check(code: str, *, document: bool, allow_viewport_meta: bool = False) -> _HtmlCheck:
    check = _HtmlCheck()
    try:
        check.feed(code)
        check.close()
    except Exception as exc:  # noqa: BLE001 - parser failures are invalid output
        raise AIInvalidOutputError(
            "The patch is not parseable as HTML.",
            details={"reason": type(exc).__name__},
        ) from exc

    if check.errors:
        raise AIInvalidOutputError(
            "The patch is not well-formed HTML.",
            details={"errors": check.errors[:4]},
        )

    forbidden_tags = _FORBIDDEN_DOCUMENT_TAGS if document else _FORBIDDEN_FRAGMENT_TAGS
    safe_viewport_meta = allow_viewport_meta and bool(
        re.fullmatch(
            r"<meta\b(?=[^>]*\bname\s*=\s*(['\"]?)viewport\1)(?![^>]*\bhttp-equiv\s*=)[^>]*>\s*",
            code,
            re.IGNORECASE | re.DOTALL,
        )
    )
    forbidden = sorted(set(check.tags) & (forbidden_tags - ({"meta"} if safe_viewport_meta else set())))
    if forbidden:
        raise AIInvalidOutputError(
            "The patch contains an element a repair must not use.",
            details={"elements": forbidden},
        )

    if document:
        missing = [tag for tag in ("html", "head", "body") if tag not in check.tags]
        if missing:
            raise AIInvalidOutputError(
                "A document patch must contain html, head and body.",
                details={"missing": missing},
            )
    return check


def _check_external_references(code: str) -> None:
    for match in _EXTERNAL_REF.finditer(code):
        value = next((group for group in match.groups() if group is not None), "")
        if _EXTERNAL_SCHEME.match(value):
            raise AIInvalidOutputError(
                "The patch references a resource outside the sandbox.",
                details={"reference": value[:120]},
            )
    if _SRCDOC.search(code) or _REFRESH.search(code):
        raise AIInvalidOutputError(
            "The patch contains an embedded document or refresh.",
            details={"forbidden": ["srcdoc/meta-refresh"]},
        )


def _check_css(code: str) -> None:
    if _CSS_UNSAFE.search(code):
        raise AIInvalidOutputError(
            "The CSS patch references an external or executable resource.",
            details={"rule": "unsafe_css"},
        )
    if code.count("{") != code.count("}"):
        raise AIInvalidOutputError(
            "The CSS patch has unbalanced braces.",
            details={"open": code.count("{"), "close": code.count("}")},
        )


def _root_start_tag(code: str) -> ElementContext | None:
    """The single ``<html …>`` start tag an attribute patch is allowed to be.

    A whole document also starts with ``<html``; it is not an attribute patch,
    because its start tag is not the entire code.
    """
    text = (code or "").strip()
    if not text.lower().startswith("<html"):
        return None
    element = parse_element(text)
    if element is None or element.tag != "html" or element.start_tag != text:
        return None
    return element


def _attribute_map(element: ElementContext) -> dict[str, str]:
    return {name.lower(): (value or "") for name, value in element.attributes}


def _check_root_attribute_patch(code_before: str, code_after: ElementContext) -> None:
    """A root attribute patch may only touch ``lang`` and must set a valid tag."""
    after = _attribute_map(code_after)
    if "lang" not in after:
        raise AIInvalidOutputError(
            "An attribute patch on <html> must set the lang attribute.",
            details={"fields": ["lang"]},
        )
    try:
        normalize_language_tag(after["lang"])
    except InvalidLanguageTag as exc:
        raise AIInvalidOutputError(
            str(exc), details={"field": "lang", "value": after["lang"][:40]}
        ) from exc

    before_text = (code_before or "").strip()
    if not before_text.lower().startswith("<html"):
        return
    before_element = parse_element(before_text)
    if before_element is None or before_element.tag != "html":
        return

    before = _attribute_map(before_element)
    changed = {name for name, value in before.items() if after.get(name) != value}
    added = set(after) - set(before)
    unexpected = sorted((changed | added) - {"lang"})
    if unexpected:
        raise AIInvalidOutputError(
            "The patch changes attributes other than lang on <html>, so the rest "
            "of the document would not be preserved.",
            details={"attributes": unexpected},
        )


def _check_style_blocks(code: str) -> None:
    for match in re.finditer(
        r"<style\b[^>]*>(.*?)</style>", code, re.IGNORECASE | re.DOTALL
    ):
        _check_css(match.group(1))


def scan_forbidden(text: str) -> list[str]:
    """Expose the token scan for tests and prompt-safety checks."""
    return [label for label, pattern in _FORBIDDEN_PATTERNS if pattern.search(text)]


def _prose(value: Any, field: str, limit: int) -> str:
    if not isinstance(value, str):
        raise AIInvalidOutputError(
            f"The repair field {field!r} is missing.", details={"fields": [field]}
        )
    cleaned = " ".join(value.split())[:limit].strip()
    if not cleaned:
        raise AIInvalidOutputError(
            f"The repair field {field!r} is empty.", details={"fields": [field]}
        )
    hits = scan_forbidden(cleaned)
    if hits:
        raise AIInvalidOutputError(
            "The repair explanation contained content a remediation reply must not include.",
            details={"forbidden": {field: hits}},
        )
    return cleaned


def validate_repair(
    payload: Mapping[str, Any],
    *,
    mode: RepairMode,
    original_snippet: str = "",
    selectors: tuple[str, ...] = (),
    wcag_refs: tuple[str, ...] = (),
) -> RepairDraft:
    """Return a clean patch draft, or raise ``AIInvalidOutputError``.

    The stored node is authoritative for ``code_before``: a model cannot rewrite
    the history it claims to be fixing. All executable and network-capable
    constructs are rejected here, before the sandbox ever sees the patch.
    """
    if not isinstance(payload, Mapping):
        raise AIInvalidOutputError("The repair payload is not an object.")
    if mode not in REPAIR_MODES:
        raise AIInvalidOutputError(
            "Unknown repair mode.", details={"mode": mode, "allowed": list(REPAIR_MODES)}
        )

    language_raw = payload.get("language")
    language = str(language_raw).strip().lower() if isinstance(language_raw, str) else ""
    if language not in {"html", "css"}:
        raise AIInvalidOutputError(
            "The patch language must be html or css. Script patches are not accepted.",
            details={"language": language_raw},
        )

    code_after_raw = payload.get("code_after")
    if not isinstance(code_after_raw, str):
        raise AIInvalidOutputError(
            "The patch has no code_after.", details={"fields": ["code_after"]}
        )
    code_after = code_after_raw.strip()
    if not code_after:
        raise AIInvalidOutputError(
            "The patch's code_after is empty.", details={"fields": ["code_after"]}
        )
    if len(code_after) > REPAIR_CODE_LIMIT:
        raise AIInvalidOutputError(
            "The patch is larger than a reviewable repair.",
            details={"limit": REPAIR_CODE_LIMIT, "length": len(code_after)},
        )

    code_before_raw = payload.get("code_before")
    provided_before = code_before_raw if isinstance(code_before_raw, str) else ""

    stripped = code_after.lstrip().lower()
    root_tag = _root_start_tag(code_after)
    if language == "css":
        patch_kind: PatchKind = "css"
        code_before = provided_before.strip()
        _check_css(code_after)
    elif root_tag is not None:
        # One attribute on the document element: the page around it is untouched.
        patch_kind = "attribute"
        code_before = original_snippet.strip() or provided_before.strip()
        _check_root_attribute_patch(code_before, root_tag)
        _check_external_references(code_after)
    elif stripped.startswith("<!doctype") or stripped.startswith("<html"):
        patch_kind = "structure"
        code_before = provided_before.strip()
        _html_check(code_after, document=True)
        _check_external_references(code_after)
        _check_style_blocks(code_after)
    else:
        patch_kind = "markup"
        code_before = original_snippet.strip() or provided_before.strip()
        original_is_viewport_meta = bool(
            re.fullmatch(
                r"<meta\b(?=[^>]*\bname\s*=\s*(['\"]?)viewport\1)[^>]*>\s*",
                code_before,
                re.IGNORECASE | re.DOTALL,
            )
        )
        _html_check(code_after, document=False, allow_viewport_meta=original_is_viewport_meta)
        _check_external_references(code_after)

    if len(code_before) > REPAIR_CODE_LIMIT:
        raise AIInvalidOutputError(
            "The original fragment is too large to diff.",
            details={"limit": REPAIR_CODE_LIMIT},
        )

    if _EVENT_ATTRIBUTE.search(code_after):
        raise AIInvalidOutputError(
            "The patch contains an inline event handler.",
            details={"forbidden": ["event_handler"]},
        )
    if re.search(r"\bjavascript\s*:", code_after, re.IGNORECASE):
        raise AIInvalidOutputError(
            "The patch contains a javascript: URL.",
            details={"forbidden": ["javascript_url"]},
        )
    if re.search(r"<\s*script\b", code_after, re.IGNORECASE):
        raise AIInvalidOutputError(
            "The patch contains a script element.",
            details={"forbidden": ["script_tag"]},
        )

    rationale = _prose(payload.get("rationale"), "rationale", REPAIR_RATIONALE_LIMIT)

    raw_caveats = payload.get("caveats")
    caveats: list[str] = []
    if isinstance(raw_caveats, list):
        for item in raw_caveats[:MAX_CAVEATS]:
            if isinstance(item, str) and item.strip():
                caveats.append(_prose(item, "caveats", REPAIR_CAVEAT_LIMIT))
    if not caveats:
        caveats = [DEFAULT_CAVEAT]

    _ = selectors  # selectors are part of the prompt, not the patch contract
    return RepairDraft(
        code_before=code_before,
        code_after=code_after,
        language=language,  # type: ignore[arg-type]
        patch_kind=patch_kind,
        rationale=rationale,
        caveats=tuple(caveats),
        wcag_refs=tuple(wcag_refs),
    )


__all__ = [
    "DEFAULT_CAVEAT",
    "FIELD_LIMITS",
    "MAX_CAVEATS",
    "REPAIR_CODE_LIMIT",
    "REPAIR_CAVEAT_LIMIT",
    "REPAIR_RATIONALE_LIMIT",
    "REQUIRED_FIELDS",
    "parse_json_object",
    "scan_forbidden",
    "validate_explanation",
    "validate_repair",
]
