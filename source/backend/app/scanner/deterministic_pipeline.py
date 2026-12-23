"""Shared live-scan integration for the complementary deterministic checks.

Both the API scan runner and the benchmark runner call
``collect_deterministic_scan``. The function runs the checks against the rendered
page where available, records uncertainty when computed styles cannot be read,
and deduplicates deterministic findings against the equivalent axe rule identity
for the same element.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.scanner.deterministic import (
    ARIA_REFERENCE_ATTRS,
    DETERMINISTIC_SOURCE,
    Finding,
    FindingCluster,
    _collect_aria_references,
    _collect_ids,
    find_aria_reference_target_missing,
    find_focusable_inside_hidden,
    focusable_inside_hidden_to_findings,
    aria_reference_target_missing_to_findings,
    parse_dom_tree,
    triage_findings,
)
from app.scanner.deterministic_rendered import (
    find_focusable_inside_hidden_rendered,
    rendered_visibility_map,
    resolve_selectors_to_ids,
)
from app.scanner.normalizer import IssueDraft, NodeDraft
from app.scanner.rules_meta import principle_for
from app.scanner.url_guard import fingerprint_for

DETERMINISTIC_RULES = ("focusable-inside-hidden", "aria-reference-target-exists")

RULE_TITLES = {
    "focusable-inside-hidden": "Focusable element inside hidden content",
    "aria-reference-target-exists": "ARIA reference points to a missing target",
}

SCORED_RULE_TITLES = {
    "aria-hidden-focus": "ARIA hidden element must not be focusable or contain focusable elements",
    "aria-valid-attr-value": "ARIA attributes must conform to valid values",
}

RULE_DESCRIPTIONS = {
    "focusable-inside-hidden": (
        "A focusable element is inside an ancestor that is hidden from the "
        "accessibility tree or from keyboard focus (WCAG 4.1.2)."
    ),
    "aria-reference-target-exists": (
        "An ARIA relationship attribute references an ID that does not resolve "
        "to a rendered element (WCAG 4.1.2)."
    ),
}

#: Deterministic rule + evidence identity that axe already reports as a rule.
#: When axe reports the equivalent rule on the same element, the deterministic
#: finding is folded into a duplicate relationship instead of emitted twice.
def equivalent_axe_rules(rule_id: str, dom_evidence: dict[str, Any]) -> set[str]:
    if rule_id == "focusable-inside-hidden":
        if dom_evidence.get("hiding_mechanism") == "aria-hidden-true":
            return {"aria-hidden-focus"}
        return set()
    if rule_id == "aria-reference-target-exists":
        if dom_evidence.get("missing_target_id") and not dom_evidence.get("target_id_is_empty"):
            return {"aria-valid-attr-value"}
        return set()
    return set()


def id_from_selector(selector: str | None) -> str:
    if not selector:
        return ""
    text = selector.strip()
    if text.startswith("#"):
        raw = text[1:]
        cut = len(raw)
        for index, char in enumerate(raw):
            if char in " >+~,.:[":
                cut = index
                break
        return raw[:cut].replace("\\", "")
    return ""


def _selector_for_finding(finding: Finding) -> str:
    evidence = finding.dom_evidence
    selector = evidence.get("selector")
    if isinstance(selector, str) and selector.strip():
        return selector.strip()
    element_id = evidence.get("target_id") or evidence.get("referencing_id")
    if isinstance(element_id, str) and element_id.strip():
        return f"#{element_id.strip()}"
    return ""


def _target_key(finding: Finding) -> str:
    evidence = finding.dom_evidence
    for field in ("target_id", "referencing_id"):
        value = evidence.get(field)
        if isinstance(value, str) and value.strip():
            return value.strip()
    selector = evidence.get("selector")
    if isinstance(selector, str) and selector.strip():
        return id_from_selector(selector) or selector.strip()
    return finding.node_key or ""


def finding_summary(finding: Finding) -> str:
    parts = [item for item in finding.supporting_observations if item]
    if finding.uncertainty:
        parts.append(f"Uncertainty: {finding.uncertainty}")
    return " ".join(parts).strip()


def serialize_finding(finding: Finding, *, case_id: str | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "rule_id": finding.rule_id,
        "scored_rule_id": finding.scored_rule_id,
        "source": finding.source,
        "node_key": finding.node_key,
        "selector": _selector_for_finding(finding),
        "dom_evidence": finding.dom_evidence,
        "wcag_criterion": finding.wcag_criterion,
        "supporting_observations": list(finding.supporting_observations),
        "confidence": finding.confidence,
        "uncertainty": finding.uncertainty,
        "duplicate_of": list(finding.duplicate_of),
        "manual_review_required": finding.manual_review_required,
        "severity_tier": finding.severity_tier,
        "confirmed_failure": finding.confirmed_failure,
        "evidence_key": finding.evidence_key,
    }
    if case_id is not None:
        payload["case_id"] = case_id
    return payload


def finding_to_benchmark_finding(finding: Finding) -> dict[str, Any]:
    """Convert one Finding into the runner's detection finding shape."""
    selector = _selector_for_finding(finding)
    node_key = _target_key(finding)
    kind = "manual_review" if finding.manual_review_required else "violation"
    target = [selector] if selector else []
    return {
        "rule_id": finding.scored_rule_id or finding.rule_id,
        "deterministic_rule_id": finding.rule_id,
        "node_id": node_key or None,
        "node": node_key or selector or None,
        "kind": kind,
        "selector": selector,
        "target": target,
        "help": RULE_TITLES.get(finding.rule_id, finding.rule_id),
        "failure_summary": finding_summary(finding),
        "source": finding.source,
        "confidence": finding.confidence,
        "uncertainty": finding.uncertainty,
        "manual_review_required": finding.manual_review_required,
        "duplicate_of": list(finding.duplicate_of),
        "wcag_criterion": finding.wcag_criterion,
        "dom_evidence": finding.dom_evidence,
        "supporting_observations": list(finding.supporting_observations),
    }


def _axe_keys_from_findings(
    axe_findings: list[dict[str, Any]],
    resolved_ids: dict[str, str | None] | None = None,
) -> set[tuple[str, str]]:
    resolved_ids = resolved_ids or {}
    keys: set[tuple[str, str]] = set()
    for item in axe_findings:
        if not isinstance(item, dict):
            continue
        rule_id = str(item.get("rule_id") or item.get("id") or "").strip()
        if not rule_id:
            continue
        node = item.get("node_id") or item.get("node")
        if isinstance(node, str) and node.strip():
            keys.add((rule_id, node.strip()))
            continue
        selector = item.get("selector")
        if not selector:
            target = item.get("target")
            if isinstance(target, list):
                selector = next((part for part in target if isinstance(part, str)), None)
        if not isinstance(selector, str) or not selector.strip():
            continue
        selector = selector.strip()
        node_id = resolved_ids.get(selector) or id_from_selector(selector)
        if node_id:
            keys.add((rule_id, node_id))
    return keys


@dataclass(slots=True)
class DeterministicScanResult:
    findings: list[Finding] = field(default_factory=list)
    suppressed_duplicates: list[Finding] = field(default_factory=list)
    clusters: list[FindingCluster] = field(default_factory=list)
    rendered_page_used: bool = False
    uncertainties: list[str] = field(default_factory=list)

    @property
    def confirmed_findings(self) -> list[Finding]:
        return [finding for finding in self.findings if finding.confirmed_failure]

    @property
    def manual_review_findings(self) -> list[Finding]:
        return [finding for finding in self.findings if finding.manual_review_required]

    def counts_by_rule(self) -> dict[str, dict[str, Any]]:
        summary: dict[str, dict[str, Any]] = {}
        for rule_id in DETERMINISTIC_RULES:
            summary[rule_id] = {
                "confirmed_findings": 0,
                "manual_review_findings": 0,
                "duplicates_suppressed": 0,
                "confidence_tiers": {},
            }
        for finding in self.findings:
            entry = summary.setdefault(
                finding.rule_id,
                {
                    "confirmed_findings": 0,
                    "manual_review_findings": 0,
                    "duplicates_suppressed": 0,
                    "confidence_tiers": {},
                },
            )
            if finding.confirmed_failure:
                entry["confirmed_findings"] += 1
            if finding.manual_review_required:
                entry["manual_review_findings"] += 1
            tiers = entry["confidence_tiers"]
            tiers[finding.confidence] = tiers.get(finding.confidence, 0) + 1
        for finding in self.suppressed_duplicates:
            entry = summary.setdefault(
                finding.rule_id,
                {
                    "confirmed_findings": 0,
                    "manual_review_findings": 0,
                    "duplicates_suppressed": 0,
                    "confidence_tiers": {},
                },
            )
            entry["duplicates_suppressed"] += 1
        return summary

    def to_run_payload(self) -> dict[str, Any]:
        return {
            "rendered_page_used": self.rendered_page_used,
            "uncertainties": list(self.uncertainties),
            "findings": [serialize_finding(finding) for finding in self.findings],
            "duplicates_suppressed": [
                serialize_finding(finding) for finding in self.suppressed_duplicates
            ],
            "counts_by_rule": self.counts_by_rule(),
        }


async def collect_deterministic_scan(
    page: Any | None,
    document: str,
    axe_findings: list[dict[str, Any]] | None = None,
) -> DeterministicScanResult:
    """Run both deterministic checks and return unified, deduplicated findings."""
    tree = parse_dom_tree(document or "")
    uncertainties: list[str] = []
    focus_uncertainty: str | None = None
    aria_uncertainty: str | None = None

    focus_evidence: list[dict[str, Any]] = []
    rendered_focusable = False
    if page is not None:
        try:
            focus_evidence = await find_focusable_inside_hidden_rendered(page)
            rendered_focusable = True
        except Exception:
            focus_uncertainty = (
                "Rendered page checks were unavailable; focusable-inside-hidden used static "
                "markup only, so hiding defined only by stylesheet classes was not evaluated."
            )
            uncertainties.append(focus_uncertainty)
    else:
        focus_uncertainty = (
            "No rendered page was supplied; focusable-inside-hidden used static markup only, "
            "so hiding defined only by stylesheet classes was not evaluated."
        )
        uncertainties.append(focus_uncertainty)
    if not rendered_focusable:
        focus_evidence = find_focusable_inside_hidden(document, tree)

    aria_evidence: list[dict[str, Any]] = []
    rendered_aria = False
    visibility_map: dict[str, dict[str, Any]] | None = None
    if page is not None:
        try:
            references = _collect_aria_references(tree)
            ids = _collect_ids(tree)
            referenced = sorted(
                {
                    str(ref.get("target_id") or "")
                    for ref in references
                    if str(ref.get("target_id") or "")
                    and str(ref.get("target_id") or "").lower() in ids
                }
            )
            if referenced:
                visibility_map = await rendered_visibility_map(page, referenced)
            rendered_aria = True
        except Exception:
            aria_uncertainty = (
                "Rendered visibility was unavailable; aria-reference-target-exists used static "
                "markup only, so targets hidden only by stylesheet classes were not evaluated."
            )
            uncertainties.append(aria_uncertainty)
    else:
        aria_uncertainty = (
            "No rendered page was supplied; aria-reference-target-exists used static markup only, "
            "so targets hidden only by stylesheet classes were not evaluated."
        )
        uncertainties.append(aria_uncertainty)

    aria_evidence = find_aria_reference_target_missing(
        document, tree, visibility_map=visibility_map
    )

    focus_findings = focusable_inside_hidden_to_findings(focus_evidence)
    aria_findings = aria_reference_target_missing_to_findings(aria_evidence)

    if not rendered_focusable and focus_uncertainty:
        for finding in focus_findings:
            finding.manual_review_required = True
            finding.uncertainty = (
                f"{finding.uncertainty} {focus_uncertainty}".strip()
                if finding.uncertainty
                else focus_uncertainty
            )
    if not rendered_aria and aria_uncertainty:
        for finding in aria_findings:
            finding.manual_review_required = True
            finding.uncertainty = (
                f"{finding.uncertainty} {aria_uncertainty}".strip()
                if finding.uncertainty
                else aria_uncertainty
            )

    axe_findings = list(axe_findings or [])
    resolved_ids: dict[str, str | None] = {}
    if page is not None:
        selectors_to_resolve: list[str] = []
        for item in axe_findings:
            if not isinstance(item, dict):
                continue
            node = item.get("node_id") or item.get("node")
            if isinstance(node, str) and node.strip():
                continue
            selector = item.get("selector")
            if not selector:
                target = item.get("target")
                if isinstance(target, list):
                    selector = next((part for part in target if isinstance(part, str)), None)
            if (
                isinstance(selector, str)
                and selector.strip()
                and not selector.strip().startswith("#")
            ):
                selectors_to_resolve.append(selector.strip())
        if selectors_to_resolve:
            try:
                resolved = await resolve_selectors_to_ids(page, selectors_to_resolve)
                resolved_ids = {
                    selector: node_id
                    for selector, node_id in zip(selectors_to_resolve, resolved)
                }
            except Exception:
                resolved_ids = {}
    axe_keys = _axe_keys_from_findings(axe_findings, resolved_ids)

    all_findings = focus_findings + aria_findings
    emitted: list[Finding] = []
    suppressed: list[Finding] = []
    for finding in all_findings:
        equivalents = equivalent_axe_rules(finding.rule_id, finding.dom_evidence)
        target_key = _target_key(finding)
        duplicate_key = None
        if target_key:
            for rule in sorted(equivalents):
                if (rule, target_key) in axe_keys:
                    duplicate_key = (rule, target_key)
                    break
        if duplicate_key is not None:
            finding.duplicate_of.append(f"axe::{duplicate_key[0]}::{duplicate_key[1]}")
            suppressed.append(finding)
        else:
            if finding.confirmed_failure and equivalents:
                finding.scored_rule_id = sorted(equivalents)[0]
            emitted.append(finding)

    clusters = triage_findings(emitted)
    return DeterministicScanResult(
        findings=emitted,
        suppressed_duplicates=suppressed,
        clusters=clusters,
        rendered_page_used=rendered_focusable and rendered_aria,
        uncertainties=uncertainties,
    )


def _draft_for_rule(rule_id: str, findings: list[Finding]) -> IssueDraft:
    deterministic_rules = sorted({finding.rule_id for finding in findings})
    nodes: list[NodeDraft] = []
    selectors: list[str] = []
    observations: list[str] = []
    for finding in findings:
        selector = _selector_for_finding(finding)
        target = [selector] if selector else []
        if target:
            selectors.extend(target)
        nodes.append(
            NodeDraft(
                target=target,
                html_snippet="",
                failure_summary=finding_summary(finding)[:1000],
            )
        )
        summary = finding_summary(finding)
        if summary:
            observations.append(summary)
    if not nodes:
        nodes = [NodeDraft(target=[], html_snippet="", failure_summary="")]
    impact = "serious" if any(f.severity_tier == "serious" for f in findings) else "moderate"
    evidence_text = " ".join(dict.fromkeys(observations))
    deterministic_rule = deterministic_rules[0] if deterministic_rules else rule_id
    description = (
        f"{RULE_DESCRIPTIONS.get(deterministic_rule, rule_id)} "
        f"Deterministic rule: {deterministic_rule}. Source: {DETERMINISTIC_SOURCE}. "
        f"Confidence: {findings[0].confidence}. "
        f"WCAG criterion: {findings[0].wcag_criterion}. {evidence_text}"
    ).strip()
    return IssueDraft(
        rule_id=rule_id,
        impact=impact,
        principle=principle_for(rule_id),
        title=SCORED_RULE_TITLES.get(rule_id) or RULE_TITLES.get(deterministic_rule, rule_id),
        description=description[:2000],
        help_url="",
        wcag_tags=["wcag412"],
        fingerprint=fingerprint_for(rule_id, selectors or [rule_id]),
        nodes=nodes,
    )


def deterministic_issue_drafts(result: DeterministicScanResult) -> list[IssueDraft]:
    """Convert confirmed deterministic findings into issue drafts for the API."""
    grouped: dict[str, list[Finding]] = {}
    for finding in result.confirmed_findings:
        key = finding.scored_rule_id or finding.rule_id
        grouped.setdefault(key, []).append(finding)
    return [_draft_for_rule(rule_id, grouped[rule_id]) for rule_id in sorted(grouped)]


def manual_review_summary(result: DeterministicScanResult) -> list[str]:
    """Human-readable lines for manual-review items (not confirmed failures)."""
    lines: list[str] = []
    for finding in result.manual_review_findings:
        selector = _selector_for_finding(finding) or finding.node_key
        lines.append(
            f"{finding.rule_id} on {selector} (confidence={finding.confidence}, manual review)"
        )
    return lines


__all__ = [
    "DETERMINISTIC_RULES",
    "RULE_DESCRIPTIONS",
    "RULE_TITLES",
    "DeterministicScanResult",
    "collect_deterministic_scan",
    "deterministic_issue_drafts",
    "equivalent_axe_rules",
    "finding_to_benchmark_finding",
    "finding_summary",
    "id_from_selector",
    "manual_review_summary",
    "serialize_finding",
]
