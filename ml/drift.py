"""Drift monitoring (feature 41): PSI per feature and on the score distribution, vs a reference window.

PSI bins come from reference-window quantiles, so each reference bin holds ~1/bins of the mass.
Common reading: < 0.1 stable, 0.1-0.2 watch, > 0.2 drifted (the alert threshold by default).
Results go to Prometheus gauges (``riskaura_feature_psi``, ``riskaura_score_psi``); a breach
produces a ``DRIFT`` alert record, optionally published to the ``alerts`` topic.
"""
from __future__ import annotations

import math
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from services.common import metrics as M
from services.common.events import TOPIC_ALERTS, EventProducer
from services.common.models import AlertKind, Severity
from services.feature.features import FEATURE_NAMES

EPS = 1e-6
DEFAULT_THRESHOLD = 0.2
DEFAULT_BINS = 10
MIN_SAMPLES = 30


def psi(reference: np.ndarray | pd.Series, current: np.ndarray | pd.Series, bins: int = DEFAULT_BINS) -> float:
    """Population stability index. NaNs are dropped; returns NaN if either side has fewer than MIN_SAMPLES values."""
    ref = np.asarray(reference, dtype=float)
    cur = np.asarray(current, dtype=float)
    ref, cur = ref[~np.isnan(ref)], cur[~np.isnan(cur)]
    if len(ref) < MIN_SAMPLES or len(cur) < MIN_SAMPLES:
        return float("nan")

    if np.unique(ref).size == 1:  # constant reference: any value different from it is a change
        same = float(np.mean(cur == ref[0]))
        expected = np.array([1.0, 0.0])
        actual = np.array([same, 1.0 - same])
    else:
        cuts = np.unique(np.quantile(ref, np.linspace(0, 1, bins + 1)[1:-1]))
        n_bins = len(cuts) + 1
        expected = np.bincount(np.digitize(ref, cuts), minlength=n_bins) / len(ref)
        actual = np.bincount(np.digitize(cur, cuts), minlength=n_bins) / len(cur)

    expected = np.clip(expected, EPS, None)
    actual = np.clip(actual, EPS, None)
    return float(np.sum((actual - expected) * np.log(actual / expected)))


@dataclass(frozen=True)
class DriftReport:
    feature_psi: dict[str, float]
    score_psi: float
    breaches: list[str]
    threshold: float
    checked_at: int

    @property
    def max_feature_psi(self) -> float:
        vals = [v for v in self.feature_psi.values() if not math.isnan(v)]
        return max(vals) if vals else float("nan")

    @property
    def drifted(self) -> bool:
        return bool(self.breaches)


@dataclass
class DriftMonitor:
    threshold: float = DEFAULT_THRESHOLD
    bins: int = DEFAULT_BINS
    features: list[str] = field(default_factory=lambda: list(FEATURE_NAMES))
    set_gauges: bool = True
    clock: Callable[[], int] = field(default=lambda: int(time.time() * 1000))

    def evaluate(self, reference: pd.DataFrame, current: pd.DataFrame,
                 reference_scores: np.ndarray | pd.Series | None = None,
                 current_scores: np.ndarray | pd.Series | None = None) -> DriftReport:
        feature_psi: dict[str, float] = {}
        for name in self.features:
            if name not in reference.columns or name not in current.columns:
                continue
            value = psi(reference[name], current[name], self.bins)
            feature_psi[name] = value
            if self.set_gauges and not math.isnan(value):
                M.FEATURE_PSI.labels(name).set(value)

        score_psi = float("nan")
        if reference_scores is not None and current_scores is not None:
            score_psi = psi(reference_scores, current_scores, self.bins)
            if self.set_gauges and not math.isnan(score_psi):
                M.SCORE_PSI.set(score_psi)

        breaches = [f for f, v in feature_psi.items() if not math.isnan(v) and v > self.threshold]
        if not math.isnan(score_psi) and score_psi > self.threshold:
            breaches.append("score")
        return DriftReport(feature_psi, score_psi, breaches, self.threshold, self.clock())


def drift_alert(report: DriftReport, new_id: Callable[[], str] = lambda: uuid.uuid4().hex) -> dict[str, Any] | None:
    """Alert record (services.common.models.Alert shape) for a breached report, else None."""
    if not report.drifted:
        return None
    worst = max(report.breaches, key=lambda b: 0.0 if b == "score" else report.feature_psi[b])
    severity = Severity.HIGH if report.max_feature_psi > 2 * report.threshold else Severity.MEDIUM
    return {
        "alert_id": new_id(),
        "created_at": report.checked_at,
        "kind": AlertKind.DRIFT.value,
        "severity": severity.value,
        "subject_ids": list(report.breaches),
        "summary": f"PSI above {report.threshold:g} on {', '.join(report.breaches)} (worst: {worst})",
        "reason_codes": ["DRIFT_PSI"],
    }


def publish_drift_alert(report: DriftReport, producer: EventProducer) -> dict[str, Any] | None:
    alert = drift_alert(report)
    if alert is not None:
        producer.produce(TOPIC_ALERTS, None, alert)
        producer.flush()
    return alert
