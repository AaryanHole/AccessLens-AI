"""Deterministic AccessLens Health Score.

``score = max(0, 100 - Σ weight(impact) × min(nodes, 5))``

The cap keeps a 200-instance navigation problem from producing a meaningless
negative number. Every issue stores its own ``health_cost`` so the arithmetic is
auditable from the database alone.
"""

from __future__ import annotations

from dataclasses import dataclass, field

WEIGHTS: dict[str, int] = {
    "critical": 10,
    "serious": 6,
    "moderate": 3,
    "minor": 1,
}

NODE_CAP = 5
IMPACTS = tuple(WEIGHTS)


@dataclass(slots=True)
class ScoredIssue:
    impact: str
    node_count: int

    @property
    def health_cost(self) -> int:
        weight = WEIGHTS.get(self.impact, WEIGHTS["minor"])
        return weight * min(max(self.node_count, 1), NODE_CAP)


@dataclass(slots=True)
class ScoreBreakdown:
    score: int
    total_cost: int
    counts: dict[str, int] = field(default_factory=dict)

    @classmethod
    def empty(cls) -> ScoreBreakdown:
        return cls(score=100, total_cost=0, counts={impact: 0 for impact in IMPACTS})


def score_issues(issues: list[ScoredIssue]) -> ScoreBreakdown:
    """Compute the score and the per-severity issue counts."""
    counts = {impact: 0 for impact in IMPACTS}
    total_cost = 0
    for issue in issues:
        impact = issue.impact if issue.impact in WEIGHTS else "minor"
        counts[impact] += 1
        total_cost += issue.health_cost
    return ScoreBreakdown(score=max(0, 100 - total_cost), total_cost=total_cost, counts=counts)


__all__ = ["IMPACTS", "NODE_CAP", "ScoreBreakdown", "ScoredIssue", "WEIGHTS", "score_issues"]
