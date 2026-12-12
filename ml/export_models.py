"""Train and export the artifacts the scoring service loads from MODEL_DIR (default ./models).

Writes ``gbm.joblib`` (calibrated GBM chosen by validation PR-AUC), ``anomaly.joblib`` (Isolation
Forest mapped to [0, 1]), ``rules.json`` (seed rules) and ``meta.json`` (metrics, data size).

    python -m ml.export_models --users 5000 --days 35 --out models
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

import numpy as np

from ml.evaluate import SEED_RULES, simulate
from ml.features_offline import build_features
from ml.serving import PercentileAnomaly
from ml.train_anomaly import IForestLayer
from ml.train_gbm import evaluate, fit_calibrated, time_split
from simulator.config import SimConfig


def export(cfg: SimConfig, out: str | Path, candidates: tuple[str, ...] = ("lightgbm", "xgboost"),
           n_estimators: int = 200, log=print) -> dict[str, Any]:
    import joblib

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    txns, accounts = simulate(cfg, log)
    feats = build_features(txns, accounts)
    valid_days = 7
    train, valid, test = time_split(feats, cfg.days - 2 * valid_days, valid_days)
    yv = valid["label_is_fraud"].to_numpy(dtype=int)
    yt = test["label_is_fraud"].to_numpy(dtype=int)

    best, best_name, scores = None, "", {}
    for name in candidates:
        cal = fit_calibrated(name, train, valid, n_estimators=n_estimators, seed=cfg.seed)
        scores[name] = {"valid": evaluate(yv, cal.raw(valid)), "test": evaluate(yt, cal.predict_proba(test))}
        log(f"  {name}: valid PR-AUC {scores[name]['valid']['pr_auc']:.3f}")
        if best is None or scores[name]["valid"]["pr_auc"] > scores[best_name]["valid"]["pr_auc"]:
            best, best_name = cal, name

    legit_train = train[train["label_is_fraud"] == 0]
    iforest = IForestLayer(seed=cfg.seed).fit(legit_train)
    anomaly = PercentileAnomaly(iforest, iforest.score(valid[valid["label_is_fraud"] == 0]))

    joblib.dump(best, out / "gbm.joblib")
    joblib.dump(anomaly, out / "anomaly.joblib")
    (out / "rules.json").write_text(json.dumps(SEED_RULES, indent=2), encoding="utf-8")
    meta = {
        "gbm": best_name, "candidates": scores,
        "anomaly_test": evaluate(yt, anomaly.score(test)),
        "data": {"users": cfg.n_users, "days": cfg.days, "rows": len(feats),
                 "fraud": int(feats["label_is_fraud"].sum()), "seed": cfg.seed},
        "exported_at": int(time.time()), "seconds": round(time.time() - t0, 1),
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=2, default=float), encoding="utf-8")
    return meta


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--users", type=int, default=5_000)
    ap.add_argument("--days", type=int, default=35)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--trees", type=int, default=200)
    ap.add_argument("--fraud-x", type=float, default=1.0, help="multiply every scenario rate (small runs)")
    ap.add_argument("--out", default="models")
    a = ap.parse_args()
    base = SimConfig().scenario_rates
    cfg = SimConfig(n_users=a.users, days=a.days, seed=a.seed,
                    scenario_rates={k: v * a.fraud_x for k, v in base.items()})
    meta = export(cfg, a.out, n_estimators=a.trees)
    print(json.dumps({k: meta[k] for k in ("gbm", "data", "seconds")}, default=float))


if __name__ == "__main__":
    np.seterr(all="ignore")
    main()
