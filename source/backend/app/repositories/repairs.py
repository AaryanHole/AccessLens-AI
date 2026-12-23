"""Repair and verification persistence.

A repair is an append-only history entry per issue (the schema has no unique
constraint on the issue), so a minimal and a recommended attempt can coexist and a
newer patch never erases the record of an older one. Verifications are append-only
too: the latest row is this repair's current trial result.
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai.base import RepairDraft
from app.models import Issue, Repair, Verification
from app.models.base import new_id
from app.schemas.repair import (
    RegressionRead,
    RepairRead,
    VerificationEvidence,
    VerificationRead,
)


def _list(raw: str | None) -> list[str]:
    try:
        value = json.loads(raw or "[]")
    except ValueError:
        return []
    return [str(item) for item in value] if isinstance(value, list) else []


def to_read(row: Repair) -> RepairRead:
    return RepairRead(
        id=row.id,
        issue_id=row.issue_id,
        provider=row.provider,
        model=row.model,
        patch_kind=row.patch_kind,
        language=row.language,
        code_before=row.code_before,
        code_after=row.code_after,
        diff=row.diff,
        rationale=row.rationale,
        caveats=_list(row.caveats),
        wcag_refs=_list(row.wcag_refs),
        status=row.status,  # type: ignore[arg-type]
        created_at=row.created_at,
    )


def to_verification_read(row: Verification) -> VerificationRead:
    evidence: VerificationEvidence | None = None
    if row.evidence_json:
        try:
            payload = json.loads(row.evidence_json)
        except ValueError:
            payload = None
        if isinstance(payload, dict):
            raw_regressions = payload.get("regressions")
            regressions = [
                RegressionRead(
                    rule_id=str(item.get("rule_id") or ""),
                    title=str(item.get("title") or ""),
                    nodes=int(item.get("nodes") or 0),
                )
                for item in raw_regressions
                if isinstance(item, dict)
            ] if isinstance(raw_regressions, list) else []
            evidence = VerificationEvidence(
                before=payload.get("before"),
                after=payload.get("after"),
                regressions=regressions,
                target_before=int(payload.get("target_before") or 0),
                target_after=int(payload.get("target_after") or 0),
                semantic_outcome=payload.get("semantic_outcome"),
                semantic_checks=payload.get("semantic_checks") if isinstance(payload.get("semantic_checks"), dict) else None,
            )

    return VerificationRead(
        id=row.id,
        repair_id=row.repair_id,
        status=row.status,  # type: ignore[arg-type]
        rule_id=row.rule_id,
        violations_before=row.violations_before,
        violations_after=row.violations_after,
        new_violations=row.new_violations,
        nodes_total=row.nodes_total,
        nodes_resolved=row.nodes_resolved,
        notes=row.notes,
        duration_ms=row.duration_ms,
        evidence=evidence,
        created_at=row.created_at,
    )


async def create(
    session: AsyncSession,
    *,
    issue_id: str,
    provider: str,
    model: str | None,
    prompt_hash: str,
    draft: RepairDraft,
    diff: str,
) -> Repair:
    row = Repair(
        id=new_id(),
        issue_id=issue_id,
        provider=provider,
        model=model,
        prompt_hash=prompt_hash,
        patch_kind=draft.patch_kind,
        language=draft.language,
        code_before=draft.code_before or None,
        code_after=draft.code_after,
        diff=diff,
        rationale=draft.rationale,
        caveats=json.dumps(list(draft.caveats), ensure_ascii=False),
        wcag_refs=json.dumps(list(draft.wcag_refs), ensure_ascii=False),
        status="suggested",
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def find_identical(
    session: AsyncSession, issue_id: str, prompt_hash: str
) -> Repair | None:
    return await session.scalar(
        select(Repair)
        .where(Repair.issue_id == issue_id, Repair.prompt_hash == prompt_hash)
        .order_by(Repair.created_at.desc())
        .limit(1)
    )


async def get(session: AsyncSession, repair_id: str) -> Repair | None:
    return await session.scalar(
        select(Repair)
        .where(Repair.id == repair_id)
        .options(selectinload(Repair.issue).selectinload(Issue.nodes))
    )


async def list_for_issue(session: AsyncSession, issue_id: str) -> list[Repair]:
    rows = await session.scalars(
        select(Repair)
        .where(Repair.issue_id == issue_id)
        .order_by(Repair.created_at.desc())
    )
    return list(rows.all())


async def set_status(session: AsyncSession, row: Repair, status: str) -> None:
    row.status = status
    await session.commit()


async def create_verification(
    session: AsyncSession,
    *,
    repair_id: str,
    status: str,
    rule_id: str,
    violations_before: int,
    violations_after: int,
    new_violations: int,
    nodes_total: int,
    nodes_resolved: int,
    evidence: dict[str, Any] | None,
    notes: str | None,
    duration_ms: int,
) -> Verification:
    row = Verification(
        id=new_id(),
        repair_id=repair_id,
        status=status,
        rule_id=rule_id,
        violations_before=violations_before,
        violations_after=violations_after,
        new_violations=new_violations,
        nodes_total=nodes_total,
        nodes_resolved=nodes_resolved,
        evidence_json=json.dumps(evidence, ensure_ascii=False) if evidence else None,
        notes=notes,
        duration_ms=duration_ms,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def list_verifications(
    session: AsyncSession, repair_id: str
) -> list[Verification]:
    rows = await session.scalars(
        select(Verification)
        .where(Verification.repair_id == repair_id)
        .order_by(Verification.created_at.desc())
    )
    return list(rows.all())


__all__ = [
    "create",
    "create_verification",
    "find_identical",
    "get",
    "list_for_issue",
    "list_verifications",
    "set_status",
    "to_read",
    "to_verification_read",
]
