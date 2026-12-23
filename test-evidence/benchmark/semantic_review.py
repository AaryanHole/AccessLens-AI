#!/usr/bin/env python3
"""Blinded human semantic review workflow for Phase 4B / Phase 5A.

This tool creates a blinded review packet from generated repair patches and
scores completed human reviews only when real review files are supplied. It
never fabricates reviews. Automated semantic heuristics are kept separate from
human judgements.

Phase 5A adds:
- blinded fixture file names (no dataset or pipeline path in the packet);
- strict two-reviewer validation (two distinct reviewer IDs, one row per item
  and reviewer, no extra reviewers);
- Cohen's kappa and agreement metrics on paired items;
- separate disagreement and adjudication reporting with validation;
- deterministic JSON and Markdown human-review reports with input hashes.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REVIEW_DIR = PROJECT_ROOT / "benchmark" / "human_semantic_review"
PACKET_PATH = REVIEW_DIR / "blinded_packet.json"
KEY_PATH = REVIEW_DIR / "blinded_packet_key.json"
FORM_PATH = REVIEW_DIR / "review_form.csv"
ADJUDICATION_PATH = REVIEW_DIR / "adjudication_sheet.csv"
#: Legacy Phase 4B summary path. Kept unchanged by Phase 5A to preserve reports.
LEGACY_STATUS_PATH = PROJECT_ROOT / "benchmark" / "reports" / "human-semantic-review-status.json"
REPORT_PATH = PROJECT_ROOT / "benchmark" / "reports" / "phase5a-human-semantic-review-report.json"
REPORT_MD_PATH = PROJECT_ROOT / "benchmark" / "reports" / "phase5a-human-semantic-review-report.md"
DEFAULT_REPORTS = (
    PROJECT_ROOT / "benchmark" / "reports" / "phase4-comparison.json",
    PROJECT_ROOT / "benchmark" / "reports" / "phase4-independent-comparison.json",
)

REPORT_VERSION = "phase5a-human-semantic-review-report-v1"
DIMENSIONS = (
    "usefulness",
    "accessible_name_quality",
    "preservation",
    "aria_correctness",
    "regression_risk",
)
DIMENSION_VALUES = {
    "usefulness": ("pass", "fail", "needs_changes"),
    "accessible_name_quality": ("pass", "fail", "needs_changes", "not_applicable"),
    "preservation": ("pass", "fail", "unsure"),
    "aria_correctness": ("pass", "fail", "needs_changes", "not_applicable"),
    "regression_risk": ("none", "low", "high", "unsure"),
}
DECISION_VALUES = ("accept", "reject", "needs_changes")
FORM_COLUMNS = [
    "item_id",
    "reviewer_id",
    *DIMENSIONS,
    "overall_decision",
    "comments",
]
ADJUDICATION_COLUMNS = [
    "item_id",
    "reviewer_a_decision",
    "reviewer_b_decision",
    "agreement",
    "final_decision",
    "rationale",
    "adjudicator_id",
]
REVIEW_NOTE = (
    "No human semantic validation is claimed until at least two independent reviewers complete every item "
    "and all disagreements are adjudicated. Automated semantic heuristics are stored separately and are not "
    "human judgements."
)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _blinded_fixture_name(value: Any) -> str | None:
    """Remove dataset directories so the packet does not show pipeline or report paths."""
    if not value:
        return None
    text = str(value).replace("\\", "/").rstrip("/")
    if not text:
        return None
    return text.rsplit("/", 1)[-1]


def _relative_posix(path: Path) -> str:
    try:
        return path.resolve().relative_to(PROJECT_ROOT.resolve()).as_posix()
    except ValueError:
        return path.name


def _extract_element_snippet(html: str, node_id: str) -> str:
    """Extract a small element snippet from fixture HTML by id (standard library only)."""
    if not html or not node_id:
        return ""
    if node_id == "html":
        match = re.search(r"<html\b[^>]*>", html, re.IGNORECASE | re.DOTALL)
        return match.group(0) if match else ""
    pattern = (
        r"(<[a-z][^>]*\bid=[\"']"
        + re.escape(node_id)
        + r"[\"'][^>]*>.*?</[a-z]+>|<[a-z][^>]*\bid=[\"']"
        + re.escape(node_id)
        + r"[\"'][^>]*/>)"
    )
    match = re.search(pattern, html, re.DOTALL | re.IGNORECASE)
    return match.group(1) if match else ""


def _load_report_case_context(report: dict[str, Any]) -> dict[str, dict[str, str]]:
    """Load fixture file names and HTML for a report's dataset to enrich old specs."""
    context: dict[str, dict[str, str]] = {}
    dataset_ref = report.get("dataset")
    if not dataset_ref:
        return context
    dataset_path = PROJECT_ROOT / str(dataset_ref)
    if not dataset_path.is_file():
        return context
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    fixtures_dir = (report.get("fixture_independence") or {}).get("fixtures_dir") or dataset.get("fixtures_dir")
    fixtures_base: Path | None = None
    if fixtures_dir:
        candidates = [PROJECT_ROOT / "benchmark" / str(fixtures_dir), PROJECT_ROOT / str(fixtures_dir)]
        for candidate in candidates:
            if candidate.is_dir():
                fixtures_base = candidate
                break
    for case in dataset.get("cases") or []:
        case_id = str(case.get("id") or case.get("case_id") or "")
        file_name = str(case.get("file") or "")
        html = ""
        if fixtures_base is not None and file_name:
            fixture_path = fixtures_base / file_name
            if fixture_path.is_file():
                html = fixture_path.read_text(encoding="utf-8")
        context[case_id] = {"fixture_file": file_name, "html": html}
    return context


def build_blinded_packet(report_paths: list[Path]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build a pipeline-blinded packet and a coordinator key from comparison reports."""
    items: list[dict[str, Any]] = []
    key: dict[str, Any] = {}
    seen: dict[tuple[str, str, str, str], str] = {}
    for report_path in report_paths:
        if not report_path.is_file():
            continue
        report = json.loads(report_path.read_text(encoding="utf-8"))
        case_context = _load_report_case_context(report)
        for spec in report.get("specs") or []:
            for pipeline, entry in (spec.get("pipelines") or {}).items():
                if not entry.get("generated") or not entry.get("code_after"):
                    continue
                patch_hash = str(entry.get("patch_hash") or _sha256_text(str(entry["code_after"])))
                dedupe = (
                    str(spec.get("case_id")),
                    str(spec.get("rule_id")),
                    str(spec.get("node")),
                    patch_hash,
                )
                if dedupe in seen:
                    item_id = seen[dedupe]
                    key[item_id]["sources"].append({"report": report_path.name, "pipeline": pipeline})
                    continue
                item_id = f"HSR-{len(items) + 1:03d}"
                seen[dedupe] = item_id
                case_id = str(spec.get("case_id") or "")
                context_entry = case_context.get(case_id) or {}
                fixture_file = _blinded_fixture_name(spec.get("fixture_file")) or _blinded_fixture_name(
                    context_entry.get("fixture_file")
                )
                before_snippet = spec.get("before_snippet") or _extract_element_snippet(
                    context_entry.get("html") or "", str(spec.get("node") or "")
                )
                items.append(
                    {
                        "item_id": item_id,
                        "rule_id": spec.get("rule_id"),
                        "node": spec.get("node"),
                        "case_id": spec.get("case_id"),
                        "fixture_file": fixture_file,
                        "before_snippet": before_snippet,
                        "patch_kind": entry.get("patch_kind"),
                        "patch_code": entry.get("code_after"),
                        "rationale": entry.get("rationale"),
                    }
                )
                key[item_id] = {
                    "case_id": spec.get("case_id"),
                    "rule_id": spec.get("rule_id"),
                    "node": spec.get("node"),
                    "patch_hash": patch_hash,
                    "sources": [{"report": report_path.name, "pipeline": pipeline}],
                }
    return (
        {
            "packet_version": 1,
            "description": "Blinded human semantic review packet. Pipeline identity is removed.",
            "dimensions": list(DIMENSIONS),
            "items": items,
        },
        {"packet_version": 1, "items": key},
    )


def write_packet_files(
    packet: dict[str, Any],
    key: dict[str, Any],
    *,
    packet_path: Path = PACKET_PATH,
    key_path: Path = KEY_PATH,
    form_path: Path = FORM_PATH,
    adjudication_path: Path = ADJUDICATION_PATH,
) -> None:
    packet_path.parent.mkdir(parents=True, exist_ok=True)
    packet_path.write_text(json.dumps(packet, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    key_path.write_text(json.dumps(key, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    with form_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FORM_COLUMNS)
        writer.writeheader()
        for item in packet["items"]:
            writer.writerow(
                {
                    "item_id": item["item_id"],
                    "reviewer_id": "",
                    **{dim: "" for dim in DIMENSIONS},
                    "overall_decision": "",
                    "comments": "",
                }
            )
    with adjudication_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=ADJUDICATION_COLUMNS)
        writer.writeheader()


def load_review_file(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    return rows


def load_adjudication_file(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    return rows


def score_reviews(
    packet: dict[str, Any],
    review_rows: list[dict[str, str]],
    adjudication_rows: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Score real completed review rows. Rejects empty, duplicate or malformed rows.

    Two independent reviewers are required for a complete result: exactly two
    distinct reviewer IDs, one valid row per reviewer per item. Adjudication is
    validated and reported separately from the raw disagreements.
    """
    item_list = [str(item["item_id"]) for item in packet.get("items", [])]
    items = set(item_list)
    completed = 0
    errors: list[str] = []
    by_item: dict[str, list[dict[str, str]]] = {}
    seen_pairs: set[tuple[str, str]] = set()
    reviewer_ids: set[str] = set()

    for index, row in enumerate(review_rows):
        item_id = (str(row.get("item_id") or "")).strip()
        reviewer = (str(row.get("reviewer_id") or "")).strip()
        row_has_content = any(str(value or "").strip() for value in row.values())
        if not item_id:
            if row_has_content:
                errors.append(f"review row {index + 1}: missing item_id")
            continue
        if item_id not in items:
            errors.append(f"review row {index + 1}: unknown item_id {item_id}")
            continue
        if not reviewer:
            errors.append(f"{item_id}: missing reviewer_id")
            continue
        values = {dim: (str(row.get(dim) or "")).strip() for dim in DIMENSIONS}
        decision = (str(row.get("overall_decision") or "")).strip()
        if not all(values.values()) or not decision:
            errors.append(f"{item_id}: incomplete review row for reviewer {reviewer}")
            continue
        bad = [f"{dim}={values[dim]}" for dim in DIMENSIONS if values[dim] not in DIMENSION_VALUES[dim]]
        if decision not in DECISION_VALUES:
            bad.append(f"overall_decision={decision}")
        if bad:
            errors.append(f"{item_id}: invalid values for reviewer {reviewer}: {', '.join(bad)}")
            continue
        pair = (item_id, reviewer)
        if pair in seen_pairs:
            errors.append(f"{item_id}: duplicate review row for reviewer {reviewer}")
            continue
        seen_pairs.add(pair)
        reviewer_ids.add(reviewer)
        completed += 1
        by_item.setdefault(item_id, []).append(
            {**values, "overall_decision": decision, "reviewer_id": reviewer}
        )

    reviewers = sorted(reviewer_ids)
    if len(reviewers) > 2:
        errors.append(f"expected two independent reviewers; found {len(reviewers)}: {', '.join(reviewers)}")

    paired_items: dict[str, list[dict[str, str]]] = {}
    if len(reviewers) <= 2:
        for item_id, rows in by_item.items():
            if len(rows) > 2:
                errors.append(f"{item_id}: expected two reviewers; found {len(rows)} rows")
            elif len(rows) == 2:
                paired_items[item_id] = sorted(rows, key=lambda row: row["reviewer_id"])

    agreements = 0
    total_pairs = 0
    dimension_agreement: dict[str, int] = {dim: 0 for dim in DIMENSIONS}
    overall_disagreements: list[dict[str, Any]] = []
    dimension_disagreements: list[dict[str, Any]] = []
    item_disagreements: list[dict[str, Any]] = []

    for item_id, rows in sorted(paired_items.items()):
        a, b = rows[0], rows[1]
        total_pairs += 1
        same_decision = a["overall_decision"] == b["overall_decision"]
        if same_decision:
            agreements += 1
        differing_dimensions: list[dict[str, Any]] = []
        for dim in DIMENSIONS:
            if a[dim] == b[dim]:
                dimension_agreement[dim] += 1
            else:
                diff = {
                    "dimension": dim,
                    "reviewer_a": a[dim],
                    "reviewer_b": b[dim],
                }
                differing_dimensions.append(diff)
                dimension_disagreements.append({"item_id": item_id, **diff})
        if not same_decision:
            overall_disagreements.append(
                {
                    "item_id": item_id,
                    "reviewer_a": {"reviewer": a["reviewer_id"], "decision": a["overall_decision"]},
                    "reviewer_b": {"reviewer": b["reviewer_id"], "decision": b["overall_decision"]},
                }
            )
        if (not same_decision) or differing_dimensions:
            item_disagreements.append(
                {
                    "item_id": item_id,
                    "reviewer_a": {"reviewer": a["reviewer_id"], "decision": a["overall_decision"]},
                    "reviewer_b": {"reviewer": b["reviewer_id"], "decision": b["overall_decision"]},
                    "differing_dimensions": differing_dimensions,
                }
            )

    # Cohen's kappa on binary accept vs not-accept for paired items.
    kappa: float | None = None
    kappa_note = "Not computed: no paired reviews."
    if paired_items:
        labels = []
        for rows in paired_items.values():
            a = rows[0]["overall_decision"] == "accept"
            b = rows[1]["overall_decision"] == "accept"
            labels.append((a, b))
        n = len(labels)
        p_o = sum(1 for a, b in labels if a == b) / n
        p_a_yes = sum(1 for a, _ in labels if a) / n
        p_b_yes = sum(1 for _, b in labels if b) / n
        p_e = p_a_yes * p_b_yes + (1 - p_a_yes) * (1 - p_b_yes)
        if math.isclose(p_e, 1.0):
            kappa_note = "Undefined: both reviewers used the same binary accept/not-accept value on every paired item."
        else:
            kappa = (p_o - p_e) / (1 - p_e)
            kappa_note = "Cohen's kappa on accept vs not-accept for paired items."

    disagreement_by_id = {entry["item_id"]: entry for entry in item_disagreements}
    adjudications: list[dict[str, Any]] = []
    seen_adjudicated: set[str] = set()
    if adjudication_rows:
        for index, row in enumerate(adjudication_rows):
            item_id = (str(row.get("item_id") or "")).strip()
            row_has_content = any(str(value or "").strip() for value in row.values())
            if not item_id:
                if row_has_content:
                    errors.append(f"adjudication row {index + 1}: missing item_id")
                continue
            if item_id not in items:
                errors.append(f"adjudication row {index + 1}: unknown item_id {item_id}")
                continue
            if item_id not in disagreement_by_id:
                errors.append(f"adjudication for {item_id}: no recorded disagreement")
                continue
            if item_id in seen_adjudicated:
                errors.append(f"adjudication for {item_id}: duplicate adjudication row")
                continue
            final_decision = (str(row.get("final_decision") or "")).strip()
            rationale = (str(row.get("rationale") or "")).strip()
            adjudicator = (str(row.get("adjudicator_id") or "")).strip()
            bad = []
            if final_decision not in DECISION_VALUES:
                bad.append(f"final_decision={final_decision or 'missing'}")
            if not rationale:
                bad.append("rationale missing")
            if not adjudicator:
                bad.append("adjudicator_id missing")
            entry = disagreement_by_id[item_id]
            reviewer_a = (str(row.get("reviewer_a_decision") or "")).strip()
            reviewer_b = (str(row.get("reviewer_b_decision") or "")).strip()
            if reviewer_a and reviewer_a != entry["reviewer_a"]["decision"]:
                bad.append("reviewer_a_decision does not match review rows")
            if reviewer_b and reviewer_b != entry["reviewer_b"]["decision"]:
                bad.append("reviewer_b_decision does not match review rows")
            if bad:
                errors.append(f"adjudication for {item_id}: {', '.join(bad)}")
                continue
            seen_adjudicated.add(item_id)
            adjudications.append(
                {
                    "item_id": item_id,
                    "reviewer_a_decision": entry["reviewer_a"]["decision"],
                    "reviewer_b_decision": entry["reviewer_b"]["decision"],
                    "agreement": "no",
                    "final_decision": final_decision,
                    "rationale": rationale,
                    "adjudicator_id": adjudicator,
                }
            )

    disagreement_ids = set(disagreement_by_id)
    unadjudicated = sorted(disagreement_ids - seen_adjudicated)
    if not disagreement_ids:
        adjudication_status = "none_required"
    elif unadjudicated:
        adjudication_status = "pending"
    else:
        adjudication_status = "complete"

    if completed == 0:
        status = "incomplete_reviews" if errors else "pending_no_completed_reviews"
    elif errors:
        status = "invalid_reviews"
    elif len(reviewers) == 2 and len(paired_items) == len(items):
        if disagreement_ids:
            status = "complete_adjudicated" if not unadjudicated else "complete_reviews_pending_adjudication"
        else:
            status = "complete_paired_reviews"
    else:
        status = "incomplete_reviews"

    return {
        "status": status,
        "packet_items": len(items),
        "completed_review_rows": completed,
        "reviewers": reviewers,
        "reviewer_count": len(reviewers),
        "paired_items": len(paired_items),
        "items_missing_second_review": sorted(items - set(paired_items)),
        "overall_agreement": {
            "agree": agreements,
            "total": total_pairs,
            "rate": agreements / total_pairs if total_pairs else None,
        },
        "cohens_kappa_accept_vs_not_accept": kappa,
        "cohens_kappa_note": kappa_note,
        "dimension_agreement": {
            dim: {
                "agree": dimension_agreement[dim],
                "total": total_pairs,
                "rate": dimension_agreement[dim] / total_pairs if total_pairs else None,
            }
            for dim in DIMENSIONS
        },
        "overall_decision_disagreements": overall_disagreements,
        "dimension_disagreements": dimension_disagreements,
        "disagreements_requiring_adjudication": item_disagreements,
        "adjudications": sorted(adjudications, key=lambda entry: entry["item_id"]),
        "unadjudicated_disagreements": unadjudicated,
        "adjudication_status": adjudication_status,
        "validation_errors": errors,
        "note": REVIEW_NOTE,
    }


def build_human_review_report(
    packet: dict[str, Any],
    scoring: dict[str, Any],
    *,
    packet_path: Path | None = None,
    review_files: list[dict[str, Any]] | None = None,
    adjudication_file: dict[str, Any] | None = None,
    packet_built_from: list[str] | None = None,
) -> dict[str, Any]:
    """Build a deterministic report from the packet, scoring and input hashes."""
    canonical_packet = json.dumps(packet, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    packet_meta: dict[str, Any] = {
        "items": len(packet.get("items", [])),
        "canonical_sha256": _sha256_text(canonical_packet),
        "file": _relative_posix(packet_path) if packet_path and packet_path.is_file() else None,
        "file_sha256": sha256_file(packet_path) if packet_path and packet_path.is_file() else None,
    }
    if packet_built_from is not None:
        packet_meta["built_from"] = list(packet_built_from)
    human_complete = scoring["status"] in {"complete_paired_reviews", "complete_adjudicated"}
    report: dict[str, Any] = {
        "report_version": REPORT_VERSION,
        "status": scoring["status"],
        "human_validation_complete": human_complete,
        "human_validation_note": (
            "Two independent reviewers completed every packet item and disagreements were adjudicated."
            if human_complete
            else REVIEW_NOTE
        ),
        "automated_semantics_included": False,
        "packet": packet_meta,
        "review_inputs": {
            "reviewer_files": review_files or [],
            "adjudication_file": adjudication_file or None,
        },
        "reviewers": scoring["reviewers"],
        "reviewer_count": scoring["reviewer_count"],
        "packet_items": scoring["packet_items"],
        "completed_review_rows": scoring["completed_review_rows"],
        "paired_items": scoring["paired_items"],
        "items_missing_second_review": scoring["items_missing_second_review"],
        "overall_agreement": scoring["overall_agreement"],
        "cohens_kappa_accept_vs_not_accept": scoring["cohens_kappa_accept_vs_not_accept"],
        "cohens_kappa_note": scoring["cohens_kappa_note"],
        "dimension_agreement": scoring["dimension_agreement"],
        "overall_decision_disagreements": scoring["overall_decision_disagreements"],
        "dimension_disagreements": scoring["dimension_disagreements"],
        "disagreements_requiring_adjudication": scoring["disagreements_requiring_adjudication"],
        "adjudications": scoring["adjudications"],
        "unadjudicated_disagreements": scoring["unadjudicated_disagreements"],
        "adjudication_status": scoring["adjudication_status"],
        "validation_errors": scoring["validation_errors"],
        "reproducibility": (
            "This report is a deterministic function of the blinded packet, supplied review CSV files, "
            "optional adjudication CSV and their SHA-256 hashes. No timestamp is included."
        ),
    }
    return report


def _fmt_rate(value: Any) -> str:
    if value is None:
        return "n/a"
    return f"{float(value):.3f}"


def _fmt_kappa(value: Any) -> str:
    if value is None:
        return "n/a"
    return f"{float(value):.3f}"


def render_human_review_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Phase 5A human semantic review report",
        "",
        f"- Status: `{report['status']}`",
        f"- Human validation complete: {'yes' if report['human_validation_complete'] else 'no'}",
        f"- Packet items: {report['packet_items']}",
        f"- Completed review rows: {report['completed_review_rows']}",
        f"- Paired items: {report['paired_items']}",
        f"- Reviewers: {', '.join(report['reviewers']) if report['reviewers'] else 'none'}",
        f"- Automated semantic heuristics included: {'yes' if report['automated_semantics_included'] else 'no'}",
        "",
        report["human_validation_note"],
        "",
        "## Input hashes",
        "",
        f"- Packet canonical SHA-256: `{report['packet']['canonical_sha256']}`",
        f"- Packet file: `{report['packet']['file'] or 'n/a'}` (SHA-256 `{report['packet']['file_sha256'] or 'n/a'}`)",
    ]
    if report["packet"].get("built_from"):
        lines.append(f"- Packet built from: {', '.join(report['packet']['built_from'])}")
    if report["review_inputs"]["reviewer_files"]:
        for item in report["review_inputs"]["reviewer_files"]:
            lines.append(
                f"- Reviewer file `{item.get('file')}`: rows {item.get('rows')}, SHA-256 `{item.get('sha256')}`"
            )
    else:
        lines.append("- Reviewer files: none")
    adj = report["review_inputs"]["adjudication_file"]
    if adj:
        lines.append(f"- Adjudication file `{adj.get('file')}`: rows {adj.get('rows')}, SHA-256 `{adj.get('sha256')}`")
    else:
        lines.append("- Adjudication file: none")
    lines += [
        "",
        "## Agreement",
        "",
        "| Scope | Agree | Total | Rate |",
        "|---|---:|---:|---:|",
        f"| Overall decision | {report['overall_agreement']['agree']} | {report['overall_agreement']['total']} | {_fmt_rate(report['overall_agreement']['rate'])} |",
    ]
    for dim in DIMENSIONS:
        entry = report["dimension_agreement"][dim]
        lines.append(f"| `{dim}` | {entry['agree']} | {entry['total']} | {_fmt_rate(entry['rate'])} |")
    lines += [
        "",
        f"- Cohen's kappa (accept vs not-accept): {_fmt_kappa(report['cohens_kappa_accept_vs_not_accept'])}",
        f"- Kappa note: {report['cohens_kappa_note']}",
        "",
        "## Disagreements",
        "",
    ]
    disagreements = report["disagreements_requiring_adjudication"]
    if not disagreements:
        lines.append("No disagreements recorded.")
    else:
        lines += [
            "| Item | Reviewer A | Decision A | Reviewer B | Decision B | Differing dimensions |",
            "|---|---|---|---|---|---|",
        ]
        for entry in disagreements:
            dims = ", ".join(diff["dimension"] for diff in entry["differing_dimensions"]) or "none"
            lines.append(
                f"| `{entry['item_id']}` | {entry['reviewer_a']['reviewer']} | {entry['reviewer_a']['decision']} | "
                f"{entry['reviewer_b']['reviewer']} | {entry['reviewer_b']['decision']} | {dims} |"
            )
        lines.append("")
        lines.append(
            f"- Overall decision disagreements: {len(report['overall_decision_disagreements'])}; "
            f"dimension disagreements: {len(report['dimension_disagreements'])}."
        )
    lines += [
        "",
        "## Adjudication",
        "",
        f"- Adjudication status: `{report['adjudication_status']}`",
        f"- Unadjudicated disagreements: {', '.join(report['unadjudicated_disagreements']) if report['unadjudicated_disagreements'] else 'none'}",
    ]
    if report["adjudications"]:
        lines += [
            "",
            "| Item | Final decision | Rationale | Adjudicator |",
            "|---|---|---|---|",
        ]
        for entry in report["adjudications"]:
            lines.append(
                f"| `{entry['item_id']}` | {entry['final_decision']} | {entry['rationale']} | {entry['adjudicator_id']} |"
            )
    lines += [
        "",
        "## Validation errors",
        "",
    ]
    if report["validation_errors"]:
        for error in report["validation_errors"]:
            lines.append(f"- {error}")
    else:
        lines.append("None.")
    lines += [
        "",
        "## Reproducibility and limits",
        "",
        f"- {report['reproducibility']}",
        "- Human judgements are separate from automated semantic heuristics and rule verification.",
        "- No completed reviews are invented or filled in by this workflow.",
        "",
    ]
    return "\n".join(lines)


def write_human_review_report(
    report: dict[str, Any],
    *,
    report_path: Path = REPORT_PATH,
    markdown_path: Path = REPORT_MD_PATH,
) -> None:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    markdown_path.write_text(render_human_review_markdown(report), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build or score the Phase 4B / Phase 5A blinded human semantic review")
    parser.add_argument("--build", action="store_true", help="build the blinded packet, blank forms and pending report")
    parser.add_argument(
        "--score",
        nargs=2,
        metavar=("REVIEWER_A_CSV", "REVIEWER_B_CSV"),
        default=None,
        help="two completed review CSV files from two independent reviewers",
    )
    parser.add_argument("--adjudication", default=None, help="optional completed adjudication CSV")
    parser.add_argument("--packet", default=str(PACKET_PATH))
    parser.add_argument("--report", default=str(REPORT_PATH))
    parser.add_argument("--markdown", default=str(REPORT_MD_PATH))
    args = parser.parse_args()

    packet_path = Path(args.packet)
    report_path = Path(args.report)
    markdown_path = Path(args.markdown)
    if args.build:
        packet, key = build_blinded_packet(list(DEFAULT_REPORTS))
        write_packet_files(packet, key, packet_path=packet_path)
        scoring = score_reviews(packet, [])
        built_from = [_relative_posix(path) for path in DEFAULT_REPORTS if path.is_file()]
        report = build_human_review_report(
            packet,
            scoring,
            packet_path=packet_path,
            packet_built_from=built_from,
        )
        write_human_review_report(report, report_path=report_path, markdown_path=markdown_path)
        print(f"packet: {packet_path} ({len(packet['items'])} items)")
        print(f"report: {report_path} ({report['status']})")
        print(f"markdown: {markdown_path}")
        return 0
    if args.score:
        if not packet_path.is_file():
            raise SystemExit("No blinded packet found. Run --build first.")
        packet = json.loads(packet_path.read_text(encoding="utf-8"))
        review_paths = [Path(path) for path in args.score]
        if review_paths[0].resolve() == review_paths[1].resolve():
            raise SystemExit("Review CSV files must be two separate files from independent reviewers.")
        rows: list[dict[str, str]] = []
        review_files: list[dict[str, Any]] = []
        for path in review_paths:
            if not path.is_file():
                raise SystemExit(f"Review file not found: {path}")
            file_rows = load_review_file(path)
            rows.extend(file_rows)
            review_files.append(
                {
                    "file": path.name,
                    "sha256": sha256_file(path),
                    "rows": len(file_rows),
                }
            )
        adjudication_rows = None
        adjudication_file = None
        if args.adjudication:
            adj_path = Path(args.adjudication)
            if not adj_path.is_file():
                raise SystemExit(f"Adjudication file not found: {adj_path}")
            adjudication_rows = load_adjudication_file(adj_path)
            adjudication_file = {
                "file": adj_path.name,
                "sha256": sha256_file(adj_path),
                "rows": len(adjudication_rows),
            }
        scoring = score_reviews(packet, rows, adjudication_rows=adjudication_rows)
        report = build_human_review_report(
            packet,
            scoring,
            packet_path=packet_path,
            review_files=review_files,
            adjudication_file=adjudication_file,
        )
        write_human_review_report(report, report_path=report_path, markdown_path=markdown_path)
        print(
            f"status: {scoring['status']}; completed rows: {scoring['completed_review_rows']}; "
            f"paired items: {scoring['paired_items']}; kappa: {scoring['cohens_kappa_accept_vs_not_accept']}"
        )
        print(f"report: {report_path}")
        print(f"markdown: {markdown_path}")
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
