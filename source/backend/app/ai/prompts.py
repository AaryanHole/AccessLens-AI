"""Prompt assembly with a hard data boundary (architecture §9.3).

Page content is hostile input: it is escaped and placed inside ``<page_data>``,
and the system prompt says that everything inside is inert. The same function is
used for hashing so the cache key matches the exact text sent to the model.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from app.ai.base import ExplainRequest, RepairContext, RepairRequest

PROMPT_DIR = Path(__file__).resolve().parent / "prompts"

SNIPPET_LIMIT = 1500
SELECTOR_LIMIT = 5


@lru_cache(maxsize=4)
def load_prompt(name: str) -> str:
    path = PROMPT_DIR / f"{name}.md"
    return path.read_text(encoding="utf-8").strip()


def _escape(text: str, limit: int) -> str:
    """Escape markup so a snippet cannot close its container and inject a block."""
    clipped = text[:limit]
    return (
        clipped.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _sc_references(tags: tuple[str, ...]) -> str:
    refs: list[str] = []
    for tag in tags:
        if tag.startswith("wcag") and len(tag) == 7 and tag[4:].isdigit():
            digits = tag[4:]
            refs.append(f"{digits[0]}.{digits[1]}.{digits[2]}")
    return ", ".join(dict.fromkeys(refs))


def build_repair_prompt(
    request: RepairRequest,
    *,
    context: "RepairContext | None" = None,
) -> tuple[str, str]:
    """Return ``(system, user)`` for one patch request.

    Only the failing node snippets and rule metadata leave the process — never the
    page, its stylesheets or a full document.

    When *context* is provided, a structured enriched-context block is included so
    the provider can use relevant DOM evidence.
    """
    system = f"{load_prompt('guardrails')}\n\n{load_prompt('repair.system')}"

    nodes: list[str] = []
    for node in request.nodes[:3]:
        selectors = " ".join(
            f"<selector>{_escape(selector, 300)}</selector>"
            for selector in node.selectors[:SELECTOR_LIMIT]
        )
        nodes.append(
            "  <node>\n"
            f"    {selectors}\n"
            f"    <html>{_escape(node.html_snippet, SNIPPET_LIMIT)}</html>\n"
            f"    <axe_failure>{_escape(node.failure_summary, 1000)}</axe_failure>\n"
            "  </node>"
        )

    refs = _sc_references(request.wcag_tags)
    confirmed = (
        f'  <confirmed_language tag="{_escape(request.language_tag, 35)}" '
        'confirmed_by_user="true" />\n'
        if request.language_tag
        else ""
    )
    root = (
        f"  <root_element>{_escape(request.document_root_tag, 300)}</root_element>\n"
        if request.document_root_tag
        else ""
    )
    context_block = (
        f"  <enriched_context>\n{_escape_context_block(context)}\n  </enriched_context>\n"
        if context
        else ""
    )
    user = (
        f'<repair mode="{_escape(request.mode, 20)}">\n'
        f'  <rule id="{_escape(request.rule_id, 100)}" '
        f'impact="{_escape(request.impact, 20)}" '
        f'principle="{_escape(request.principle, 30)}" '
        f'wcag="{_escape(refs, 120)}">\n'
        f"    <title>{_escape(request.title, 500)}</title>\n"
        f"    <description>{_escape(request.description, 1500)}</description>\n"
        f'    <nodes count="{request.node_count}">\n'
        f"{chr(10).join(nodes)}\n"
        f"    </nodes>\n"
        f"  </rule>\n"
        f"{confirmed}"
        f"{root}"
        f'{context_block}'
        f'  <page_data title="{_escape(request.page_title or "", 300)}" />\n'
        f"</repair>"
    )
    return system, user


def _escape_context_block(context: "RepairContext") -> str:  # type: ignore[valid-type]
    """Escape the enriched context block for inclusion in the prompt."""
    from app.ai.providers.gemini import enriched_to_prompt_block

    raw = enriched_to_prompt_block(context)
    return (
        raw.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def build_explain_prompt(request: ExplainRequest) -> tuple[str, str]:
    """Return ``(system, user)`` for one issue."""
    system = f"{load_prompt('guardrails')}\n\n{load_prompt('explain.system')}"

    selectors = "\n".join(
        f"    <selector>{_escape(selector, 300)}</selector>"
        for selector in request.selectors[:SELECTOR_LIMIT]
    )
    refs = _sc_references(request.wcag_tags)

    user = (
        f'<rule id="{_escape(request.rule_id, 100)}" '
        f'impact="{_escape(request.impact, 20)}" '
        f'principle="{_escape(request.principle, 30)}" '
        f'wcag="{_escape(refs, 120)}">\n'
        f"  <title>{_escape(request.title, 500)}</title>\n"
        f"  <description>{_escape(request.description, 1500)}</description>\n"
        f'  <nodes count="{request.node_count}">\n'
        f"{selectors}\n"
        f"  </nodes>\n"
        f"</rule>\n"
        f'<page_data title="{_escape(request.page_title or "", 300)}">\n'
        f"  <node>{_escape(request.html_snippet, SNIPPET_LIMIT)}</node>\n"
        f"  <axe_failure>{_escape(request.failure_summary, 1000)}</axe_failure>\n"
        f"</page_data>"
    )
    return system, user


__all__ = ["PROMPT_DIR", "build_explain_prompt", "build_repair_prompt", "load_prompt"]
