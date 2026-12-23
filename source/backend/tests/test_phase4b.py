"""Phase 4B tests: expanded independent set, ACT audit, manual review,
cross-browser sandbox and blinded human review process."""

from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.ai.base import RepairContext, RepairDraft, RepairRequest
from app.ai.errors import AIUnavailableError
from app.repair.act_rules import ACT_RULES, audit_act_registry
from app.repair.confidence import Confidence
from app.repair.confidence_integration import RepairOutcome, to_semantic_read
from app.repair.context import build_enriched_context
from app.repair.manual_review import build_manual_review_guidance
from app.repair.strategy_engine import RepairStrategyEngine
from app.scanner.browser import BrowserManager
from app.scanner.sandbox import render_and_scan
from app.services.verify_service import _preview_confidence
from benchmark.semantic_review import build_blinded_packet, score_reviews

ROOT = Path(__file__).resolve().parents[2]
BENCHMARK = ROOT / "benchmark"
DATASET_PATH = BENCHMARK / "phase4_eval_dataset.json"
MANIFEST_PATH = BENCHMARK / "phase4b_eval_manifest.json"
REVIEW_DIR = BENCHMARK / "human_semantic_review"
REPORTS = BENCHMARK / "reports"
PIPELINES = ("original", "context_aware", "phase3c", "phase4")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_act_registry_audit_distinguishes_official_and_internal_rules():
    audit = audit_act_registry()
    assert audit["complete"] is True
    assert audit["missing_metadata"] == {}
    assert audit["format_version"] == "ACT Rules Format 1.1"
    assert audit["total_rules"] == len(ACT_RULES) == 14
    assert "button-name" in audit["official_w3c_rules"]
    assert "link-name" in audit["official_w3c_rules"]
    assert "image-alt" in audit["official_w3c_rules"]
    assert "color-contrast" in audit["official_w3c_rules"]
    assert "html-has-lang" in audit["official_w3c_rules"]
    assert "label-content-name-mismatch" in audit["proposed_w3c_rules"]
    assert "nested-interactive" in audit["internal_accesslens_rules"]
    assert "tabindex" in audit["internal_accesslens_rules"]
    assert "region" in audit["internal_accesslens_rules"]
    for rule in ACT_RULES.values():
        assert rule.format_version == "ACT Rules Format 1.1"
        assert rule.rule_version
        assert rule.applicability
        assert rule.background
        assert rule.source in {"w3c-act", "accesslens-internal"}
        if rule.source == "w3c-act":
            assert rule.act_rule_id and rule.source_url
            assert "w3.org/WAI/standards-guidelines/act/rules/" in rule.source_url
        else:
            assert rule.act_rule_id is None
    assert ACT_RULES["button-name"].act_rule_id == "97a4e1"
    assert ACT_RULES["link-name"].act_rule_id == "c487ae"
    assert ACT_RULES["html-has-lang"].related_act_rules == ("bf051a",)


def test_manual_review_guidance_covers_every_rule_and_has_actionable_steps():
    for rule_id in ACT_RULES:
        guidance = build_manual_review_guidance(
            rule_id,
            target="#target",
            reason="Safe repair needs human wording.",
            missing_evidence=["no visible text"],
            affected_elements=["#target"],
        )
        data = guidance.to_dict()
        assert data["rule_id"] == rule_id
        assert data["reason"]
        assert data["refusal_reason"]
        assert data["missing_evidence"] == ["no visible text"]
        assert data["affected_elements"] == ["#target"]
        assert data["recommended_action"]
        assert len(data["verification_steps"]) >= 3
        assert any("Chromium and Firefox" in step for step in data["verification_steps"])


def test_strategy_refusal_carries_complete_manual_review_guidance():
    document = '<div role="dialog" id="dlg-unnamed"><p>Unsaved changes will be lost.</p></div>'
    enriched = build_enriched_context(document, document)
    request = RepairRequest(
        rule_id="aria-dialog-name",
        impact="serious",
        principle="understandable",
        title="Dialog name",
        description="Dialog has no accessible name",
        help_url="",
        wcag_tags=("wcag21412",),
        node_count=1,
        nodes=(SimpleNamespace(selectors=("#dlg-unnamed",), html_snippet=document, failure_summary=""),),
        mode="minimal",
    )
    engine = RepairStrategyEngine()
    with pytest.raises(AIUnavailableError) as exc_info:
        engine.select_strategy(request, RepairContext(enriched=enriched))
    guidance = exc_info.value.details.get("manual_review")
    assert isinstance(guidance, dict)
    assert guidance["rule_id"] == "aria-dialog-name"
    assert guidance["reason"]
    assert isinstance(guidance["missing_evidence"], list) and guidance["missing_evidence"]
    assert guidance["affected_elements"] == ["#dlg-unnamed"]
    assert guidance["recommended_action"]
    assert len(guidance["verification_steps"]) >= 3


def test_manual_review_guidance_reaches_semantic_read():
    guidance = build_manual_review_guidance(
        "button-name",
        target="#icon-button",
        reason="No safe accessible name evidence.",
        missing_evidence=["no visible text"],
        affected_elements=["#icon-button"],
    )
    outcome = RepairOutcome(
        draft=None,
        confidence=Confidence(
            level="manual_review",
            reasons=("Important evidence is missing for this repair.",),
            evidence_summary={},
            missing_evidence=("no visible text",),
        ),
        manual_review=True,
        manual_review_reason="Important evidence is missing for this repair.",
        manual_review_guidance=guidance,
    )
    read = to_semantic_read(outcome)
    assert read is not None
    assert read.manual_review_guidance is not None
    assert read.manual_review_guidance.recommended_action
    assert read.manual_review_guidance.verification_steps


def test_preview_confidence_includes_guidance_for_ambiguous_patch():
    issue = SimpleNamespace(rule_id="button-name", nodes=[])
    draft = RepairDraft(
        patch_kind="markup",
        code_before='<button id="x"></button>',
        code_after='<button id="x" aria-label="Button"></button>',
        language="html",
        rationale="Adds generic label",
        caveats=[],
    )
    confidence = _preview_confidence(SimpleNamespace(), draft, issue)
    assert confidence is not None
    assert confidence.suggested_review_before_apply is True
    assert confidence.manual_review_guidance is not None
    assert confidence.manual_review_guidance.recommended_action


def test_expanded_independent_dataset_has_60_plus_checks_and_valid_manifest():
    dataset = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    assert dataset["version"] >= 2
    provenance = dataset["provenance"]
    for key in ("authored_date", "method", "independent_of", "label_derivation"):
        assert provenance.get(key)
    assert "axe" in " ".join(provenance["independent_of"]).lower()
    cases = dataset["cases"]
    checks = [check for case in cases for check in case.get("checks") or []]
    repairs = [repair for case in cases for repair in case.get("repairs") or []]
    assert len(checks) >= 60
    assert len(cases) >= 15
    assert len(repairs) == 11
    categories = {case["category"] for case in cases}
    required_categories = {
        "forms", "accessible-name", "images", "dialogs", "keyboard-navigation",
        "aria", "landmarks", "headings", "multilingual", "contrast",
    }
    assert required_categories <= categories
    expected = {check["expected"] for check in checks}
    assert {"violation", "pass", "ambiguous", "incomplete"} <= expected
    fixture_dir = BENCHMARK / dataset["fixtures_dir"]
    frozen_hashes = {_sha256(p) for p in (BENCHMARK / "fixtures").glob("*.html")}
    interaction_hashes = {_sha256(p) for p in (BENCHMARK / "interaction_fixtures").glob("*.html")}
    for case in cases:
        path = fixture_dir / case["file"]
        assert path.is_file()
        digest = _sha256(path)
        assert digest == case["fixture_sha256"] == dataset["fixture_hashes"][case["file"]]
        assert digest not in frozen_hashes
        assert digest not in interaction_hashes
    assert manifest["dataset_sha256"] == _sha256(DATASET_PATH)
    assert manifest["labelled_check_count"] == len(checks)
    assert manifest["fixture_hashes"] == dataset["fixture_hashes"]


def test_phase4b_detection_report_covers_both_browsers_and_buckets():
    report = json.loads((REPORTS / "phase4b-detection-comparison.json").read_text(encoding="utf-8"))
    assert report["manifest_valid"] is True
    assert report["problems"] == []
    assert report["counts"]["checks"] >= 60
    assert report["fixture_independence"]["independent_unseen"] is True
    assert report["act_registry"]["complete"] is True
    for engine in ("chromium", "firefox"):
        browser = report["browsers"][engine]
        assert browser["browser"]["status"] == "ran"
        assert browser["browser"]["version"]
        assert browser["browser"]["errors"] == []
        score = browser["score"]
        assert score["errors"] == 0
        assert score["tp"] + score["fp"] + score["fn"] + score["tn"] == score["scored_checks"]
        assert score["precision"] is not None and score["recall"] is not None
        assert score["recall_ci95"] is not None
        bucket = score["ambiguous_or_incomplete_checks"]
        assert bucket["total"] == 2
        assert score["scored_checks"] == report["counts"]["checks"] - bucket["total"]
    assert isinstance(report["browser_differences"], list)


def test_cross_browser_four_pipeline_reports_and_guidance_coverage():
    chromium = json.loads((REPORTS / "phase4-independent-comparison.json").read_text(encoding="utf-8"))
    firefox = json.loads((REPORTS / "phase4-independent-firefox-comparison.json").read_text(encoding="utf-8"))
    dataset_sha = _sha256(DATASET_PATH)
    for label, report, engine in (("chromium", chromium, "chromium"), ("firefox", firefox, "firefox")):
        assert report["dataset"] == "benchmark/phase4_eval_dataset.json", label
        assert report["dataset_sha256"] == dataset_sha
        assert report["browser"]["engine"] == engine
        assert report["browser"]["version"]
        assert report["fixture_independence"]["independent_unseen"] is True
        assert len(report["specs"]) == 11
        assert all(not spec.get("error") for spec in report["specs"])
        assert set(report["ground_truth"]) == set(PIPELINES)
        guidance = report["manual_review_guidance"]
        assert guidance["refused_or_ambiguous_entries"] >= 1
        assert guidance["missing_guidance"] == 0
        assert guidance["with_guidance"] == guidance["refused_or_ambiguous_entries"]
        for record in guidance["records"]:
            g = record["manual_review_guidance"]
            assert g and g["recommended_action"] and len(g["verification_steps"]) >= 3
        for spec in report["specs"]:
            for pipeline in PIPELINES:
                entry = spec["pipelines"][pipeline]
                assert len(entry["generations"]) >= 5
                if entry["generated"]:
                    verification = entry["verification"]
                    assert verification["screenshots"]["before"]["bytes"] > 0
                    assert verification["screenshots"]["after"]["bytes"] > 0
                    assert "page_errors" in verification

    cross = json.loads((REPORTS / "phase4b-browser-comparison.json").read_text(encoding="utf-8"))
    assert cross["browsers"]["chromium"]["status"] == "ran"
    assert cross["browsers"]["firefox"]["status"] == "ran"
    assert cross["browsers"]["chromium"]["verified_screenshot_patches"] > 0
    assert cross["browsers"]["firefox"]["verified_screenshot_patches"] > 0
    assert len(cross["per_spec"]) == 11
    assert isinstance(cross["patch_and_verification_differences"], list)
    assert cross["detection_comparison"] is not None


def test_semantic_review_workflow_is_blinded_and_pending_no_fabricated_reviews():
    packet = json.loads((REVIEW_DIR / "blinded_packet.json").read_text(encoding="utf-8"))
    key = json.loads((REVIEW_DIR / "blinded_packet_key.json").read_text(encoding="utf-8"))
    assert packet["items"]
    for item in packet["items"]:
        assert set(item) <= {
            "item_id", "rule_id", "node", "case_id", "fixture_file",
            "before_snippet", "patch_kind", "patch_code", "rationale",
        }
        assert "pipeline" not in item
        assert "source" not in item
        assert "semantic_acceptability" not in item
    assert set(key["items"]) == {item["item_id"] for item in packet["items"]}
    assert all(entry["sources"] for entry in key["items"].values())

    status = json.loads((REPORTS / "human-semantic-review-status.json").read_text(encoding="utf-8"))
    assert status["status"] == "pending_no_completed_reviews"
    assert status["completed_review_rows"] == 0
    assert status["paired_items"] == 0
    assert "no human semantic validation is claimed" in status["note"].lower()

    pending = score_reviews(packet, [])
    assert pending["status"] == "pending_no_completed_reviews"
    incomplete_rows = [{"item_id": packet["items"][0]["item_id"], "reviewer_id": "A"}]
    assert score_reviews(packet, incomplete_rows)["validation_errors"]

    # Synthetic rows test the scoring logic in memory; they are never written as results.
    first = packet["items"][0]["item_id"]
    second = packet["items"][1]["item_id"]
    rows = []
    for item_id in (first, second):
        for reviewer, decision in (("A", "accept"), ("B", "accept")):
            rows.append(
                {
                    "item_id": item_id,
                    "reviewer_id": reviewer,
                    "usefulness": "pass",
                    "accessible_name_quality": "pass",
                    "preservation": "pass",
                    "aria_correctness": "pass",
                    "regression_risk": "none",
                    "overall_decision": decision,
                    "comments": "",
                }
            )
    scored = score_reviews(packet, rows)
    assert scored["paired_items"] == 2
    assert scored["overall_agreement"]["rate"] == 1.0
    assert scored["completed_review_rows"] == 4
    assert scored["status"] == "incomplete_reviews"


def test_chromium_and_firefox_engines_run_the_sandbox():
    async def _check() -> None:
        for engine in ("chromium", "firefox"):
            browser = BrowserManager(headless=True, engine=engine)
            assert await browser.start(), engine
            try:
                scan = await render_and_scan(
                    browser,
                    document='<!doctype html><html lang="en"><head><title>x</title></head><body><main><img id="x" src="a.png"></main></body></html>',
                    ruleset="wcag2a,wcag2aa,wcag21a,wcag21aa",
                    viewport={"width": 1280, "height": 800},
                )
                assert any(v.get("id") == "image-alt" for v in scan.violations)
                assert scan.page_errors == ()
            finally:
                await browser.stop()

    asyncio.run(_check())
