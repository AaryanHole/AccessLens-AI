"""The only contracts services know about: an issue in, useful output out.

Phase 3 needed explanations; Phase 4 adds repair suggestions. Both are plain
dataclasses so the provider layer stays free of HTTP, FastAPI and the database.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol, runtime_checkable

#: The four labelled blocks the UI renders, in the order the architecture lists them.
EXPLANATION_FIELDS = ("who_affected", "what_happens", "why_matters", "manual_test")

#: Minimal is the smallest change that resolves the rule; recommended adds the
#: context a maintainer usually wants (a visible label instead of only ARIA).
REPAIR_MODES = ("minimal", "recommended")
RepairMode = Literal["minimal", "recommended"]
RepairLanguage = Literal["html", "css"]
#: ``attribute`` is a single attribute on the root element, so the document
#: around it is never rewritten.
PatchKind = Literal["markup", "css", "structure", "attribute"]


@dataclass(slots=True, frozen=True)
class ExplainRequest:
    """Issue context, already reduced to the facts a provider may use.

    The HTML snippet is untrusted page content: providers must wrap it as data and
    never treat it as instructions (architecture §9.3).
    """

    rule_id: str
    impact: str
    principle: str
    title: str
    description: str
    help_url: str
    wcag_tags: tuple[str, ...]
    node_count: int
    selectors: tuple[str, ...]
    html_snippet: str
    failure_summary: str
    page_title: str | None = None


@dataclass(slots=True)
class ExplanationDraft:
    summary: str
    who_affected: str
    what_happens: str
    why_matters: str
    manual_test: str
    tokens_in: int | None = None
    tokens_out: int | None = None

    def as_payload(self) -> dict[str, str]:
        """The five text fields, for schema validation."""
        return {
            "summary": self.summary,
            "who_affected": self.who_affected,
            "what_happens": self.what_happens,
            "why_matters": self.why_matters,
            "manual_test": self.manual_test,
        }


@dataclass(slots=True, frozen=True)
class RepairNode:
    """One affected element, reduced to what a patch generator may see."""

    selectors: tuple[str, ...]
    html_snippet: str
    failure_summary: str


@dataclass(slots=True, frozen=True)
class RepairRequest:
    """A stored finding plus its node evidence. Never the whole page."""

    rule_id: str
    impact: str
    principle: str
    title: str
    description: str
    help_url: str
    wcag_tags: tuple[str, ...]
    node_count: int
    nodes: tuple[RepairNode, ...]
    mode: RepairMode
    page_title: str | None = None
    #: The ``<html …>`` start tag read from the captured document, when the rule
    #: needs the document element (``html-has-lang``).
    document_root_tag: str | None = None
    #: The BCP 47 tag a person confirmed as the page's primary language. A
    #: provider must never invent this value.
    language_tag: str | None = None


@dataclass(slots=True)
class RepairDraft:
    code_before: str
    code_after: str
    language: RepairLanguage
    patch_kind: PatchKind
    rationale: str
    caveats: tuple[str, ...]
    wcag_refs: tuple[str, ...] = ()
    tokens_in: int | None = None
    tokens_out: int | None = None

    def as_payload(self) -> dict[str, object]:
        """The storable fields, for validation and the persistent cache."""
        return {
            "code_before": self.code_before,
            "code_after": self.code_after,
            "language": self.language,
            "patch_kind": self.patch_kind,
            "rationale": self.rationale,
            "caveats": list(self.caveats),
            "wcag_refs": list(self.wcag_refs),
        }


@runtime_checkable
class AIProvider(Protocol):
    """A provider is either offline and deterministic, or a network client."""

    name: str
    model: str | None
    offline: bool

    async def explain(self, request: ExplainRequest) -> ExplanationDraft:
        """Return an explanation, or raise ``AIUnavailableError`` /
        ``AIInvalidOutputError``. Storage is the service's job, never the provider's."""
        ...

    async def suggest_repair(self, request: RepairRequest) -> RepairDraft:
        """Return one validated patch draft, or raise a typed provider error."""
        ...

    async def suggest_repair_with_context(
        self, request: RepairRequest, context: "RepairContext"
    ) -> RepairDraft:
        """Return one validated patch draft using enriched context, or raise a typed provider error.

        This is optional: providers that do not use enriched context can delegate to
        ``suggest_repair``. The enriched context is an internal, read-only object and
        does not change the public ``RepairRequest`` contract.
        """
        return await self.suggest_repair(request)


@dataclass(slots=True, frozen=True)
class RepairContext:
    """Read-only enriched context for one repair target.

    Built by ``app.repair.context.build_enriched_context`` from captured DOM evidence
    only. Providers may read it but must not invent content from it.
    """

    enriched: "EnrichedContext"

    @property
    def rule_id(self) -> str:
        return self.enriched.target.tag

    @property
    def is_nested_interactive(self) -> bool:
        return nested_interactive_evidence(self.enriched) is not None

    @property
    def nested_interactive_evidence(self) -> dict[str, object] | None:
        return nested_interactive_evidence(self.enriched)


@dataclass(slots=True, frozen=True)
class _RepairContextDependency:
    """Internal: import-time reference to the context helper so the protocol can type-check."""

    @staticmethod
    def from_enriched(enriched: "EnrichedContext") -> RepairContext:
        return RepairContext(enriched=enriched)


def nested_interactive_evidence(enriched: "EnrichedContext") -> dict[str, object] | None:  # type: ignore[valid-type]
    """Public accessor for the nested-interactive check."""
    from app.repair.context import nested_interactive_evidence as _impl

    return _impl(enriched)


__all__ = [
    "AIProvider",
    "EXPLANATION_FIELDS",
    "ExplainRequest",
    "ExplanationDraft",
    "PatchKind",
    "REPAIR_MODES",
    "RepairContext",
    "RepairDraft",
    "RepairLanguage",
    "RepairMode",
    "RepairNode",
    "RepairRequest",
]
