"""Scoring engine: runs the layers (rules, GBM, anomaly), combines them and explains the result.

Pure logic, no I/O. Any layer that is missing or raises is skipped and the decision is marked
``degraded`` instead of crashing: the combiner renormalises weights over the layers that ran.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

import pandas as pd

from services.common import metrics as M
from services.common.models import Decision, DecisionType
from services.scoring.combiner import Combiner
from services.scoring.rules import RulesEngine
from services.scoring.shadow import shadow_decision

log = logging.getLogger(__name__)

PRIMARY_LAYERS = ("rules", "gbm", "anomaly")


class Probabilistic(Protocol):
    def predict_proba(self, X: pd.DataFrame) -> Any: ...


class AnomalyScorer(Protocol):
    def score(self, df: pd.DataFrame) -> Any: ...


ReasonFn = Callable[[Any, pd.DataFrame], list[list[str]]]


@dataclass
class Layers:
    rules: RulesEngine | None = None
    gbm: Probabilistic | None = None
    gbm_features: list[str] = field(default_factory=list)
    anomaly: AnomalyScorer | None = None
    anomaly_features: list[str] = field(default_factory=list)
    reasons: ReasonFn | None = None            # SHAP reason codes for the GBM layer
    model_version: str = "none"
    challenger: Probabilistic | None = None    # shadow only: never enters the combiner
    challenger_features: list[str] = field(default_factory=list)


class ScoringEngine:
    def __init__(self, layers: Layers, combiner: Combiner | None = None):
        self.layers = layers
        self.combiner = combiner or Combiner()

    @property
    def available_layers(self) -> list[str]:
        out = []
        if self.layers.rules is not None:
            out.append("rules")
        if self.layers.gbm is not None:
            out.append("gbm")
        if self.layers.anomaly is not None:
            out.append("anomaly")
        return out

    def score(self, txn: dict[str, Any], feats: dict[str, float] | None = None) -> dict[str, Any]:
        """Score one transaction; returns a dict that validates as ``services.common.models.Decision``."""
        t0 = time.perf_counter()
        feats = feats or {}
        layer_scores: dict[str, float] = {}
        reason_codes: list[str] = []
        rules_fired: list[str] = []
        rule_action: str | None = None
        degraded = False

        if self.layers.rules is not None:
            try:
                res = self.layers.rules.evaluate(feats, txn)
                layer_scores["rules"] = res.score
                rules_fired = res.rule_ids
                reason_codes.extend(res.reason_codes)
                rule_action = res.action
            except Exception:
                log.exception("rules layer failed")
                degraded = True

        X = self._frame(feats, self.layers.gbm_features)
        if self.layers.gbm is not None:
            try:
                layer_scores["gbm"] = float(self.layers.gbm.predict_proba(X)[0])
            except Exception:
                log.exception("gbm layer failed")
                degraded = True

        if self.layers.anomaly is not None:
            try:
                Xa = self._frame(feats, self.layers.anomaly_features or self.layers.gbm_features)
                layer_scores["anomaly"] = float(self.layers.anomaly.score(Xa)[0])
            except Exception:
                log.exception("anomaly layer failed")
                degraded = True

        decision, risk = self.combiner.decide(layer_scores, rule_action)
        if decision != DecisionType.APPROVE:
            reason_codes.extend(self._gbm_reasons(X))

        if not layer_scores:
            degraded = True
        challenger_score = self._shadow(txn, feats, decision)
        return Decision(
            txn_id=str(txn.get("txn_id", "")),
            payer_id=str(txn.get("payer_id", "")),
            decided_at=int(time.time() * 1000),
            decision=decision,
            risk_score=round(risk, 6),
            layer_scores={k: round(v, 6) for k, v in layer_scores.items()},
            reason_codes=_dedupe(reason_codes),
            rules_fired=rules_fired,
            model_version=self.layers.model_version,
            degraded=degraded,
            challenger_score=challenger_score,
            latency_ms=(time.perf_counter() - t0) * 1000,
        ).model_dump(mode="json")

    def _shadow(self, txn: dict[str, Any], feats: dict[str, float], decision: DecisionType) -> float | None:
        """Score with the challenger for logging and metrics. Its output is never used above."""
        if self.layers.challenger is None:
            return None
        try:
            X = self._frame(feats, self.layers.challenger_features)
            score = min(1.0, max(0.0, float(self.layers.challenger.predict_proba(X)[0])))
        except Exception:
            log.exception("challenger failed; shadow score skipped")
            M.SHADOW_ERRORS.labels("scoring").inc()
            return None
        agree = shadow_decision(score, self.combiner) == decision
        M.SHADOW_AGREEMENT.labels(str(agree).lower()).inc()
        M.SHADOW_SCORE.observe(score)
        return round(score, 6)

    def _frame(self, feats: dict[str, float], columns: list[str]) -> pd.DataFrame:
        cols = columns or sorted(feats)
        return pd.DataFrame([[float(feats.get(c, 0.0)) for c in cols]], columns=cols)

    def _gbm_reasons(self, X: pd.DataFrame) -> list[str]:
        if self.layers.reasons is None or self.layers.gbm is None:
            return []
        try:
            return self.layers.reasons(self.layers.gbm, X)[0]
        except Exception:
            log.exception("reason codes failed")
            return []


def _dedupe(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))
