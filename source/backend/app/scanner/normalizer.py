"""Turn raw axe JSON into the domain issue drafts the rest of the app uses.

The UI and the database never see axe's payload: this is the seam that lets the
engine be upgraded (or replaced) without touching the frontend.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.scanner.rules_meta import principle_for, severity_rank
from app.scanner.url_guard import fingerprint_for

SNIPPET_LIMIT = 2048
SUMMARY_LIMIT = 1000
MAX_NODES_PER_ISSUE = 25


@dataclass(slots=True)
class NodeDraft:
    target: list[str]
    html_snippet: str
    failure_summary: str
    bbox: dict[str, float] | None = None
    screenshot_path: str | None = None
    is_hidden: bool = False


@dataclass(slots=True)
class IssueDraft:
    rule_id: str
    impact: str
    principle: str
    title: str
    description: str
    help_url: str
    wcag_tags: list[str]
    fingerprint: str
    nodes: list[NodeDraft] = field(default_factory=list)

    @property
    def node_count(self) -> int:
        return len(self.nodes)


def _clean_target(raw: object) -> list[str]:
    if isinstance(raw, list):
        return [str(item) for item in raw if isinstance(item, (str, int))]
    if isinstance(raw, str):
        return [raw]
    return []


def _failure_summary(node: dict) -> str:
    direct = node.get("failureSummary")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()[:SUMMARY_LIMIT]

    messages: list[str] = []
    for group in ("any", "all", "none"):
        for check in node.get(group) or []:
            if isinstance(check, dict) and check.get("message"):
                messages.append(str(check["message"]).strip())
    return " ".join(messages)[:SUMMARY_LIMIT]


def normalize(violations: list[dict]) -> list[IssueDraft]:
    """Convert axe ``violations`` into issue drafts, ordered by severity."""
    drafts: list[IssueDraft] = []

    for violation in violations:
        rule_id = str(violation.get("id") or "").strip()
        if not rule_id:
            continue

        raw_nodes = violation.get("nodes") or []
        nodes: list[NodeDraft] = []
        for node in raw_nodes[:MAX_NODES_PER_ISSUE]:
            if not isinstance(node, dict):
                continue
            target = _clean_target(node.get("target"))
            if not target:
                continue
            nodes.append(
                NodeDraft(
                    target=target,
                    html_snippet=str(node.get("html") or "")[:SNIPPET_LIMIT],
                    failure_summary=_failure_summary(node),
                )
            )

        if not nodes:
            # A violation with no usable node is still a finding: record it once.
            nodes = [
                NodeDraft(
                    target=[],
                    html_snippet="",
                    failure_summary=_failure_summary({}),
                )
            ]

        tags = [str(tag) for tag in (violation.get("tags") or [])]
        selectors = [selector for node in nodes for selector in node.target]

        drafts.append(
            IssueDraft(
                rule_id=rule_id,
                impact=str(violation.get("impact") or "minor"),
                principle=principle_for(rule_id, tags),
                title=str(violation.get("help") or violation.get("description") or rule_id)[:500],
                description=str(violation.get("description") or "")[:2000],
                help_url=str(violation.get("helpUrl") or ""),
                wcag_tags=tags,
                fingerprint=fingerprint_for(rule_id, selectors or [rule_id]),
                nodes=nodes,
            )
        )

    drafts.sort(key=lambda draft: (severity_rank(draft.impact), draft.rule_id))
    return drafts


__all__ = ["IssueDraft", "MAX_NODES_PER_ISSUE", "NodeDraft", "normalize"]
