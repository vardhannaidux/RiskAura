"""Combine layer scores into a risk score and an approve / review / decline decision."""
from __future__ import annotations

from dataclasses import dataclass, field

from services.common.models import DecisionType

DEFAULT_WEIGHTS = {"rules": 0.15, "gbm": 0.55, "anomaly": 0.10, "gnn": 0.20}


@dataclass(frozen=True)
class Combiner:
    review_threshold: float = 0.3
    decline_threshold: float = 0.8
    weights: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))

    def __post_init__(self) -> None:
        if not 0 <= self.review_threshold <= self.decline_threshold <= 1:
            raise ValueError("need 0 <= review_threshold <= decline_threshold <= 1")
        if any(w < 0 for w in self.weights.values()) or sum(self.weights.values()) <= 0:
            raise ValueError("weights must be non-negative with a positive sum")

    def score(self, layers: dict[str, float]) -> float:
        """Weighted mean over the layers present (missing/degraded layers are renormalised out)."""
        used = {k: v for k, v in layers.items() if k in self.weights and self.weights[k] > 0 and v is not None}
        if not used:
            return 0.0
        tot = sum(self.weights[k] for k in used)
        return min(1.0, max(0.0, sum(self.weights[k] * min(1.0, max(0.0, v)) for k, v in used.items()) / tot))

    def decide(self, layers: dict[str, float], rule_action: str | None = None) -> tuple[DecisionType, float]:
        """A hard-DECLINE rule (e.g. blocklist) overrides the score; a REVIEW rule is a floor."""
        s = self.score(layers)
        if rule_action == "DECLINE":
            return DecisionType.DECLINE, max(s, self.decline_threshold)
        if s >= self.decline_threshold:
            return DecisionType.DECLINE, s
        if s >= self.review_threshold or rule_action == "REVIEW":
            return DecisionType.REVIEW, max(s, self.review_threshold) if rule_action == "REVIEW" else s
        return DecisionType.APPROVE, s
