"""Retraining pipeline steps used by the Airflow DAG: build features -> train -> compare to champion -> register.

Registry access sits behind ``ModelRegistry`` so the logic is testable without MLflow or Airflow.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import pandas as pd

from ml.features_offline import build_features, load_transactions
from ml.thresholds import total_cost
from ml.train_gbm import CalibratedGBM, evaluate, fit_calibrated, time_split

PRIMARY_METRIC = "pr_auc"
COST_METRIC = "expected_cost"
# Frozen decision policy used to price both models on the same test week (matches settings defaults).
REVIEW_THRESHOLD = 0.35
DECLINE_THRESHOLD = 0.80


class ModelRegistry(Protocol):
    def champion(self) -> tuple[CalibratedGBM, dict[str, float]] | None: ...
    def register(self, model: CalibratedGBM, metrics: dict[str, float], meta: dict[str, Any]) -> str: ...


class FileRegistry:
    """Versioned models in a directory: v1/, v2/ ... plus a CHAMPION pointer file."""

    def __init__(self, root: str | Path):
        self.root = Path(root)

    def champion(self) -> tuple[CalibratedGBM, dict[str, float]] | None:
        ptr = self.root / "CHAMPION"
        if not ptr.exists():
            return None
        import joblib
        d = self.root / ptr.read_text().strip()
        return joblib.load(d / "model.joblib"), json.loads((d / "metrics.json").read_text())

    def register(self, model: CalibratedGBM, metrics: dict[str, float], meta: dict[str, Any]) -> str:
        import joblib
        self.root.mkdir(parents=True, exist_ok=True)
        n = 1 + sum(1 for p in self.root.glob("v*") if p.is_dir())
        d = self.root / f"v{n}"
        d.mkdir()
        joblib.dump(model, d / "model.joblib")
        (d / "metrics.json").write_text(json.dumps(metrics))
        (d / "meta.json").write_text(json.dumps(meta, default=str))
        (self.root / "CHAMPION").write_text(d.name)
        return d.name


@dataclass
class RetrainResult:
    promoted: bool
    version: str | None
    challenger: dict[str, float]
    champion: dict[str, float] | None
    reason: str


def build_features_step(data_dir: str | Path, out_path: str | Path, *, check: bool = True) -> str:
    """Data-quality gate (ml.quality) first, then offline features. Raises QualityError on failure."""
    from ml.quality import assert_quality, run_checks

    accounts = pd.read_parquet(Path(data_dir) / "accounts.parquet")
    txns = load_transactions(data_dir)
    if check:
        assert_quality(run_checks(txns, accounts))
    feats = build_features(txns, accounts)
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    feats.to_parquet(out_path, index=False)
    return str(out_path)


def train_step(features_path: str | Path, model_name: str = "lightgbm", train_days: int = 42,
               valid_days: int = 7, n_estimators: int = 200) -> tuple[CalibratedGBM, pd.DataFrame]:
    feats = pd.read_parquet(features_path)
    train, valid, test = time_split(feats, train_days, valid_days)
    return fit_calibrated(model_name, train, valid, n_estimators=n_estimators), test


def evaluate_step(model: CalibratedGBM, test: pd.DataFrame) -> dict[str, float]:
    return evaluate(test["label_is_fraud"].to_numpy(dtype=int), model.predict_proba(test))


def expected_cost(model: CalibratedGBM, test: pd.DataFrame, review: float = REVIEW_THRESHOLD,
                  decline: float = DECLINE_THRESHOLD) -> float:
    """Rupee cost of the frozen decision policy on ``test`` (see ``ml.thresholds.total_cost``)."""
    return total_cost(test["label_is_fraud"].to_numpy(dtype=int), test["amount"].to_numpy(dtype=float),
                      model.predict_proba(test), review, decline)


def promote_if_better(registry: ModelRegistry, challenger: CalibratedGBM, test: pd.DataFrame,
                      min_gain: float = 0.0, meta: dict[str, Any] | None = None) -> RetrainResult:
    """Validation gate: promote only if the challenger beats the champion on PR-AUC (gain > ``min_gain``)
    **and** on expected cost (strictly lower), both on the same frozen test set."""
    ch_metrics = evaluate_step(challenger, test)
    ch_metrics[COST_METRIC] = expected_cost(challenger, test)
    champ = registry.champion()
    if champ is None:
        v = registry.register(challenger, ch_metrics, meta or {})
        return RetrainResult(True, v, ch_metrics, None, "no champion yet")
    champ_metrics = evaluate_step(champ[0], test)       # re-scored now, not the stored number
    champ_metrics[COST_METRIC] = expected_cost(champ[0], test)
    gain = ch_metrics[PRIMARY_METRIC] - champ_metrics[PRIMARY_METRIC]
    cost_delta = ch_metrics[COST_METRIC] - champ_metrics[COST_METRIC]
    if gain <= min_gain:
        return RetrainResult(False, None, ch_metrics, champ_metrics, f"{PRIMARY_METRIC} gain {gain:.4f} <= {min_gain}")
    if cost_delta >= 0:
        return RetrainResult(False, None, ch_metrics, champ_metrics,
                             f"{COST_METRIC} not lower ({ch_metrics[COST_METRIC]:,.0f} vs "
                             f"{champ_metrics[COST_METRIC]:,.0f})")
    v = registry.register(challenger, ch_metrics, {**(meta or {}), "gain": gain, "cost_delta": cost_delta})
    return RetrainResult(True, v, ch_metrics, champ_metrics,
                         f"{PRIMARY_METRIC} +{gain:.4f}, {COST_METRIC} {cost_delta:,.0f}")


def run_pipeline(data_dir: str | Path, work_dir: str | Path, registry: ModelRegistry, **train_kw: Any
                 ) -> RetrainResult:
    fp = build_features_step(data_dir, Path(work_dir) / "features.parquet")
    model, test = train_step(fp, **train_kw)
    return promote_if_better(registry, model, test, meta={"data_dir": str(data_dir)})
