"""Health score arithmetic, including the per-rule node cap."""

from __future__ import annotations

from app.scanner.scoring import NODE_CAP, ScoredIssue, score_issues


def test_clean_page_scores_100() -> None:
    assert score_issues([]).score == 100


def test_weights_and_counts() -> None:
    breakdown = score_issues(
        [
            ScoredIssue(impact="critical", node_count=1),
            ScoredIssue(impact="serious", node_count=2),
            ScoredIssue(impact="moderate", node_count=1),
            ScoredIssue(impact="minor", node_count=3),
        ]
    )
    # 10 + 6*2 + 3 + 1*3 = 28
    assert breakdown.total_cost == 28
    assert breakdown.score == 72
    assert breakdown.counts == {"critical": 1, "serious": 1, "moderate": 1, "minor": 1}


def test_nodes_are_capped_per_rule() -> None:
    breakdown = score_issues([ScoredIssue(impact="critical", node_count=200)])
    assert breakdown.total_cost == 10 * NODE_CAP
    assert breakdown.score == 50


def test_score_never_goes_negative() -> None:
    breakdown = score_issues([ScoredIssue(impact="critical", node_count=5)] * 12)
    assert breakdown.score == 0
    assert breakdown.total_cost == 600


def test_unknown_impact_counts_as_minor() -> None:
    breakdown = score_issues([ScoredIssue(impact="unknown", node_count=1)])
    assert breakdown.counts["minor"] == 1
    assert breakdown.total_cost == 1
