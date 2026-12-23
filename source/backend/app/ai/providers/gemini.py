"""Optional Gemini adapter over the REST API.

No SDK: one HTTP client, an explicit model name, a hard timeout and at most one
retry. The key travels in a header, never in the URL, so it cannot end up in an
access log. The raw reply is validated before it leaves this module; a reply that
fails validation is never returned as a usable explanation.

Phase 3 only needs explanations. Repair generation is Phase 4 and is deliberately
absent rather than stubbed.
"""

from __future__ import annotations

import re
from typing import Any

import httpx

from app.ai.base import (
    ExplainRequest,
    ExplanationDraft,
    RepairContext,
    RepairDraft,
    RepairRequest,
)
from app.ai.errors import AIInvalidOutputError, AIUnavailableError
from app.ai.prompts import build_explain_prompt, build_repair_prompt
from app.ai.validators import parse_json_object, validate_repair
from app.core.logging import get_logger
from app.repair.context import (
    button_name_evidence,
    dialog_evidence,
    label_content_name_mismatch_evidence,
    label_evidence,
    link_name_evidence,
    nested_interactive_evidence,
)

logger = get_logger(__name__)

PROVIDER_NAME = "gemini"
ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
_REPAIR_INSTRUCTION = (
    "\n\nYour previous reply was rejected. Reply again with one JSON object that "
    "matches the required schema exactly. Use only plain text in every field: no "
    "HTML, no scripts, no event handlers and no URLs."
)
_PATCH_RETRY_INSTRUCTION = (
    "\n\nYour previous reply was rejected. Return one JSON object with code_before, "
    "code_after, language, rationale and caveats. code_after must be one balanced, "
    "script-free HTML fragment or one CSS rule block, with no external references."
)
_SAFE_MODEL = re.compile(r"^[A-Za-z0-9._-]+$")


class GeminiProvider:
    name = PROVIDER_NAME
    offline = False

    def __init__(self, *, api_key: str, model: str, timeout_s: int) -> None:
        if not api_key:
            raise AIUnavailableError(
                "Gemini is selected but no API key is configured.",
                details={"setting": "ACCESSLENS_GEMINI_API_KEY"},
            )
        self._api_key = api_key
        self.model = model if _SAFE_MODEL.match(model) else "gemini-2.5-flash"
        self._timeout_s = timeout_s

    async def explain(self, request: ExplainRequest) -> ExplanationDraft:
        system, user = build_explain_prompt(request)
        prompt = user
        last_invalid: AIInvalidOutputError | None = None

        for attempt in range(2):
            payload = await self._post(system, prompt)
            text, tokens_in, tokens_out = _extract(payload)
            try:
                draft = validate_explanation(parse_json_object(text))
            except AIInvalidOutputError as exc:
                last_invalid = exc
                prompt = user + _REPAIR_INSTRUCTION
                continue

            draft.tokens_in = tokens_in
            draft.tokens_out = tokens_out
            logger.info(
                "ai_call",
                extra={
                    "event": "ai.call",
                    "provider": self.name,
                    "model": self.model,
                    "kind": "explain",
                    "tokens_in": tokens_in,
                    "tokens_out": tokens_out,
                },
            )
            return draft

        raise AIInvalidOutputError(
            "Gemini did not return a usable explanation after one retry.",
            details=last_invalid.details if last_invalid else {},
        )

    async def suggest_repair(self, request: RepairRequest) -> RepairDraft:
        system, user = build_repair_prompt(request)
        prompt = user
        last_invalid: AIInvalidOutputError | None = None
        original = request.nodes[0].html_snippet if request.nodes else ""
        selectors = tuple(
            selector for node in request.nodes for selector in node.selectors
        )

        for _attempt in range(2):
            payload = await self._post(system, prompt)
            text, tokens_in, tokens_out = _extract(payload)
            try:
                draft = validate_repair(
                    parse_json_object(text),
                    mode=request.mode,
                    original_snippet=original,
                    selectors=selectors,
                )
            except AIInvalidOutputError as exc:
                last_invalid = exc
                prompt = user + _PATCH_RETRY_INSTRUCTION
                continue

            draft.tokens_in = tokens_in
            draft.tokens_out = tokens_out
            logger.info(
                "ai_call",
                extra={
                    "event": "ai.call",
                    "provider": self.name,
                    "model": self.model,
                    "kind": "repair",
                    "tokens_in": tokens_in,
                    "tokens_out": tokens_out,
                },
            )
            return draft

        raise AIInvalidOutputError(
            "Gemini did not return a usable repair after one retry.",
            details=last_invalid.details if last_invalid else {},
        )

    async def suggest_repair_with_context(
        self, request: RepairRequest, context: "RepairContext"
    ) -> RepairDraft:
        """Gemini receives the same enriched context object as the offline provider.

        The enriched context is added to the Gemini prompt so the model can use
        relevant DOM evidence when generating a repair.
        """
        system, user = build_repair_prompt(request, context=enriched_to_prompt_block(context))
        prompt = user
        last_invalid: AIInvalidOutputError | None = None
        original = request.nodes[0].html_snippet if request.nodes else ""
        selectors = tuple(
            selector for node in request.nodes for selector in node.selectors
        )

        for _attempt in range(2):
            payload = await self._post(system, prompt)
            text, tokens_in, tokens_out = _extract(payload)
            try:
                draft = validate_repair(
                    parse_json_object(text),
                    mode=request.mode,
                    original_snippet=original,
                    selectors=selectors,
                )
            except AIInvalidOutputError as exc:
                last_invalid = exc
                prompt = user + _PATCH_RETRY_INSTRUCTION
                continue

            draft.tokens_in = tokens_in
            draft.tokens_out = tokens_out
            logger.info(
                "ai_call",
                extra={
                    "event": "ai.call",
                    "provider": self.name,
                    "model": self.model,
                    "kind": "repair_with_context",
                    "tokens_in": tokens_in,
                    "tokens_out": tokens_out,
                },
            )
            return draft

        raise AIInvalidOutputError(
            "Gemini did not return a usable repair after one retry.",
            details=last_invalid.details if last_invalid else {},
        )

    async def _post(self, system: str, user: str) -> dict[str, Any]:
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json",
                "maxOutputTokens": 2048,
            },
        }
        url = ENDPOINT.format(model=self.model)
        try:
            async with httpx.AsyncClient(timeout=self._timeout_s) as client:
                response = await client.post(
                    url,
                    headers={
                        "x-goog-api-key": self._api_key,
                        "Content-Type": "application/json",
                    },
                    json=body,
                )
        except httpx.TimeoutException as exc:
            raise AIUnavailableError(
                "The Gemini request timed out. The offline provider can still explain this issue.",
                details={"reason": "timeout"},
            ) from exc
        except httpx.HTTPError as exc:
            raise AIUnavailableError(
                "The Gemini request failed before a reply arrived.",
                details={"reason": type(exc).__name__},
            ) from exc

        status = response.status_code
        if status in {401, 403}:
            raise AIUnavailableError(
                "Gemini rejected the configured API key.",
                details={"status": status},
            )
        if status == 429:
            raise AIUnavailableError(
                "Gemini's rate limit or quota was reached.",
                details={"status": status},
            )
        if status == 404:
            raise AIUnavailableError(
                "The configured Gemini model was not found.",
                details={"status": status, "model": self.model},
            )
        if status >= 500:
            raise AIUnavailableError(
                "Gemini returned a server error.",
                details={"status": status},
            )
        if status != 200:
            raise AIUnavailableError(
                f"Gemini returned HTTP {status}.",
                details={"status": status},
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise AIInvalidOutputError("Gemini returned a response that was not JSON.") from exc
        if not isinstance(payload, dict):
            raise AIInvalidOutputError("Gemini returned an unexpected response shape.")
        return payload


def _escape_context(text: str, limit: int) -> str:
    """Escape text for inclusion in the repair prompt."""
    return (
        text[:limit]
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def enriched_to_prompt_block(context: RepairContext) -> str:
    """Build a structured enriched-context block for the Gemini repair prompt.

    Only relevant evidence is included: complete target markup, existing
    attributes and ARIA relationships, accessible-name inputs, relevant parent
    and child context, associated labels and fieldsets, dialog relationships,
    relevant CSS declarations, and missing or ambiguous evidence.
    """
    enriched = context.enriched
    target = enriched.target
    parts: list[str] = []

    # Complete target markup
    parts.append("  <target_markup>")
    parts.append(_escape_context(target.outer_html, 4000))
    parts.append("</target_markup>")

    # Existing attributes and ARIA relationships
    aria = target.aria
    parts.append("  <existing_attributes>")
    for name, value in target.attributes:
        if value is not None:
            parts.append(f"    {name}=\"{_escape_context(value, 500)}\"")
    if aria.role:
        parts.append(f"    role=\"{_escape_context(aria.role, 100)}\"")
    parts.append("  </existing_attributes>")

    # Accessible-name inputs
    ni = target.name_inputs
    parts.append("  <accessible_name_inputs>")
    parts.append(f"    visible_text: {_escape_context(ni.visible_text, 500)}")
    if ni.aria_label:
        parts.append(f"    aria_label: {_escape_context(ni.aria_label, 500)}")
    if ni.aria_labelledby:
        parts.append(f"    aria_labelledby: {_escape_context(ni.aria_labelledby, 200)}")
    if ni.labelledby_targets:
        parts.append(f"    labelledby_targets: {_escape_context(' | '.join(ni.labelledby_targets), 500)}")
    if ni.title:
        parts.append(f"    title: {_escape_context(ni.title, 500)}")
    if ni.placeholder:
        parts.append(f"    placeholder: {_escape_context(ni.placeholder, 500)}")
    if ni.alt:
        parts.append(f"    alt: {_escape_context(ni.alt, 500)}")
    if ni.value:
        parts.append(f"    value: {_escape_context(ni.value, 500)}")
    if ni.associated_label_text:
        parts.append(f"    associated_label_text: {_escape_context(ni.associated_label_text, 500)}")
    if ni.associated_legend_text:
        parts.append(f"    associated_legend_text: {_escape_context(ni.associated_legend_text, 500)}")
    if ni.parent_label_text:
        parts.append(f"    parent_label_text: {_escape_context(ni.parent_label_text, 500)}")
    parts.append("  </accessible_name_inputs>")

    # Relevant parent and child context (bounded)
    if enriched.parent_chain:
        parts.append("  <parent_chain>")
        for parent in enriched.parent_chain[:3]:
            parts.append(f"    <parent tag=\"{parent.tag}\">")
            parts.append(_escape_context(parent.outer_html, 1000))
            parts.append("    </parent>")
        parts.append("  </parent_chain>")

    if enriched.direct_children:
        parts.append("  <direct_children>")
        for child in enriched.direct_children[:6]:
            parts.append(f"    {_escape_context(child, 1000)}")
        parts.append("  </direct_children>")

    # Associated labels and fieldsets
    nf = target.nearby_form
    if nf.associated_label_element or nf.associated_label_text:
        parts.append("  <associated_label>")
        if nf.associated_label_element:
            parts.append(f"    element: {_escape_context(nf.associated_label_element, 500)}")
        if nf.associated_label_text:
            parts.append(f"    text: {_escape_context(nf.associated_label_text, 500)}")
        if nf.label_for:
            parts.append(f"    for: {_escape_context(nf.label_for, 100)}")
        parts.append("  </associated_label>")

    if nf.fieldset_element or nf.legend_text:
        parts.append("  <fieldset>")
        if nf.fieldset_element:
            parts.append(f"    element: {_escape_context(nf.fieldset_element, 500)}")
        if nf.legend_text:
            parts.append(f"    legend_text: {_escape_context(nf.legend_text, 500)}")
        parts.append("  </fieldset>")

    # Dialog relationships
    dialog = dialog_evidence(enriched)
    if dialog:
        parts.append("  <dialog_relationship>")
        parts.append(f"    is_dialog: {dialog.get('is_dialog')}")
        if dialog.get('dialog_role'):
            parts.append(f"    dialog_role: {_escape_context(str(dialog.get('dialog_role')), 100)}")
        if dialog.get('aria_label'):
            parts.append(f"    aria_label: {_escape_context(dialog.get('aria_label'), 500)}")
        if dialog.get('aria_labelledby'):
            parts.append(f"    aria_labelledby: {_escape_context(dialog.get('aria_labelledby'), 200)}")
        parts.append("  </dialog_relationship>")

    # Relevant CSS declarations
    if target.css_rules:
        parts.append("  <css_declarations>")
        for rule in target.css_rules[:12]:
            parts.append(f"    <rule selector=\"{_escape_context(rule.selector, 200)}\">")
            parts.append(_escape_context(rule.declarations, 500))
            parts.append("    </rule>")
        parts.append("  </css_declarations>")

    # Missing or ambiguous evidence
    ni2 = target.name_inputs
    missing: list[str] = []
    if not ni2.visible_text.strip() and not ni2.aria_label and not ni2.title:
        missing.append("no visible text, aria-label, or title")
    if ni2.aria_labelledby and not ni2.labelledby_targets:
        missing.append("aria-labelledby references an id not found in the captured document")
    if target.tag in {"input", "select", "textarea"} and not nf.associated_label_text and not ni2.aria_label and not ni2.title:
        missing.append("no associated label, aria-label, or title for this form control")
    if missing:
        parts.append("  <missing_evidence>")
        for m in missing:
            parts.append(f"    - {_escape_context(m, 300)}")
        parts.append("  </missing_evidence>")

    return "\n".join(parts)


def _extract(payload: dict[str, Any]) -> tuple[str, int | None, int | None]:
    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        blocked = payload.get("promptFeedback")
        raise AIUnavailableError(
            "Gemini returned no candidates. The prompt may have been blocked.",
            details={"prompt_feedback": bool(blocked)},
        )

    content = candidates[0].get("content") if isinstance(candidates[0], dict) else None
    parts = content.get("parts") if isinstance(content, dict) else None
    if not isinstance(parts, list):
        raise AIInvalidOutputError("Gemini returned no text parts.")

    texts = [
        str(part.get("text"))
        for part in parts
        if isinstance(part, dict) and part.get("text") and not part.get("thought")
    ]
    if not texts:
        raise AIInvalidOutputError("Gemini returned no text.")

    usage = payload.get("usageMetadata")
    usage = usage if isinstance(usage, dict) else {}
    tokens_in = usage.get("promptTokenCount")
    tokens_out = usage.get("candidatesTokenCount")
    return (
        "\n".join(texts),
        int(tokens_in) if isinstance(tokens_in, int) else None,
        int(tokens_out) if isinstance(tokens_out, int) else None,
    )


__all__ = ["GeminiProvider", "PROVIDER_NAME"]
