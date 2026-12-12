"""Cost-based threshold search.

Costs (rupees): approved fraud = the transaction amount, declined legit = 50, any review = 20.
Reviewed fraud is assumed to be caught; declined fraud costs nothing.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

FALSE_DECLINE_COST = 50.0
REVIEW_COST = 20.0


@dataclass(frozen=True)
class Thresholds:
    review: float
    decline: float
    cost: float


def total_cost(y: np.ndarray, amount: np.ndarray, score: np.ndarray, review: float, decline: float,
               false_decline_cost: float = FALSE_DECLINE_COST, review_cost: float = REVIEW_COST) -> float:
    y = np.asarray(y, dtype=bool)
    declined = score >= decline
    reviewed = (score >= review) & ~declined
    approved = ~(declined | reviewed)
    return float(amount[approved & y].sum() + false_decline_cost * (declined & ~y).sum()
                 + review_cost * reviewed.sum())


def find_thresholds(y: np.ndarray, amount: np.ndarray, score: np.ndarray, grid: int = 101,
                    false_decline_cost: float = FALSE_DECLINE_COST,
                    review_cost: float = REVIEW_COST) -> Thresholds:
    """Search review <= decline over candidate cut points (score quantiles plus 0 and 1)."""
    y, amount, score = np.asarray(y, bool), np.asarray(amount, float), np.asarray(score, float)
    cands = np.unique(np.concatenate([[0.0, 1.0 + 1e-9], np.quantile(score, np.linspace(0, 1, grid))]))
    best: Thresholds | None = None
    for i, r in enumerate(cands):
        for d in cands[i:]:
            c = total_cost(y, amount, score, r, d, false_decline_cost, review_cost)
            if best is None or c < best.cost:
                best = Thresholds(float(r), float(d), c)
    assert best is not None
    return best
