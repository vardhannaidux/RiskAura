"""Stage commands for the DVC pipeline (``dvc.yaml``): features -> train -> evaluate.

Each stage reads files and writes files, so DVC can cache and reproduce it:
  python -m ml.pipeline features --data data/simulated --out data/processed/features.parquet --graph true
  python -m ml.pipeline train    --features data/processed/features.parquet --model-out data/models/lightgbm.joblib \
                                 --metrics-out reports/train/metrics.json --model lightgbm
  python -m ml.pipeline evaluate --features data/processed/features.parquet --model data/models/lightgbm.joblib \
                                 --metrics-out reports/eval/metrics.json
The simulate stage is ``python -m simulator.cli generate`` (see dvc.yaml). Hyperparameters live in params.yaml.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import pandas as pd

from ml.quality import assert_quality, run_checks
from ml.retrain import evaluate_step, expected_cost
from ml.train_gbm import evaluate, fit_calibrated, time_split


def _bool(text: str) -> bool:
    if text.lower() in {"true", "1", "yes"}:
        return True
    if text.lower() in {"false", "0", "no"}:
        return False
    raise argparse.ArgumentTypeError(f"expected true/false, got {text!r}")


def build_features_stage(data_dir: str | Path, out: str | Path, graph: bool) -> dict[str, Any]:
    from ml.features_offline import build_features, load_transactions

    data = Path(data_dir)
    accounts = pd.read_parquet(data / "accounts.parquet")
    txns = load_transactions(data)
    report = assert_quality(run_checks(txns, accounts))
    feats = build_features(txns, accounts, graph=graph)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    feats.to_parquet(out, index=False)
    return {"rows": len(feats), "graph": graph, "checks": [c.name for c in report.results]}


def train_stage(features: str | Path, model_out: str | Path, metrics_out: str | Path, model: str,
                train_days: int, valid_days: int, trees: int, seed: int) -> dict[str, Any]:
    import joblib

    feats = pd.read_parquet(features)
    train, valid, test = time_split(feats, train_days, valid_days)
    cal = fit_calibrated(model, train, valid, seed=seed, n_estimators=trees)
    yv = valid["label_is_fraud"].to_numpy(dtype=int)
    metrics = {
        "model": model, "rows": {"train": len(train), "valid": len(valid), "test": len(test)},
        "valid": evaluate(yv, cal.predict_proba(valid)),
        "test": evaluate(test["label_is_fraud"].to_numpy(dtype=int), cal.predict_proba(test)),
    }
    Path(model_out).parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(cal, model_out)
    Path(metrics_out).parent.mkdir(parents=True, exist_ok=True)
    Path(metrics_out).write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


def evaluate_stage(features: str | Path, model: str | Path, metrics_out: str | Path,
                   train_days: int, valid_days: int) -> dict[str, Any]:
    import joblib

    feats = pd.read_parquet(features)
    _, _, test = time_split(feats, train_days, valid_days)
    cal = joblib.load(model)
    metrics = {"test": evaluate_step(cal, test), "expected_cost_inr": expected_cost(cal, test),
               "test_rows": len(test), "test_fraud": int(test["label_is_fraud"].sum())}
    Path(metrics_out).parent.mkdir(parents=True, exist_ok=True)
    Path(metrics_out).write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="ml.pipeline", description="DVC stage commands")
    sub = p.add_subparsers(dest="stage", required=True)

    f = sub.add_parser("features")
    f.add_argument("--data", required=True)
    f.add_argument("--out", required=True)
    f.add_argument("--graph", type=_bool, default=True)

    t = sub.add_parser("train")
    t.add_argument("--features", required=True)
    t.add_argument("--model-out", required=True)
    t.add_argument("--metrics-out", required=True)
    t.add_argument("--model", default="lightgbm", choices=["lightgbm", "xgboost", "catboost"])
    t.add_argument("--train-days", type=int, default=42)
    t.add_argument("--valid-days", type=int, default=7)
    t.add_argument("--trees", type=int, default=200)
    t.add_argument("--seed", type=int, default=0)

    e = sub.add_parser("evaluate")
    e.add_argument("--features", required=True)
    e.add_argument("--model", required=True)
    e.add_argument("--metrics-out", required=True)
    e.add_argument("--train-days", type=int, default=42)
    e.add_argument("--valid-days", type=int, default=7)

    args = p.parse_args(argv)
    if args.stage == "features":
        out = build_features_stage(args.data, args.out, args.graph)
    elif args.stage == "train":
        out = train_stage(args.features, args.model_out, args.metrics_out, args.model, args.train_days,
                          args.valid_days, args.trees, args.seed)
    else:
        out = evaluate_stage(args.features, args.model, args.metrics_out, args.train_days, args.valid_days)
    print(json.dumps(out, indent=2, default=float))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
