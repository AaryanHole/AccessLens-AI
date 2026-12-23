"""Issue read models: the one place an ORM issue becomes an API payload."""

from __future__ import annotations

import json

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, ErrorCode
from app.models import Explanation, Issue, Scan, ScanPage
from app.repositories import issues as issue_repo
from app.repositories import repairs as repair_repo
from app.schemas.knowledge import ExplanationRead, IssueDetailRead, IssueScanContext
from app.schemas.repair import RepairRead
from app.schemas.scan import IssueNodeRead, IssueRead

_IMPACT_ORDER = {"critical": 0, "serious": 1, "moderate": 2, "minor": 3}


def _json_list(raw: str | None) -> list[str]:
    try:
        value = json.loads(raw or "[]")
    except ValueError:
        return []
    return [str(item) for item in value] if isinstance(value, list) else []


def _json_object(raw: str | None) -> dict[str, float] | None:
    if not raw:
        return None
    try:
        value = json.loads(raw)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def to_issue_read(issue: Issue) -> IssueRead:
    nodes = [
        IssueNodeRead(
            id=node.id,
            ordinal=node.ordinal,
            target_selectors=_json_list(node.target_selectors),
            xpath=node.xpath,
            html_snippet=node.html_snippet,
            failure_summary=node.failure_summary,
            bbox=_json_object(node.bbox),
            screenshot_path=node.screenshot_path,
            is_hidden=bool(node.is_hidden),
        )
        for node in sorted(issue.nodes, key=lambda item: item.ordinal)
    ]

    return IssueRead(
        id=issue.id,
        scan_id=issue.scan_id,
        page_id=issue.page_id,
        rule_id=issue.rule_id,
        impact=issue.impact,  # type: ignore[arg-type]
        principle=issue.principle,
        title=issue.title,
        description=issue.description,
        help_url=issue.help_url,
        wcag_tags=_json_list(issue.wcag_tags),
        node_count=issue.node_count,
        health_cost=issue.health_cost,
        fingerprint=issue.fingerprint,
        nodes=nodes,
    )


def to_explanation_read(row: Explanation, *, cached: bool) -> ExplanationRead:
    return ExplanationRead(
        id=row.id,
        issue_id=row.issue_id,
        provider=row.provider,
        model=row.model,
        summary=row.summary,
        who_affected=row.who_affected,
        what_happens=row.what_happens,
        why_matters=row.why_matters,
        manual_test=row.manual_test,
        latency_ms=row.latency_ms,
        tokens_in=row.tokens_in,
        tokens_out=row.tokens_out,
        created_at=row.created_at,
        cached=cached,
    )


async def load(
    session: AsyncSession, issue_id: str
) -> tuple[Issue, Scan, ScanPage]:
    """Load the issue and its page context, or raise a 404 that names the issue."""
    issue = await issue_repo.get_issue(session, issue_id)
    if issue is None:
        raise AppError(
            ErrorCode.NOT_FOUND,
            "That issue does not exist.",
            status_code=404,
            details={"issue_id": issue_id},
        )

    scan, page = await issue_repo.get_scan_and_page(session, issue)
    if scan is None or page is None:
        raise AppError(
            ErrorCode.INTERNAL,
            "The issue is missing its scan or captured page.",
            status_code=500,
            details={"issue_id": issue_id},
        )
    return issue, scan, page


def to_detail(
    issue: Issue,
    scan: Scan,
    explanation: Explanation | None,
    repairs: list[RepairRead] | None = None,
) -> IssueDetailRead:
    base = to_issue_read(issue)
    return IssueDetailRead(
        **base.model_dump(),
        repairs=repairs or [],
        scan=IssueScanContext(
            id=scan.id,
            target_type=scan.target_type,  # type: ignore[arg-type]
            target_input=scan.target_input,
            page_title=scan.page_title,
            final_url=scan.final_url,
            score=scan.score,
            wcag_level=scan.wcag_level,
        ),
        explanation=(
            to_explanation_read(explanation, cached=True) if explanation is not None else None
        ),
    )


async def get_detail(
    session: AsyncSession,
    issue_id: str,
    settings=None,  # type: ignore[no-untyped-def]
) -> IssueDetailRead:
    issue, scan, page = await load(session, issue_id)
    rows = sorted(issue.repairs, key=lambda item: item.created_at, reverse=True)
    reads = [repair_repo.to_read(row) for row in rows]
    if settings is not None:
        from app.services import repair_service

        reads = [
            read.with_semantic(semantic)
            if (
                semantic := repair_service.semantic_for_stored_repair(
                    settings, issue, scan, page, row
                )
            )
            is not None
            else read
            for read, row in zip(reads, rows, strict=True)
        ]
    return to_detail(
        issue,
        scan,
        issue.explanation,
        reads,
    )


__all__ = [
    "get_detail",
    "load",
    "to_detail",
    "to_explanation_read",
    "to_issue_read",
]
