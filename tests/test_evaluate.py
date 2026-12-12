from pathlib import Path

import numpy as np

from ml.evaluate import SEED_RULES, decision_costs, run, to_markdown, to_unit
from simulator.config import SimConfig


def test_to_unit_is_percentile_of_reference():
    ref = np.array([1.0, 2.0, 3.0, 4.0])
    assert to_unit(ref, np.array([0.0, 2.0, 10.0])).tolist() == [0.0, 0.5, 1.0]


def test_decision_costs_approve_all_misses_all_fraud():
    y = np.array([True, False, False])
    amt = np.array([1000.0, 10.0, 10.0])
    c = decision_costs(y, amt, np.zeros(3), 1.1, 1.1)
    assert c["cost_inr"] == 1000.0 and c["fraud_caught_pct"] == 0.0 and c["review_rate"] == 0.0


def test_seed_rules_match_schema_sql():
    sql = Path("db/init/001_schema.sql").read_text(encoding="utf-8")
    for r in SEED_RULES:
        assert f"'{r['rule_id']}','{r['name']}'" in sql


def test_small_end_to_end_report():
    base = SimConfig().scenario_rates
    cfg = SimConfig(n_users=1_500, days=56, seed=3, scenario_rates={k: v * 8 for k, v in base.items()})
    res = run(cfg, n_estimators=20, ae_epochs=2, gnn=False, log=lambda _m: None)
    assert res["data"]["fraud"] > 0 and res["split"]["test_fraud"] > 0
    assert set(res["layers"]) >= {"rules", "gbm_lightgbm", "isolation_forest", "autoencoder"}
    # T39: the combiner's GBM is the one with the best validation PR-AUC, and the GBM sees graph features
    gbm_valid = {m: res["layers"][f"gbm_{m}"]["valid_pr_auc"] for m in ("lightgbm", "xgboost", "catboost")}
    assert res["gbm_selected"] == max(gbm_valid, key=gbm_valid.get)
    # combined engine must beat approving everything on cost
    assert res["combined"]["test"]["cost_inr"] < res["baselines"]["approve_all"]["cost_inr"]
    md = to_markdown(res)
    assert "## Per layer" in md and "combined engine" in md and "nan" not in md.lower().replace("n/a", "")
