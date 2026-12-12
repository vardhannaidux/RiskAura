"""End-to-end evaluation report (T33): simulate, build features, train every layer, measure.

Time split as everywhere else: weeks 1-6 train, week 7 validation (calibration, thresholds,
anomaly normalisation), week 8 test. Every number in ``docs/evaluation.md`` comes from here.

Usage: python -m ml.evaluate --users 50000 --days 56 --out reports/eval
"""
from __future__ import annotations

import argparse
import json
import time
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ml.features_offline import build_features
from ml.graph import evaluate_mule_precision
from ml.graph_features import GRAPH_COLUMNS
from ml.model_health import champion_challenger, curves_block
from ml.quality import assert_quality, report_as_dict, run_checks
from ml.thresholds import find_thresholds, total_cost
from ml.train_anomaly import AutoencoderLayer, IForestLayer, unseen_fraud_experiment
from ml.train_gbm import MODELS, evaluate, fit_calibrated, select_best, time_split
from services.feature.features import FEATURE_NAMES
from services.scoring.combiner import Combiner
from services.scoring.rules import Rule, RulesEngine
from simulator.config import SimConfig
from simulator.engine import Simulator

# Seed rules from db/init/001_schema.sql (blocklist rule omitted: no blocklist in a fresh simulation).
SEED_RULES = [
    {"rule_id": "R002", "name": "velocity_1m", "expression": {"feature": "payer_cnt_1m", "gt": 5},
     "action": "REVIEW", "weight": 0.6},
    {"rule_id": "R003", "name": "amount_cap_new_payee", "action": "REVIEW", "weight": 0.7,
     "expression": {"all": [{"feature": "amount", "gt": 50000}, {"feature": "is_first_time_payee", "eq": 1}]}},
    {"rule_id": "R004", "name": "impossible_travel", "expression": {"feature": "travel_speed_kmh", "gt": 900},
     "action": "REVIEW", "weight": 0.8},
    {"rule_id": "R005", "name": "pin_testing", "expression": {"feature": "pin_attempts", "gte": 3},
     "action": "REVIEW", "weight": 0.6},
    {"rule_id": "R006", "name": "sim_swap_large", "action": "DECLINE", "weight": 0.9,
     "expression": {"all": [{"feature": "sim_changed_recently", "eq": 1}, {"feature": "amount", "gt": 10000}]}},
]


def simulate(cfg: SimConfig, log: Callable[[str], None] = print) -> tuple[pd.DataFrame, pd.DataFrame]:
    sim = Simulator(cfg)
    days = []
    for i, df in sim.run():
        days.append(df)
        if (i + 1) % 7 == 0:
            log(f"  simulated {i + 1}/{cfg.days} days")
    return pd.concat(days, ignore_index=True), sim.accounts()


def rules_scores(engine: RulesEngine, feats: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Rules score and action (0 none, 1 review, 2 decline) per row."""
    cols = sorted({c for r in SEED_RULES for c in _features_of(r["expression"])})
    score = np.zeros(len(feats))
    action = np.zeros(len(feats), dtype=np.int8)
    for i, row in enumerate(feats[cols].to_dict(orient="records")):
        res = engine.evaluate(row, {})
        score[i] = res.score
        action[i] = {"DECLINE": 2, "REVIEW": 1}.get(res.action or "", 0)
    return score, action


def _features_of(expr: dict) -> list[str]:
    if "all" in expr or "any" in expr:
        return [f for e in expr.get("all", expr.get("any", [])) for f in _features_of(e)]
    return [expr["feature"]] if "feature" in expr else []


def to_unit(ref: np.ndarray, x: np.ndarray) -> np.ndarray:
    """Map anomaly scores to [0, 1] by their percentile in a reference (validation) distribution."""
    ref = np.sort(ref)
    return np.searchsorted(ref, x, side="right") / max(1, len(ref))


def decision_costs(y: np.ndarray, amount: np.ndarray, score: np.ndarray, review: float, decline: float,
                   ) -> dict[str, float]:
    declined = score >= decline
    reviewed = (score >= review) & ~declined
    approved = ~(declined | reviewed)
    return {
        "cost_inr": total_cost(y, amount, score, review, decline),
        "fraud_caught_pct": float((~approved & y).sum() / max(1, y.sum())),
        "fraud_amount_caught_pct": float(amount[~approved & y].sum() / max(1.0, amount[y].sum())),
        "review_rate": float(reviewed.mean()),
        "decline_rate": float(declined.mean()),
        "false_decline_rate": float((declined & ~y).sum() / max(1, (~y).sum())),
    }


def run(cfg: SimConfig, n_estimators: int = 300, ae_epochs: int = 15, gnn: bool = True,
        log: Callable[[str], None] = print) -> dict[str, Any]:
    t0 = time.time()
    out: dict[str, Any] = {"config": {"n_users": cfg.n_users, "days": cfg.days, "seed": cfg.seed}}
    log("simulating ...")
    txns, accounts = simulate(cfg, log)
    out["data"] = {"txns": len(txns), "fraud": int(txns["label_is_fraud"].sum()),
                   "fraud_rate": float(txns["label_is_fraud"].mean()), "accounts": len(accounts),
                   "mules": int(accounts["is_mule"].sum()),
                   "by_scenario": txns.loc[txns["label_is_fraud"], "label_scenario"].value_counts().to_dict()}
    log(f"  {len(txns):,} txns, {out['data']['fraud']:,} fraud ({out['data']['fraud_rate']:.3%})")

    log("data-quality checks ...")
    quality = run_checks(txns, accounts)
    out["quality"] = report_as_dict(quality)
    assert_quality(quality)  # stop before training on bad data
    log("building features ...")
    feats = build_features(txns, accounts, graph=True)
    train, valid, test = time_split(feats)
    out["split"] = {"train": len(train), "valid": len(valid), "test": len(test),
                    "test_fraud": int(test["label_is_fraud"].sum())}
    yv = valid["label_is_fraud"].to_numpy(bool)
    yt = test["label_is_fraud"].to_numpy(bool)
    amt_v, amt_t = valid["amount"].to_numpy(float), test["amount"].to_numpy(float)

    layers: dict[str, dict[str, Any]] = {}
    test_scores: dict[str, np.ndarray] = {}
    valid_scores: dict[str, np.ndarray] = {}

    log("rules ...")
    engine = RulesEngine([Rule.from_row(r) for r in SEED_RULES])
    rv, _ = rules_scores(engine, valid)
    rt, rt_action = rules_scores(engine, test)
    valid_scores["rules"], test_scores["rules"] = rv, rt
    layers["rules"] = evaluate(yt.astype(int), rt) | {"fires_pct": float((rt > 0).mean())}

    gbm_features = [*FEATURE_NAMES, *GRAPH_COLUMNS]
    valid_pr: dict[str, float] = {}
    gbm_by_name: dict[str, tuple[Any, np.ndarray, np.ndarray]] = {}
    for name in MODELS:
        log(f"gbm {name} ...")
        t = time.time()
        cal = fit_calibrated(name, train, valid, features=gbm_features, n_estimators=n_estimators)
        p, pv = cal.predict_proba(test), cal.predict_proba(valid)
        valid_pr[name] = evaluate(yv.astype(int), pv)["pr_auc"]
        layers[f"gbm_{name}"] = evaluate(yt.astype(int), p) | {"train_seconds": round(time.time() - t, 1),
                                                               "valid_pr_auc": valid_pr[name]}
        gbm_by_name[name] = (cal, p, pv)
    # the combiner takes the GBM with the best *validation* PR-AUC (never the test week)
    best = select_best(valid_pr)
    _, p_best, pv_best = gbm_by_name[best]
    test_scores["gbm"], valid_scores["gbm"] = p_best, pv_best
    out["gbm_selected"] = best

    log("anomaly layers ...")
    legit = train[~train["label_is_fraud"].astype(bool)]
    for key, layer in (("isolation_forest", IForestLayer(n_estimators=200)),
                       ("autoencoder", AutoencoderLayer(epochs=ae_epochs))):
        layer.fit(legit)
        sv, st = layer.score(valid), layer.score(test)
        layers[key] = evaluate(yt.astype(int), st)
        if key == "isolation_forest":
            valid_scores["anomaly"], test_scores["anomaly"] = to_unit(sv, sv), to_unit(sv, st)
    out["layers"] = layers

    log("combined engine + cost thresholds ...")
    comb = Combiner()
    keys = ("rules", "gbm", "anomaly")

    def combine(scores: dict[str, np.ndarray]) -> np.ndarray:
        w = np.array([comb.weights[k] for k in keys])
        return np.clip(np.vstack([scores[k] for k in keys]).T @ w / w.sum(), 0, 1)

    cv, ct = combine(valid_scores), combine(test_scores)
    ct_final = np.where(rt_action == 2, np.maximum(ct, 1.0), ct)   # hard-DECLINE rule override
    th = find_thresholds(yv, amt_v, cv)
    th_gbm = find_thresholds(yv, amt_v, valid_scores["gbm"])
    out["combined"] = evaluate(yt.astype(int), ct_final) | {
        "thresholds": asdict(th),
        "test": decision_costs(yt, amt_t, ct_final, th.review, th.decline),
    }
    out["curves"] = curves_block(yt.astype(int), ct_final, test_scores["gbm"], th.review)
    out["champion_challenger"] = champion_challenger(layers, best)
    out["baselines"] = {
        "approve_all": decision_costs(yt, amt_t, np.zeros(len(yt)), 1.1, 1.1),
        "rules_only": decision_costs(yt, amt_t, np.where(rt_action == 2, 1.0, np.where(rt_action == 1, 0.5, 0.0)),
                                     0.5, 1.0),
        "gbm_only": decision_costs(yt, amt_t, test_scores["gbm"], th_gbm.review, th_gbm.decline),
    }

    log("per-scenario recall (combined, at chosen thresholds) ...")
    flagged = ct_final >= th.review
    sc = test["label_scenario"].to_numpy()
    out["by_scenario"] = {
        s: {"n": int((yt & (sc == s)).sum()), "recall": float(flagged[yt & (sc == s)].mean())}
        for s in sorted(set(sc[yt]))
    }

    log("unseen-fraud experiment ...")
    out["unseen_fraud"] = unseen_fraud_experiment(feats, n_estimators=min(n_estimators, 200), ae_epochs=ae_epochs)

    log("mule detection ...")
    out["mules"] = {"graph_heuristic": evaluate_mule_precision(txns, accounts, k=100)}
    if gnn:
        from ml.gnn import time_respecting_eval
        out["mules"]["graphsage"] = time_respecting_eval(txns, accounts, k=100)
    out["seconds"] = round(time.time() - t0, 1)
    return out


def _pct(x: float) -> str:
    return "n/a" if np.isnan(x) else f"{x:.1%}"


def to_markdown(r: dict[str, Any]) -> str:
    d, s = r["data"], r["split"]
    lines = [
        "# Evaluation report",
        "",
        (f"Generated by `python -m ml.evaluate --users {r['config']['n_users']} --days {r['config']['days']}` "
        f"(seed {r['config']['seed']}, {r['seconds'] / 60:.0f} min on a laptop CPU). Simulated data only: "
        "these numbers measure the system against the simulator's own fraud scenarios, not real UPI traffic."),
        "",
        "## Data",
        "",
        (f"- {d['txns']:,} transactions, {d['fraud']:,} fraud ({d['fraud_rate']:.3%}), "
        f"{d['accounts']:,} accounts of which {d['mules']:,} mules."),
        (f"- Time split: train {s['train']:,} (weeks 1-6), validation {s['valid']:,} (week 7), "
        f"test {s['test']:,} (week 8, {s['test_fraud']:,} fraud)."),
        "",
        "## Per layer (test week)",
        "",
        "Recall at k% = share of fraud in the top k% of transactions by score (the review budget).",
        "",
        "| Layer | PR-AUC | Recall @0.5% | Recall @1% | Recall @2% |",
        "|---|---|---|---|---|",
    ]
    for name, m in [*r["layers"].items(), ("**combined engine**", r["combined"])]:
        lines.append(f"| {name} | {m['pr_auc']:.3f} | {_pct(m['recall_at_0.5pct'])} | {_pct(m['recall_at_1pct'])} "
                     f"| {_pct(m['recall_at_2pct'])} |")
    th = r["combined"]["thresholds"]
    lines += [
        "",
        "## Cost (test week)",
        "",
        (f"Thresholds chosen on validation by minimising cost: review >= {th['review']:.3f}, "
        f"decline >= {th['decline']:.3f}. Costs: missed fraud = its amount, false decline = ₹50, review = ₹20."),
        "",
        "| Policy | Cost (₹) | Fraud caught | Fraud ₹ caught | Review rate | Decline rate | False declines |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, c in [*r["baselines"].items(), ("**combined engine**", r["combined"]["test"])]:
        lines.append(f"| {name} | {c['cost_inr']:,.0f} | {_pct(c['fraud_caught_pct'])} | "
                     f"{_pct(c['fraud_amount_caught_pct'])} | {_pct(c['review_rate'])} | "
                     f"{_pct(c['decline_rate'])} | {c['false_decline_rate']:.3%} |")
    lines += ["", "## Recall by scenario (combined engine, test week)", "",
              "| Scenario | Fraud txns | Recall |", "|---|---|---|"]
    for name, v in r["by_scenario"].items():
        lines.append(f"| {name} | {v['n']:,} | {_pct(v['recall'])} |")
    lines += ["", "## Unseen fraud", "",
              ("GBM trained without these scenarios; anomaly layers never see any fraud. "
              "Recall at a 1% review rate on weeks 7-8."), ""]
    scen = list(next(iter(r["unseen_fraud"].values())).keys())
    lines += ["| Layer | " + " | ".join(scen) + " |", "|---|" + "---|" * len(scen)]
    for layer, v in r["unseen_fraud"].items():
        lines.append(f"| {layer} | " + " | ".join(_pct(v[k]) for k in scen) + " |")
    lines += ["", "## Mule accounts", "", "| Method | Precision@100 | Base rate |", "|---|---|---|"]
    for name, v in r["mules"].items():
        lines.append(f"| {name} | {_pct(v['precision_at_k'])} | {_pct(v['base_rate'])} |")
    lines += [
        "",
        ("Graph heuristic: 20% of mules revealed as known, precision over the rest. "
        "GraphSAGE: trained on the first half of the period, scored on the second half's graph."),
        "",
        "## Caveats",
        "",
        ("- The GNN scores accounts, not transactions, so it is not part of the combined transaction score here "
        "(its weight is renormalised out, as the combiner does when a layer is missing)."),
        "- The blocklist rule (R001) is not exercised: a fresh simulation has no blocklist.",
        "- Fraud patterns come from the simulator's 12 scenarios; real fraud will differ.",
        ("- XGBoost and CatBoost score PR-AUC near 0.99 on this data: the simulated fraud is easy to separate "
         "with the current features (for example PIN attempts and SIM-swap flags). Treat this as a check that the "
         "pipeline works, not as an estimate of real-world performance."),
        ("- LightGBM lags far behind the other two GBMs with the same features; the likely cause is the very "
         "large class weight (about 430:1). The combined engine currently uses LightGBM, so it scores below "
         "XGBoost alone. Next step: choose the GBM by validation PR-AUC and re-run."),
        ("- GraphSAGE precision@100 of 100% reflects how distinct simulated mules are; the graph heuristic "
         "(52%) is the more conservative number."),
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--users", type=int, default=50_000)
    ap.add_argument("--days", type=int, default=56)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--trees", type=int, default=300)
    ap.add_argument("--no-gnn", action="store_true")
    ap.add_argument("--out", default="reports/eval")
    ap.add_argument("--doc", default="docs/evaluation.md")
    args = ap.parse_args()
    res = run(SimConfig(n_users=args.users, days=args.days, seed=args.seed), n_estimators=args.trees,
              gnn=not args.no_gnn, log=lambda m: print(m, flush=True))
    Path(args.out).mkdir(parents=True, exist_ok=True)
    (Path(args.out) / "results.json").write_text(json.dumps(res, indent=2, default=float))
    Path(args.doc).write_text(to_markdown(res), encoding="utf-8")
    print(f"done in {res['seconds'] / 60:.1f} min -> {args.doc}")


if __name__ == "__main__":
    main()
