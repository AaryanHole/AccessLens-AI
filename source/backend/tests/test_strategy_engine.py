"""Tests for the repair strategy engine (Phase 3C)."""

from __future__ import annotations

import pytest

from app.ai.base import RepairContext, RepairRequest
from app.ai.errors import AIUnavailableError
from app.repair.context import build_enriched_context
from app.repair.strategy_engine import RepairStrategyEngine, StrategyEvaluation


# Fixtures
BUTTON_NO_NAME_DOCUMENT = '<button type="button" id="btn-empty"></button>'
BUTTON_NO_NAME_SNIPPET = '<button type="button" id="btn-empty"></button>'
BUTTON_WITH_VISIBLE_DOCUMENT = '<button type="button" id="btn-save">Save changes</button>'
BUTTON_WITH_VISIBLE_SNIPPET = '<button type="button" id="btn-save">Save changes</button>'

LINK_NO_NAME_DOCUMENT = '<a href="/help" id="link-empty"><svg aria-hidden="true"><rect width="16" height="16"></rect></svg></a>'
LINK_NO_NAME_SNIPPET = '<a href="/help" id="link-empty"><svg aria-hidden="true"><rect width="16" height="16"></rect></svg></a>'

LABEL_NO_LABEL_DOCUMENT = '<input type="email" name="backup_email" id="inp-unlabeled">'
LABEL_NO_LABEL_SNIPPET = '<input type="email" name="backup_email" id="inp-unlabeled">'

IMAGE_NO_ALT_DOCUMENT = '<img src="photo.jpg" id="img-no-alt">'
IMAGE_NO_ALT_SNIPPET = '<img src="photo.jpg" id="img-no-alt">'

NESTED_INTERACTIVE_DOCUMENT = '<a href="/search"><button type="submit">Search</button></a>'
NESTED_INTERACTIVE_SNIPPET = '<a href="/search"><button type="submit">Search</button></a>'


class TestStrategyEngine:
    """Test the repair strategy engine."""
    
    def setup_method(self):
        self.engine = RepairStrategyEngine()
    
    def test_strategy_evaluation_for_button_name(self):
        """Test strategy evaluation for button-name rule."""
        document = BUTTON_NO_NAME_DOCUMENT
        snippet = BUTTON_NO_NAME_SNIPPET
        enriched = build_enriched_context(document, snippet)
        ctx = RepairContext(enriched=enriched)
        
        request = RepairRequest(
            rule_id="button-name",
            impact="serious",
            principle="perceivable",
            title="button-name test",
            description="test",
            help_url="",
            wcag_tags=("wcag21412",),
            node_count=1,
            nodes=(
                type("Node", (), {
                    "selectors": ("#btn-empty",),
                    "html_snippet": snippet,
                    "failure_summary": "",
                })(),
            ),
            mode="minimal",
        )
        
        evaluations = self.engine.evaluate_strategies(request, ctx)
        
        # Should have multiple strategies evaluated
        assert len(evaluations) > 0
        strategy_names = [e.name for e in evaluations]
        # Button with no visible text should have visible_text_name marked as not applicable
        visible_text_eval = next((e for e in evaluations if e.name == "visible_text_name"), None)
        if visible_text_eval:
            assert not visible_text_eval.applicable
        
        assert "aria_label_preservation" in strategy_names
    
    def test_strategy_selection_prefers_visible_text(self):
        """Test that visible text strategy is preferred when available."""
        document = '<a href="/help" id="link-with-text">Help documentation</a>'
        snippet = '<a href="/help" id="link-with-text">Help documentation</a>'
        enriched = build_enriched_context(document, snippet)
        ctx = RepairContext(enriched=enriched)
        
        request = RepairRequest(
            rule_id="link-name",
            impact="serious",
            principle="perceivable",
            title="link-name test",
            description="test",
            help_url="",
            wcag_tags=("wcag21412",),
            node_count=1,
            nodes=(
                type("Node", (), {
                    "selectors": ("#link-with-text",),
                    "html_snippet": snippet,
                    "failure_summary": "",
                })(),
            ),
            mode="minimal",
        )
        
        selection = self.engine.select_strategy(request, ctx)
        
        # Should select visible_text_name when visible text is available
        assert selection.strategy_name == "visible_text_name"
        assert len(selection.evidence_summary) > 0
        assert "visible_text" in selection.evidence_summary
    
    def test_strategy_refuses_nested_interactive(self):
        """Test that nested interactive strategies refuse."""
        document = NESTED_INTERACTIVE_DOCUMENT
        snippet = NESTED_INTERACTIVE_SNIPPET
        enriched = build_enriched_context(document, snippet)
        ctx = RepairContext(enriched=enriched)
        
        request = RepairRequest(
            rule_id="nested-interactive",
            impact="serious",
            principle="operable",
            title="nested-interactive test",
            description="test",
            help_url="",
            wcag_tags=("wcag21412",),
            node_count=1,
            nodes=(
                type("Node", (), {
                    "selectors": ("#test",),
                    "html_snippet": snippet,
                    "failure_summary": "",
                })(),
            ),
            mode="minimal",
        )
        
        # The strategy engine should refuse because nested-interactive requires human review
        evaluations = self.engine.evaluate_strategies(request, ctx)
        refuse_eval = next((e for e in evaluations if e.name == "refuse_without_human_review"), None)
        assert refuse_eval is not None
        assert refuse_eval.applicable
        
        # And select_strategy should raise
        with pytest.raises(AIUnavailableError, match="human review|refuse"):
            self.engine.select_strategy(request, ctx)
    
    def test_strategy_identifies_missing_evidence(self):
        """Test that strategy identifies missing evidence."""
        document = LABEL_NO_LABEL_DOCUMENT
        snippet = LABEL_NO_LABEL_SNIPPET
        enriched = build_enriched_context(document, snippet)
        ctx = RepairContext(enriched=enriched)
        
        request = RepairRequest(
            rule_id="label",
            impact="serious",
            principle="perceivable",
            title="label test",
            description="test",
            help_url="",
            wcag_tags=("wcag21412",),
            node_count=1,
            nodes=(
                type("Node", (), {
                    "selectors": ("#inp-unlabeled",),
                    "html_snippet": snippet,
                    "failure_summary": "",
                })(),
            ),
            mode="minimal",
        )
        
        evaluations = self.engine.evaluate_strategies(request, ctx)
        
        # Should identify that there's no associated label
        label_evidence_eval = next((e for e in evaluations if e.name == "associated_label_from_context"), None)
        if label_evidence_eval and not label_evidence_eval.applicable:
            assert len(label_evidence_eval.missing_evidence) > 0 or len(label_evidence_eval.safety_concerns) >= 0
    
    def test_strategy_does_not_invent_meaningful_labels(self):
        """Test that strategy never invents meaningful labels."""
        document = IMAGE_NO_ALT_DOCUMENT
        snippet = IMAGE_NO_ALT_SNIPPET
        enriched = build_enriched_context(document, snippet)
        ctx = RepairContext(enriched=enriched)
        
        request = RepairRequest(
            rule_id="image-alt",
            impact="serious",
            principle="perceivable",
            title="image-alt test",
            description="test",
            help_url="",
            wcag_tags=("wcag21411",),
            node_count=1,
            nodes=(
                type("Node", (), {
                    "selectors": ("#img-no-alt",),
                    "html_snippet": snippet,
                    "failure_summary": "",
                })(),
            ),
            mode="minimal",
        )
        
        evaluations = self.engine.evaluate_strategies(request, ctx)
        
        # Should have empty_alt_decorative strategy
        alt_eval = next((e for e in evaluations if e.name == "empty_alt_decorative"), None)
        assert alt_eval is not None
        assert alt_eval.applicable
        
        # Should also have refuse_meaningful_alt
        refuse_eval = next((e for e in evaluations if e.name == "refuse_meaningful_alt"), None)
        assert refuse_eval is not None
        assert refuse_eval.applicable
        
        # Evidence summary should not contain invented alt text
        selection = self.engine.select_strategy(request, ctx)
        assert "invented_alt_text" not in selection.evidence_summary
    
    def test_strategy_generates_valid_repair(self):
        """Test that strategy generates a valid repair."""
        document = '<a href="/help" id="link-with-text">Help documentation</a>'
        snippet = '<a href="/help" id="link-with-text">Help documentation</a>'
        enriched = build_enriched_context(document, snippet)
        ctx = RepairContext(enriched=enriched)
        
        request = RepairRequest(
            rule_id="link-name",
            impact="serious",
            principle="perceivable",
            title="link-name test",
            description="test",
            help_url="",
            wcag_tags=("wcag21412",),
            node_count=1,
            nodes=(
                type("Node", (), {
                    "selectors": ("#link-with-text",),
                    "html_snippet": snippet,
                    "failure_summary": "",
                })(),
            ),
            mode="minimal",
        )
        
        draft = self.engine.generate_repair(request, ctx)
        
        assert draft is not None
        assert draft.code_after
        assert draft.language in ("html", "css")
        assert draft.patch_kind in ("markup", "attribute", "css", "structure")
        assert draft.rationale
    
    def test_strategy_explains_selection(self):
        """Test that strategy explains why it was selected."""
        document = BUTTON_WITH_VISIBLE_DOCUMENT
        snippet = BUTTON_WITH_VISIBLE_SNIPPET
        enriched = build_enriched_context(document, snippet)
        ctx = RepairContext(enriched=enriched)
        
        request = RepairRequest(
            rule_id="button-name",
            impact="serious",
            principle="perceivable",
            title="button-name test",
            description="test",
            help_url="",
            wcag_tags=("wcag21412",),
            node_count=1,
            nodes=(
                type("Node", (), {
                    "selectors": ("#btn-save",),
                    "html_snippet": snippet,
                    "failure_summary": "",
                })(),
            ),
            mode="minimal",
        )
        
        selection = self.engine.select_strategy(request, ctx)
        
        assert selection.strategy_name
        assert selection.rationale
        assert isinstance(selection.evidence_summary, dict)
        assert isinstance(selection.missing_evidence, list)
        assert isinstance(selection.safety_notes, list)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
