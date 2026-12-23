"""Analytics persistence: aggregate SQL only, no materialised views."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Explanation, Issue, ManualReview, Repair, Scan, Verification


def _cutoff(days: int) -> str:
    return (
        (datetime.now(timezone.utc) - timedelta(days=days))
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


async def overview(session: AsyncSession, days: int) -> dict:
    cutoff = _cutoff(days)
    previous_cutoff = _cutoff(days * 2)

    scan_agg = (
        await session.execute(
            select(
                func.sum(case((Scan.created_at >= cutoff, 1), else_=0)).label("scans"),
                func.sum(
                    case(((Scan.created_at >= cutoff) & (Scan.status == "completed"), 1), else_=0)
                ).label("completed"),
                func.sum(
                    case(((Scan.created_at >= cutoff) & (Scan.status == "failed"), 1), else_=0)
                ).label("failed"),
                func.avg(
                    case(
                        (
                            (Scan.created_at >= cutoff)
                            & (Scan.status == "completed")
                            & Scan.score.is_not(None),
                            Scan.score,
                        ),
                        else_=None,
                    )
                ).label("avg_score"),
                func.avg(
                    case(
                        (
                            (Scan.created_at >= previous_cutoff)
                            & (Scan.created_at < cutoff)
                            & (Scan.status == "completed")
                            & Scan.score.is_not(None),
                            Scan.score,
                        ),
                        else_=None,
                    )
                ).label("previous_avg"),
            ).where(Scan.created_at >= previous_cutoff)
        )
    ).one()

    scans = int(scan_agg.scans or 0)
    completed = int(scan_agg.completed or 0)
    failed = int(scan_agg.failed or 0)
    avg_score = scan_agg.avg_score
    previous_avg = scan_agg.previous_avg
    score_delta = (
        float(avg_score) - float(previous_avg)
        if avg_score is not None and previous_avg is not None
        else None
    )

    from sqlalchemy.orm import aliased

    newer_verif = aliased(Verification)
    has_newer = (
        select(newer_verif.id)
        .where(
            newer_verif.repair_id == Verification.repair_id,
            (newer_verif.created_at > Verification.created_at)
            | (
                (newer_verif.created_at == Verification.created_at)
                & (newer_verif.id > Verification.id)
            ),
        )
        .exists()
    )
    resolved_issues = int(
        await session.scalar(
            select(func.count(func.distinct(Repair.issue_id)))
            .select_from(Verification)
            .join(Repair, Verification.repair_id == Repair.id)
            .join(Issue, Repair.issue_id == Issue.id)
            .join(Scan, Issue.scan_id == Scan.id)
            .where(
                Scan.created_at >= cutoff,
                Verification.status == "pass",
                Verification.new_violations == 0,
                Verification.nodes_resolved > 0,
                ~has_newer,
            )
        )
        or 0
    )

    severity_rows = await session.execute(
        select(Issue.impact, func.count())
        .join(Scan, Issue.scan_id == Scan.id)
        .where(Scan.created_at >= cutoff)
        .group_by(Issue.impact)
    )
    issues_by_severity = {"critical": 0, "serious": 0, "moderate": 0, "minor": 0}
    for impact, count in severity_rows.all():
        if impact in issues_by_severity:
            issues_by_severity[impact] = int(count)

    rule_rows = await session.execute(
        select(
            Issue.rule_id,
            func.max(Issue.title).label("title"),
            func.max(Issue.impact).label("impact"),
            func.max(Issue.principle).label("principle"),
            func.count().label("count"),
            func.coalesce(func.sum(Issue.node_count), 0).label("nodes"),
        )
        .join(Scan, Issue.scan_id == Scan.id)
        .where(Scan.created_at >= cutoff)
        .group_by(Issue.rule_id)
        .order_by(func.count().desc(), func.coalesce(func.sum(Issue.node_count), 0).desc())
        .limit(10)
    )
    top_rules = [
        {
            "rule_id": row.rule_id,
            "title": row.title,
            "count": int(row.count),
            "nodes": int(row.nodes or 0),
            "impact": row.impact,
            "principle": row.principle,
        }
        for row in rule_rows.all()
    ]

    principle_rows = await session.execute(
        select(Issue.principle, func.count())
        .join(Scan, Issue.scan_id == Scan.id)
        .where(Scan.created_at >= cutoff)
        .group_by(Issue.principle)
        .order_by(func.count().desc())
    )
    top_principles = [
        {"principle": row[0] or "robust", "count": int(row[1])}
        for row in principle_rows.all()
    ]

    ai_calls_saved = int(
        await session.scalar(
            select(func.count())
            .select_from(Explanation)
            .join(Issue, Explanation.issue_id == Issue.id)
            .join(Scan, Issue.scan_id == Scan.id)
            .where(Scan.created_at >= cutoff, Explanation.provider == "null")
        )
        or 0
    )

    pending_manual_reviews = int(
        await session.scalar(
            select(func.count())
            .select_from(ManualReview)
            .where(ManualReview.status.in_(("pending", "in_progress", "awaiting_evidence")))
        )
        or 0
    )
    total_issues_count = sum(issues_by_severity.values())
    open_critical_serious = issues_by_severity["critical"] + issues_by_severity["serious"]
    verified_repair_rate = (
        round((resolved_issues / total_issues_count) * 100.0, 1)
        if total_issues_count > 0
        else None
    )

    return {
        "days": days,
        "scans": scans,
        "completed": completed,
        "failed": failed,
        "avg_score": float(avg_score) if avg_score is not None else None,
        "score_delta": score_delta,
        "resolved_issues": resolved_issues,
        "issues_by_severity": issues_by_severity,
        "top_rules": top_rules,
        "top_principles": top_principles,
        "ai_calls_saved": ai_calls_saved,
        "pending_manual_reviews": pending_manual_reviews,
        "open_critical_serious": open_critical_serious,
        "verified_repair_rate": verified_repair_rate,
    }


async def trends(session: AsyncSession, days: int, group_by: str) -> list[dict]:
    cutoff = _cutoff(days)
    date_expr = func.substr(Scan.created_at, 1, 10)

    if group_by == "target":
        stmt = (
            select(
                Scan.target_input,
                date_expr.label("date"),
                func.avg(Scan.score).label("score"),
                func.coalesce(func.sum(Scan.total_issues), 0).label("issues"),
                func.count().label("scans"),
            )
            .where(Scan.created_at >= cutoff)
            .group_by(Scan.target_input, date_expr)
            .order_by(date_expr, Scan.target_input)
        )
    else:
        stmt = (
            select(
                date_expr.label("date"),
                func.avg(Scan.score).label("score"),
                func.coalesce(func.sum(Scan.total_issues), 0).label("issues"),
                func.count().label("scans"),
            )
            .where(Scan.created_at >= cutoff)
            .group_by(date_expr)
            .order_by(date_expr)
        )

    rows = await session.execute(stmt)
    points: list[dict] = []
    for row in rows.all():
        if group_by == "target":
            target, date, score, issues, scan_count = row
        else:
            date, score, issues, scan_count = row
            target = None
        points.append(
            {
                "date": str(date),
                "target": target,
                "score": float(score) if score is not None else None,
                "issues": int(issues or 0),
                "scans": int(scan_count or 0),
            }
        )
    return points


async def rules(session: AsyncSession, days: int, limit: int) -> list[dict]:
    cutoff = _cutoff(days)
    previous_cutoff = _cutoff(days * 2)

    current_rows = await session.execute(
        select(
            Issue.rule_id,
            func.max(Issue.title).label("title"),
            func.max(Issue.impact).label("impact"),
            func.max(Issue.principle).label("principle"),
            func.count().label("count"),
            func.coalesce(func.sum(Issue.node_count), 0).label("nodes"),
        )
        .join(Scan, Issue.scan_id == Scan.id)
        .where(Scan.created_at >= cutoff)
        .group_by(Issue.rule_id)
    )
    current = list(current_rows.all())

    previous_rows = await session.execute(
        select(Issue.rule_id, func.count().label("count"))
        .join(Scan, Issue.scan_id == Scan.id)
        .where(Scan.created_at >= previous_cutoff, Scan.created_at < cutoff)
        .group_by(Issue.rule_id)
    )
    previous = {row.rule_id: int(row.count) for row in previous_rows.all()}

    result = []
    for row in current:
        count = int(row.count)
        previous_count = previous.get(row.rule_id, 0)
        if count > previous_count:
            trend = "up"
        elif count < previous_count:
            trend = "down"
        else:
            trend = "flat"
        result.append(
            {
                "rule_id": row.rule_id,
                "title": row.title,
                "count": count,
                "nodes": int(row.nodes or 0),
                "impact": row.impact,
                "principle": row.principle,
                "trend": trend,
            }
        )

    result.sort(key=lambda item: (-item["count"], -item["nodes"]))
    return result[:limit]


async def action_center(session: AsyncSession, limit: int = 6) -> dict:
    """Real database counts and top actionable items across workflows."""
    from sqlalchemy.orm import aliased

    open_statuses = ("pending", "in_progress", "awaiting_evidence")
    pending_count = int(
        await session.scalar(
            select(func.count())
            .select_from(ManualReview)
            .where(ManualReview.status == "pending")
        )
        or 0
    )
    open_count = int(
        await session.scalar(
            select(func.count())
            .select_from(ManualReview)
            .where(ManualReview.status.in_(open_statuses))
        )
        or 0
    )
    open_reviews_rows = (
        await session.scalars(
            select(ManualReview)
            .where(ManualReview.status.in_(open_statuses))
            .order_by(ManualReview.created_at.desc())
            .limit(limit)
        )
    ).all()
    open_reviews = [
        {
            "id": r.id,
            "issue_id": r.issue_id,
            "scan_id": r.scan_id,
            "repair_id": r.repair_id,
            "rule_id": r.rule_id,
            "status": r.status,
            "category": r.category,
            "refusal_reason": r.refusal_reason,
            "created_at": r.created_at,
        }
        for r in open_reviews_rows
    ]

    newer_v = aliased(Verification)
    has_newer_v = (
        select(newer_v.id)
        .where(
            newer_v.repair_id == Verification.repair_id,
            (newer_v.created_at > Verification.created_at)
            | ((newer_v.created_at == Verification.created_at) & (newer_v.id > Verification.id)),
        )
        .exists()
    )
    failed_v_filter = (
        Verification.status.in_(("fail", "partial")),
        ~has_newer_v,
    )
    failed_verifications_count = int(
        await session.scalar(
            select(func.count()).select_from(Verification).where(*failed_v_filter)
        )
        or 0
    )
    failed_v_rows = (
        await session.execute(
            select(Verification, Repair.issue_id, Issue.scan_id)
            .join(Repair, Verification.repair_id == Repair.id)
            .join(Issue, Repair.issue_id == Issue.id)
            .where(*failed_v_filter)
            .order_by(Verification.created_at.desc())
            .limit(limit)
        )
    ).all()
    failed_verifications = [
        {
            "id": v.id,
            "repair_id": v.repair_id,
            "issue_id": issue_id,
            "scan_id": scan_id,
            "rule_id": v.rule_id,
            "status": v.status,
            "new_violations": int(v.new_violations or 0),
            "nodes_resolved": int(v.nodes_resolved or 0),
            "nodes_total": int(v.nodes_total or 0),
            "created_at": v.created_at,
        }
        for v, issue_id, scan_id in failed_v_rows
    ]

    has_any_v = (
        select(Verification.id)
        .where(Verification.repair_id == Repair.id)
        .exists()
    )
    unverified_repairs_count = int(
        await session.scalar(
            select(func.count()).select_from(Repair).where(~has_any_v)
        )
        or 0
    )
    unverified_rows = (
        await session.execute(
            select(Repair, Issue.scan_id, Issue.rule_id)
            .join(Issue, Repair.issue_id == Issue.id)
            .where(~has_any_v)
            .order_by(Repair.created_at.desc())
            .limit(limit)
        )
    ).all()
    unverified_repairs = [
        {
            "id": rep.id,
            "issue_id": rep.issue_id,
            "scan_id": scan_id,
            "rule_id": rule_id,
            "provider": rep.provider,
            "status": rep.status,
            "patch_kind": rep.patch_kind,
            "language": rep.language,
            "created_at": rep.created_at,
        }
        for rep, scan_id, rule_id in unverified_rows
    ]

    pass_v = aliased(Verification)
    pass_rep = aliased(Repair)
    newer_pass_v = aliased(Verification)
    has_passing_verification = (
        select(pass_v.id)
        .join(pass_rep, pass_v.repair_id == pass_rep.id)
        .where(
            pass_rep.issue_id == Issue.id,
            pass_v.status == "pass",
            pass_v.new_violations == 0,
            pass_v.nodes_resolved > 0,
            ~select(newer_pass_v.id)
            .where(
                newer_pass_v.repair_id == pass_v.repair_id,
                (newer_pass_v.created_at > pass_v.created_at)
                | (
                    (newer_pass_v.created_at == pass_v.created_at)
                    & (newer_pass_v.id > pass_v.id)
                ),
            )
            .exists(),
        )
        .exists()
    )
    crit_filter = (
        Issue.impact.in_(("critical", "serious")),
        ~has_passing_verification,
    )
    critical_issues_count = int(
        await session.scalar(
            select(func.count()).select_from(Issue).where(*crit_filter)
        )
        or 0
    )
    crit_rows = (
        await session.execute(
            select(Issue, Scan.target_input, Scan.page_title)
            .join(Scan, Issue.scan_id == Scan.id)
            .where(*crit_filter)
            .order_by(
                case((Issue.impact == "critical", 0), else_=1),
                Issue.created_at.desc(),
            )
            .limit(limit)
        )
    ).all()
    critical_issues = [
        {
            "id": iss.id,
            "scan_id": iss.scan_id,
            "rule_id": iss.rule_id,
            "impact": iss.impact,
            "title": iss.title,
            "node_count": int(iss.node_count or 0),
            "target_input": target_input or "",
            "page_title": page_title,
        }
        for iss, target_input, page_title in crit_rows
    ]

    return {
        "pending_manual_reviews_count": pending_count,
        "open_manual_reviews_count": open_count,
        "failed_verifications_count": failed_verifications_count,
        "unverified_repairs_count": unverified_repairs_count,
        "critical_issues_count": critical_issues_count,
        "pending_manual_reviews": open_reviews,
        "failed_verifications": failed_verifications,
        "unverified_repairs": unverified_repairs,
        "critical_issues": critical_issues,
    }


__all__ = ["action_center", "overview", "rules", "trends"]