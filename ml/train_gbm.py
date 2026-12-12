"""Supervised layer: gradient boosting (LightGBM / XGBoost / CatBoost) with isotonic calibration.

Time split on the simulator output: weeks 1-6 train, week 7 validation, week 8 test.
Usage: python -m ml.train_gbm --data data/simulated --model lightgbm
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import average_precision_score

from ml.features_offline import build_features, load_transactions
from services.feature.features import FEATURE_NAMES

MODELS = ("lightgbm", "xgboost", "catboost")
REVIEW_RATES = (0.005, 0.01, 0.02)


def time_split(feats: pd.DataFrame, train_days: int = 42, valid_days: int = 7
               ) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Split by day offset from the first event: train [0,train_days), valid next valid_days, test rest."""
    t = pd.to_datetime(feats["event_time"])
    day = (t.dt.normalize() - t.min().normalize()).dt.days
    return (feats[day < train_days], feats[(day >= train_days) & (day < train_days + valid_days)],
            feats[day >= train_days + valid_days])


def make_model(name: str, pos_weight: float, seed: int = 0, n_estimators: int = 200) -> Any:
    if name == "lightgbm":
        # No scale_pos_weight: at ~0.3% fraud, LightGBM with the ~370x weight learns almost nothing
        # (validation PR-AUC 0.08 vs 0.90 unweighted, measured on the 8k-user simulator). Isotonic
        # calibration on validation restores probabilities, so weighting is not needed.
        from lightgbm import LGBMClassifier
        return LGBMClassifier(n_estimators=n_estimators, learning_rate=0.05, num_leaves=31,
                              random_state=seed, verbose=-1, n_jobs=2)
    if name == "xgboost":
        from xgboost import XGBClassifier
        return XGBClassifier(n_estimators=n_estimators, learning_rate=0.05, max_depth=6,
                             scale_pos_weight=pos_weight, random_state=seed, n_jobs=2,
                             tree_method="hist", eval_metric="aucpr")
    if name == "catboost":
        from catboost import CatBoostClassifier
        return CatBoostClassifier(iterations=n_estimators, learning_rate=0.1, depth=6,
                                  scale_pos_weight=pos_weight, random_seed=seed, verbose=0, thread_count=2)
    raise ValueError(f"unknown model {name!r}; choose from {MODELS}")


def recall_at_review_rate(y: np.ndarray, score: np.ndarray, rate: float) -> float:
    """Recall of fraud when the top ``rate`` fraction of transactions by score is reviewed."""
    n_pos = int(y.sum())
    if n_pos == 0 or len(y) == 0:
        return 0.0
    k = max(1, round(rate * len(y)))
    top = np.argsort(-score, kind="stable")[:k]
    return float(y[top].sum() / n_pos)


def evaluate(y: np.ndarray, score: np.ndarray) -> dict[str, float]:
    m = {"pr_auc": float(average_precision_score(y, score)) if y.sum() else 0.0}
    for r in REVIEW_RATES:
        m[f"recall_at_{r * 100:g}pct"] = recall_at_review_rate(y, score, r)
    return m


def _fast_proba(model: Any, X: pd.DataFrame) -> np.ndarray | None:
    """Positive-class probability straight from the booster, or None if this model type has no fast path."""
    try:
        name = type(model).__module__
        if name.startswith("xgboost"):
            return np.asarray(model.get_booster().inplace_predict(X.to_numpy(dtype=np.float32)), dtype=float)
        if name.startswith("lightgbm"):
            return np.asarray(model.booster_.predict(X.to_numpy(dtype=float)), dtype=float)
    except Exception:  # noqa: BLE001 - fall back to predict_proba
        return None
    return None


class CalibratedGBM:
    """A fitted booster plus an isotonic map from raw score to probability."""

    def __init__(self, model: Any, iso: IsotonicRegression, features: list[str]):
        self.model, self.iso, self.features = model, iso, features

    def raw(self, X: pd.DataFrame) -> np.ndarray:
        if len(X) <= 64:   # serving path: skip the sklearn-wrapper overhead (~10 ms a call for XGBoost)
            fast = _fast_proba(self.model, X[self.features])
            if fast is not None:
                return fast
        return self.model.predict_proba(X[self.features])[:, 1]

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        return self.iso.predict(self.raw(X))


def fit_calibrated(name: str, train: pd.DataFrame, valid: pd.DataFrame, features: list[str] | None = None,
                   seed: int = 0, n_estimators: int = 200) -> CalibratedGBM:
    features = features or FEATURE_NAMES
    y = train["label_is_fraud"].to_numpy(dtype=int)
    pos = max(int(y.sum()), 1)
    model = make_model(name, pos_weight=(len(y) - pos) / pos, seed=seed, n_estimators=n_estimators)
    model.fit(train[features], y)
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0)
    raw = model.predict_proba(valid[features])[:, 1]
    iso.fit(raw, valid["label_is_fraud"].to_numpy(dtype=int))
    return CalibratedGBM(model, iso, features)


def select_best(valid_pr_auc: dict[str, float]) -> str:
    """Name of the model with the highest validation PR-AUC (ties: first in ``MODELS`` order)."""
    if not valid_pr_auc:
        raise ValueError("no models to choose from")
    return max(valid_pr_auc, key=lambda k: (valid_pr_auc[k], -MODELS.index(k) if k in MODELS else 0))


def train_all(feats: pd.DataFrame, models: tuple[str, ...] = MODELS, train_days: int = 42,
              valid_days: int = 7, n_estimators: int = 200, tracking_uri: str | None = None,
              out_dir: str | Path | None = None, seed: int = 0) -> dict[str, dict[str, float]]:
    """Train each model, calibrate on validation, evaluate on test, log to MLflow. Returns test metrics."""
    train, valid, test = time_split(feats, train_days, valid_days)
    results: dict[str, dict[str, float]] = {}
    uri = tracking_uri or os.environ.get("MLFLOW_TRACKING_URI") or "file:./mlruns"
    os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE", "true")  # local mlruns/ is fine for dev
    import mlflow
    mlflow.set_tracking_uri(uri)
    mlflow.set_experiment("riskaura-gbm")
    for name in models:
        with mlflow.start_run(run_name=name):
            cal = fit_calibrated(name, train, valid, seed=seed, n_estimators=n_estimators)
            yt = test["label_is_fraud"].to_numpy(dtype=int)
            metrics = evaluate(yt, cal.predict_proba(test))
            raw_metrics = evaluate(yt, cal.raw(test))
            metrics["pr_auc_uncalibrated"] = raw_metrics["pr_auc"]
            metrics["valid_pr_auc"] = evaluate(valid["label_is_fraud"].to_numpy(dtype=int),
                                               cal.predict_proba(valid))["pr_auc"]
            mlflow.log_params({"model": name, "n_estimators": n_estimators, "train_rows": len(train),
                               "valid_rows": len(valid), "test_rows": len(test), "seed": seed})
            mlflow.log_metrics(metrics)
            results[name] = metrics
            if out_dir:
                import joblib
                Path(out_dir).mkdir(parents=True, exist_ok=True)
                joblib.dump(cal, Path(out_dir) / f"{name}.joblib")
    return results


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", required=True, help="simulator output dir")
    ap.add_argument("--models", nargs="+", default=list(MODELS), choices=MODELS)
    ap.add_argument("--out", default="models")
    args = ap.parse_args()
    accounts = pd.read_parquet(Path(args.data) / "accounts.parquet")
    feats = build_features(load_transactions(args.data), accounts)
    res = train_all(feats, tuple(args.models), out_dir=args.out)
    print(json.dumps(res, indent=2))
    print(f"selected by validation PR-AUC: {select_best({k: v['valid_pr_auc'] for k, v in res.items()})}")


if __name__ == "__main__":
    main()
