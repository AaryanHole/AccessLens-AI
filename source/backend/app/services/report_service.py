"""Reports assembled from stored rows only.

Nothing is rescanned at export time: the JSON report and the printable HTML are
built from the scan, issues, explanations, repairs and verifications that are
already in SQLite. Screenshots are embedded as data URIs so the HTML file prints
to one clean document without a second request.

The wording is deliberately bounded: a repair is tried against a local
reconstruction of the captured page, never the live site, and automated checks do
not prove conformance (architecture F1 and F6).
"""

from __future__ import annotations

import base64
import html
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import APP_NAME, APP_VERSION, Settings
from app.core.errors import AppError, ErrorCode
from app.models import Issue, Repair, ScanPage
from app.models.base import utc_now
from app.repositories import repairs as repair_repo
from app.schemas.common import DISCLAIMER
from app.schemas.report import (
    REPORT_VERSION,
    ReportCoverageRead,
    ReportIssueRead,
    ReportPageRead,
    ReportRead,
    ReportRepairRead,
    ReportSummaryRead,
)
from app.schemas.scan import Viewport
from app.scanner.evidence import safe_path
from app.services import issue_service, scan_service
from app.repositories import scans as scan_repo

AUTOMATED_COVERAGE = (
    "Automated checks cover roughly 30–50% of WCAG 2.1 A/AA failures. Keyboard "
    "traps, focus order, cognitive load and announcements are not automatically "
    "decidable, so this report cannot prove conformance."
)

METHODOLOGY = (
    "The scan captured one page in an isolated browser context and ran the "
    "vendored axe-core bundle against the recorded document. Repairs are tried in "
    "a sandbox that renders a local copy of that captured document with every "
    "non-data request aborted: a pass means the targeted rule reported no "
    "remaining nodes and no new violation appeared in that reconstruction. No "
    "patch was applied to the live site."
)

MAX_EMBED_BYTES = 8 * 1024 * 1024
_IMPACT_ORDER = {"critical": 0, "serious": 1, "moderate": 2, "minor": 3}


async def _load(session: AsyncSession, scan_id: str):  # type: ignore[no-untyped-def]
    scan = await scan_repo.get_scan(session, scan_id)
    if scan is None:
        raise AppError(
            ErrorCode.SCAN_NOT_FOUND,
            "That scan does not exist.",
            status_code=404,
            details={"scan_id": scan_id},
        )

    page = await session.scalar(select(ScanPage).where(ScanPage.scan_id == scan_id))
    rows = (
        await session.scalars(
            select(Issue)
            .where(Issue.scan_id == scan_id)
            .options(
                selectinload(Issue.nodes),
                selectinload(Issue.explanation),
                selectinload(Issue.repairs).selectinload(Repair.verifications),
            )
        )
    ).all()

    issues = sorted(
        rows,
        key=lambda issue: (
            _IMPACT_ORDER.get(issue.impact, 9),
            issue.rule_id,
            issue.created_at,
        ),
    )
    return scan, page, issues


def _report_issue(issue: Issue) -> ReportIssueRead:
    base = issue_service.to_issue_read(issue)
    repairs = [
        ReportRepairRead(
            **repair_repo.to_read(repair).model_dump(),
            verifications=[
                repair_repo.to_verification_read(row)
                for row in sorted(
                    repair.verifications, key=lambda item: item.created_at, reverse=True
                )
            ],
        )
        for repair in sorted(issue.repairs, key=lambda item: item.created_at, reverse=True)
    ]
    return ReportIssueRead(
        **base.model_dump(),
        explanation=(
            issue_service.to_explanation_read(issue.explanation, cached=True)
            if issue.explanation is not None
            else None
        ),
        repairs=repairs,
    )


def _summary(issues: list[ReportIssueRead], scan_total: int) -> ReportSummaryRead:
    repairs = [repair for issue in issues for repair in issue.repairs]
    verifications = [
        verification for repair in repairs for verification in repair.verifications
    ]
    return ReportSummaryRead(
        issues=scan_total,
        rule_count=len(issues),
        repairs=len(repairs),
        verified_repairs=sum(1 for repair in repairs if repair.status == "verified"),
        passed_verifications=sum(1 for row in verifications if row.status == "pass"),
        partial_verifications=sum(1 for row in verifications if row.status == "partial"),
        failed_verifications=sum(1 for row in verifications if row.status == "fail"),
    )


async def build_report(
    session: AsyncSession, settings: Settings, scan_id: str
) -> ReportRead:
    scan, page, issues = await _load(session, scan_id)
    scan_read = scan_service.to_read(scan)
    report_issues = [_report_issue(issue) for issue in issues]

    return ReportRead(
        report_version=REPORT_VERSION,
        generated_at=utc_now(),
        scan=scan_read,
        page=(
            ReportPageRead(
                url=page.url,
                final_url=page.final_url,
                title=page.title,
                http_status=page.http_status,
                screenshot=page.screenshot_path,
                document=page.document_path,
                document_bytes=page.document_bytes,
            )
            if page is not None
            else None
        ),
        coverage=ReportCoverageRead(
            axe_version=scan.axe_version,
            wcag_level=scan.wcag_level,
            ruleset=scan.ruleset,
            viewport=Viewport(**scan_read.viewport.model_dump()),
            automated_coverage=AUTOMATED_COVERAGE,
            methodology=METHODOLOGY,
            disclaimer=DISCLAIMER,
        ),
        issues=report_issues,
        summary=_summary(report_issues, scan.total_issues),
    )


# -- printable HTML -------------------------------------------------------


def _esc(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _data_uri(settings: Settings, scan_id: str, filename: str | None) -> str | None:
    if not filename or not filename.lower().endswith(".png"):
        return None
    try:
        path = safe_path(Path(settings.evidence_dir), scan_id, filename)
    except ValueError:
        return None
    if not path.is_file():
        return None
    try:
        if path.stat().st_size > MAX_EMBED_BYTES:
            return None
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    except OSError:
        return None
    return f"data:image/png;base64,{encoded}"


def _figure(settings: Settings, scan_id: str, filename: str | None, alt: str) -> str:
    uri = _data_uri(settings, scan_id, filename)
    if uri is None:
        return f'<p class="missing">Evidence image not stored: {_esc(filename or "none")}</p>'
    return (
        f'<figure><img src="{uri}" alt="{_esc(alt)}" />'
        f'<figcaption>{_esc(alt)}</figcaption></figure>'
    )


def _issue_html(
    issue: ReportIssueRead, settings: Settings, scan_id: str
) -> str:
    parts: list[str] = []
    parts.append('<article class="issue">')
    parts.append(
        f'<h3><span class="rule">{_esc(issue.rule_id)}</span> '
        f'<span class="impact">{_esc(issue.impact)}</span></h3>'
    )
    parts.append(f"<p>{_esc(issue.title)}</p>")
    meta = [
        f"{issue.node_count} node(s)",
        issue.principle or "unclassified principle",
        "WCAG " + ", ".join(issue.wcag_tags) if issue.wcag_tags else "no WCAG tags",
    ]
    parts.append(f'<p class="meta">{_esc(" · ".join(meta))}</p>')
    if issue.description:
        parts.append(f"<p>{_esc(issue.description)}</p>")
    if issue.help_url:
        parts.append(
            f'<p class="meta">Rule documentation: <a href="{_esc(issue.help_url)}">'
            f"{_esc(issue.help_url)}</a></p>"
        )

    for node in issue.nodes:
        parts.append('<div class="node">')
        parts.append(
            f'<p class="selector"><code>{_esc(", ".join(node.target_selectors) or "selector unavailable")}</code></p>'
        )
        if node.failure_summary:
            parts.append(f'<p class="failure">{_esc(node.failure_summary)}</p>')
        if node.html_snippet:
            parts.append(f"<pre>{_esc(node.html_snippet)}</pre>")
        if node.screenshot_path:
            parts.append(
                _figure(settings, scan_id, node.screenshot_path, f"Evidence for {', '.join(node.target_selectors) or issue.rule_id}")
            )
        parts.append("</div>")

    if issue.explanation is not None:
        explanation = issue.explanation
        parts.append('<div class="explanation">')
        parts.append(
            f'<h4>Plain language ({_esc(explanation.provider)})</h4>'
        )
        for label, value in (
            ("Summary", explanation.summary),
            ("Who is affected", explanation.who_affected),
            ("What happens", explanation.what_happens),
            ("Why it matters", explanation.why_matters),
            ("How to test manually", explanation.manual_test),
        ):
            if value:
                parts.append(f"<p><strong>{_esc(label)}.</strong> {_esc(value)}</p>")
        parts.append("</div>")

    if issue.repairs:
        parts.append('<div class="repairs">')
        parts.append("<h4>Repairs and verification</h4>")
        for repair in issue.repairs:
            parts.append('<div class="repair">')
            parts.append(
                f'<p class="meta">Repair {_esc(repair.id)} · {_esc(repair.patch_kind)} / '
                f"{_esc(repair.language)} · provider {_esc(repair.provider)} · "
                f'status <strong>{_esc(repair.status)}</strong></p>'
            )
            if repair.rationale:
                parts.append(f"<p>{_esc(repair.rationale)}</p>")
            if repair.caveats:
                parts.append(
                    '<ul class="caveats">'
                    + "".join(f"<li>{_esc(item)}</li>" for item in repair.caveats)
                    + "</ul>"
                )
            if repair.diff:
                parts.append(f"<pre>{_esc(repair.diff)}</pre>")

            if not repair.verifications:
                parts.append('<p class="meta">Not verified in the sandbox.</p>')
            for verification in repair.verifications:
                parts.append(
                    f'<p class="verification {_esc(verification.status)}">'
                    f"Verification: <strong>{_esc(verification.status)}</strong> · "
                    f"{verification.violations_before} failing rule(s) before, "
                    f"{verification.violations_after} after · "
                    f"{verification.nodes_resolved} of {verification.nodes_total} node(s) resolved · "
                    f"{verification.new_violations} new violation(s)</p>"
                )
                if verification.notes:
                    parts.append(f"<p>{_esc(verification.notes)}</p>")
                if verification.evidence:
                    if verification.evidence.regressions:
                        parts.append(
                            "<p>New rules: "
                            + _esc(", ".join(item.rule_id for item in verification.evidence.regressions))
                            + "</p>"
                        )
                    if verification.evidence.before or verification.evidence.after:
                        parts.append('<div class="shots">')
                        parts.append(
                            _figure(
                                settings,
                                scan_id,
                                verification.evidence.before,
                                "Before the patch",
                            )
                        )
                        parts.append(
                            _figure(
                                settings,
                                scan_id,
                                verification.evidence.after,
                                "After the patch",
                            )
                        )
                        parts.append("</div>")
            parts.append("</div>")
        parts.append("</div>")

    parts.append("</article>")
    return "".join(parts)


_STYLE = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body { margin: 0; padding: 28px 32px 48px; font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
  color: #14181d; background: #fff; line-height: 1.5; font-size: 14px; }
header.report { border-bottom: 3px solid #14181d; padding-bottom: 16px; margin-bottom: 20px; }
h1 { font-size: 24px; margin: 0 0 4px; }
h2 { font-size: 17px; margin: 28px 0 10px; border-bottom: 1px solid #d8dde3; padding-bottom: 4px; }
h3 { font-size: 14px; margin: 0 0 6px; }
h4 { font-size: 13px; margin: 14px 0 6px; text-transform: uppercase; letter-spacing: .06em; color: #4b5563; }
p { margin: 0 0 8px; }
a { color: #0b4f9c; }
.meta { color: #4b5563; font-size: 12px; }
.lede { color: #333a41; }
.score { display: flex; gap: 18px; align-items: baseline; margin: 12px 0 0; }
.score strong { font-size: 40px; line-height: 1; }
.notice { border: 1px solid #c9d3de; border-left: 4px solid #9a3412; background: #fff7ed;
  padding: 10px 12px; margin: 16px 0; font-size: 12px; }
table { border-collapse: collapse; width: 100%; font-size: 12px; margin: 8px 0 14px; }
th, td { border: 1px solid #d8dde3; padding: 5px 7px; text-align: left; vertical-align: top; }
th { background: #f3f5f8; }
.issue { border: 1px solid #d8dde3; border-radius: 8px; padding: 12px 14px; margin: 0 0 14px; break-inside: avoid; }
.rule { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; }
.impact { text-transform: uppercase; font-size: 10px; letter-spacing: .08em; border: 1px solid #9aa4af;
  border-radius: 999px; padding: 1px 7px; margin-left: 6px; }
.node { border-top: 1px dashed #d8dde3; padding-top: 8px; margin-top: 8px; }
.selector code { font-size: 12px; }
.failure { font-size: 12px; color: #333a41; }
pre { margin: 6px 0; padding: 8px 10px; background: #f5f7f9; border: 1px solid #e1e6eb; border-radius: 6px;
  font-size: 11px; white-space: pre-wrap; word-break: break-word; overflow-wrap: anywhere; }
figure { margin: 8px 0; }
img { max-width: 100%; border: 1px solid #d8dde3; border-radius: 6px; }
figcaption { font-size: 11px; color: #4b5563; margin-top: 2px; }
.shots { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.explanation, .repairs { border-top: 1px solid #e1e6eb; margin-top: 10px; padding-top: 4px; }
.repair { border-left: 3px solid #d8dde3; padding-left: 10px; margin: 8px 0 12px; }
.verification.pass { color: #166534; }
.verification.partial { color: #9a3412; }
.verification.fail, .verification.error { color: #991b1b; }
.missing { color: #991b1b; font-size: 12px; }
footer.report { margin-top: 28px; border-top: 1px solid #d8dde3; padding-top: 10px;
  font-size: 11px; color: #4b5563; }
@page { size: A4; margin: 14mm; }
@media print {
  body { padding: 0; font-size: 11px; }
  .issue { break-inside: avoid; }
  a { color: #14181d; text-decoration: underline; }
  h2 { break-after: avoid; }
}
"""


def _counts_table(report: ReportRead) -> str:
    counts = report.scan.counts
    return (
        "<table><thead><tr><th>Critical</th><th>Serious</th><th>Moderate</th>"
        "<th>Minor</th><th>Total issues</th><th>Rules</th></tr></thead><tbody><tr>"
        f"<td>{counts.critical}</td><td>{counts.serious}</td><td>{counts.moderate}</td>"
        f"<td>{counts.minor}</td><td>{counts.total}</td><td>{report.summary.rule_count}</td>"
        "</tr></tbody></table>"
    )


def _metadata_table(report: ReportRead) -> str:
    rows = [
        ("Target", report.scan.target_input),
        ("Target type", report.scan.target_type),
        ("Final URL", report.scan.final_url or "—"),
        ("Page title", report.scan.page_title or "—"),
        ("Scanned", report.scan.finished_at or report.scan.created_at),
        ("Duration", f"{report.scan.duration_ms or 0} ms"),
        ("WCAG level", report.scan.wcag_level),
        ("Ruleset", report.scan.ruleset),
        ("axe-core", report.scan.axe_version or "unknown"),
        ("Viewport", f"{report.coverage.viewport.width}×{report.coverage.viewport.height}"),
        ("AccessLens", f"{APP_VERSION} (report {report.report_version})"),
        ("Generated", report.generated_at),
    ]
    body = "".join(
        f"<tr><th scope=\"row\">{_esc(label)}</th><td>{_esc(value)}</td></tr>"
        for label, value in rows
    )
    return f"<table><tbody>{body}</tbody></table>"


def render_html(report: ReportRead, settings: Settings) -> str:
    scan_id = report.scan.id
    title = report.scan.page_title or report.scan.target_input
    score = "—" if report.scan.score is None else str(report.scan.score)

    issues_html = "".join(_issue_html(issue, settings, scan_id) for issue in report.issues)
    if not report.issues:
        issues_html = (
            "<p>No violations were recorded for this scan. That is not a statement "
            "that the page is accessible.</p>"
        )

    repair_rows = [
        (
            issue.rule_id,
            repair.id,
            repair.patch_kind,
            repair.status,
            "; ".join(
                f"{row.status}: {row.nodes_resolved}/{row.nodes_total} resolved, "
                f"{row.new_violations} new"
                for row in repair.verifications
            )
            or "not verified",
        )
        for issue in report.issues
        for repair in issue.repairs
    ]
    if repair_rows:
        repairs_html = (
            "<table><thead><tr><th>Rule</th><th>Repair</th><th>Kind</th>"
            "<th>Status</th><th>Verification</th></tr></thead><tbody>"
            + "".join(
                "<tr>"
                + "".join(f"<td>{_esc(cell)}</td>" for cell in row)
                + "</tr>"
                for row in repair_rows
            )
            + "</tbody></table>"
        )
    else:
        repairs_html = "<p>No repair suggestions were stored for this scan.</p>"

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AccessLens report — {_esc(title)}</title>
<style>{_STYLE}</style>
</head>
<body>
<header class="report">
  <p class="meta">AccessLens AI · accessibility report · report {_esc(report.report_version)}</p>
  <h1>{_esc(title)}</h1>
  <p class="lede">{_esc(report.scan.final_url or report.scan.target_input)}</p>
  <div class="score"><strong>{_esc(score)}</strong><span>AccessLens Health Score / 100 (internal indicator)</span></div>
</header>

<div class="notice">
  <p><strong>What this report is.</strong> {_esc(report.coverage.disclaimer)}</p>
  <p><strong>Coverage.</strong> {_esc(report.coverage.automated_coverage)}</p>
  <p><strong>Verification.</strong> {_esc(report.coverage.methodology)}</p>
</div>

<h2>Scan details</h2>
{_metadata_table(report)}
{_counts_table(report)}

<h2>Findings</h2>
{issues_html}

<h2>Repairs and verification</h2>
{repairs_html}

<h2>Method and limitations</h2>
<p>{_esc(report.coverage.methodology)}</p>
<p>{_esc(AUTOMATED_COVERAGE)}</p>
<ul>
  <li>One page is captured per scan; pages behind navigation are not crawled.</li>
  <li>External stylesheets and scripts are not fetched during verification, so a reconstruction can differ from the live page.</li>
  <li>Automated results are not a substitute for manual testing with a keyboard and a screen reader.</li>
</ul>

<footer class="report">
  Generated by {_esc(APP_NAME)} {_esc(APP_VERSION)} from stored scan data on {_esc(report.generated_at)}.
  Scan {_esc(report.scan.id)} · axe-core {_esc(report.scan.axe_version or "unknown")}.
</footer>
</body>
</html>
"""


__all__ = [
    "AUTOMATED_COVERAGE",
    "METHODOLOGY",
    "build_report",
    "render_html",
]
