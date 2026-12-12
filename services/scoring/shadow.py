"""Shadow deployment helpers (feature 38).

A challenger model scores every transaction next to the champion. Its score is stored on the
decision (``challenger_score``) and in Prometheus, but never feeds the combiner, so it cannot change
what the customer sees. The challenger's own decision is its score read against the same thresholds.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from services.common.models import DecisionType
from services.scoring.combiner import Combiner


def shadow_decision(score: float, combiner: Combiner) -> DecisionType:
    """The decision a model alone would make with the production thresholds."""
    if score >= combiner.decline_threshold:
        return DecisionType.DECLINE
    if score >= combiner.review_threshold:
        return DecisionType.REVIEW
    return DecisionType.APPROVE


def agreement_report(decisions: Iterable[dict[str, Any]], combiner: Combiner | None = None) -> dict[str, Any]:
    """Champion vs challenger agreement over logged decisions.

    Each record needs ``decision`` and may carry ``challenger_score`` (None = not shadow-scored).
    Returns counts, the agreement rate over scored records, and a confusion matrix
    ``confusion[champion_decision][challenger_decision]``.
    """
    comb = combiner or Combiner()
    total = scored = agree = 0
    confusion: dict[str, dict[str, int]] = {}
    for rec in decisions:
        total += 1
        score = rec.get("challenger_score")
        if score is None:
            continue
        scored += 1
        champ = DecisionType(rec["decision"]).value
        chal = shadow_decision(float(score), comb).value
        confusion.setdefault(champ, {}).setdefault(chal, 0)
        confusion[champ][chal] += 1
        agree += int(champ == chal)
    return {
        "total": total,
        "scored": scored,
        "agree": agree,
        "agreement_rate": round(agree / scored, 6) if scored else None,
        "confusion": confusion,
    }
