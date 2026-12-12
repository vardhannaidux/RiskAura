import numpy as np
import pandas as pd
import pytest

from ml.features_offline import build_features
from ml.graph import UNREACHABLE
from ml.graph_features import GRAPH_COLUMNS, graph_feature_frame
from ml.train_gbm import fit_calibrated, select_best, time_split
from services.feature.features import FEATURE_NAMES
from simulator import SimConfig, Simulator


def _txns(rows: list[tuple[str, str, str, float, bool]]) -> pd.DataFrame:
    """(day, payer, payee, amount, fraud) rows, time-sorted by construction."""
    df = pd.DataFrame(rows, columns=["day", "payer_id", "payee_id", "amount", "label_is_fraud"])
    df["event_time"] = pd.to_datetime(df["day"]) + pd.to_timedelta(np.arange(len(df)), unit="s")
    df["txn_id"] = [f"T{i}" for i in range(len(df))]
    return df.drop(columns="day")


def test_history_is_strictly_earlier_days_only():
    # day 1: A pays M (M is a known mule after a fraud label on day 1)
    # day 2: B pays M. B has no earlier history, so no features may come from day 2 itself.
    df = _txns([
        ("2026-01-01", "A", "M", 100.0, True),
        ("2026-01-02", "B", "M", 50.0, False),
        ("2026-01-02", "C", "M", 60.0, False),
    ])
    g = graph_feature_frame(df)
    day2 = g.iloc[1:]
    assert (day2["payer_in_degree"] == 0).all() and (day2["payer_out_degree"] == 0).all()
    assert (day2["payee_in_degree"] == 1).all()          # only A->M from day 1 counts
    assert (day2["payee_dist_to_known_mule"] == 0).all()  # M itself is the known mule
    assert g.iloc[0]["payee_dist_to_known_mule"] == UNREACHABLE  # nothing before the first day


def test_known_mule_distance_uses_only_earlier_fraud_labels():
    df = _txns([
        ("2026-01-01", "A", "X", 10.0, True),   # X is a confirmed mule from day 1 on
        ("2026-01-02", "X", "Y", 10.0, False),
        ("2026-01-03", "Y", "Z", 10.0, False),
        ("2026-01-04", "Q", "Q", 1.0, False),
    ])
    g = graph_feature_frame(df)
    assert g.iloc[1]["payer_dist_to_known_mule"] == 0.0          # X itself is the known mule
    assert g.iloc[2]["payer_dist_to_known_mule"] == 1.0          # Y is one hop from X (X->Y on day 2)
    assert g.iloc[2]["payee_dist_to_known_mule"] == UNREACHABLE  # Z is not in the graph yet
    df["label_is_fraud"] = False
    g = graph_feature_frame(df)                                  # no labels -> nothing is known
    assert (g["payer_dist_to_known_mule"] == UNREACHABLE).all()


def test_flow_through_is_out_over_in_amount():
    df = _txns([
        ("2026-01-01", "A", "X", 300.0, False),
        ("2026-01-02", "X", "B", 200.0, False),
        ("2026-01-03", "C", "X", 1.0, False),
    ])
    g = graph_feature_frame(df)
    # day 3 payer C is new (no flow); payee X before day 3 has in 300 and out 200
    assert g.iloc[2]["payee_flow_through"] == pytest.approx(200.0 / 300.0)
    assert g.iloc[2]["payee_in_degree"] == 1 and g.iloc[2]["payee_out_degree"] == 1


def test_pagerank_positive_for_known_accounts():
    df = _txns([
        ("2026-01-01", "A", "X", 10.0, False),
        ("2026-01-02", "B", "X", 10.0, False),
        ("2026-01-03", "X", "C", 10.0, False),
    ])
    g = graph_feature_frame(df)
    assert g.iloc[2]["payer_pagerank"] > 0          # X is in the history graph (A->X, B->X)
    assert g.iloc[2]["payee_pagerank"] == 0.0      # C has not been seen before day 3


def test_graph_flag_adds_columns_and_keeps_online_features():
    sim = Simulator(SimConfig(n_users=600, days=3, seed=4))
    txns = pd.concat([sim.day(d) for d in range(3)], ignore_index=True)
    plain = build_features(txns, sim.accounts())
    with_graph = build_features(txns, sim.accounts(), graph=True)
    assert list(plain.columns) == [c for c in with_graph.columns if c not in GRAPH_COLUMNS]
    assert set(GRAPH_COLUMNS) <= set(with_graph.columns) and len(GRAPH_COLUMNS) == 10
    assert np.isfinite(with_graph[GRAPH_COLUMNS].to_numpy(float)).all()
    assert FEATURE_NAMES == [c for c in plain.columns if c in FEATURE_NAMES]


def test_select_best_uses_validation_pr_auc_and_breaks_ties_by_order():
    assert select_best({"lightgbm": 0.36, "xgboost": 0.99, "catboost": 0.5}) == "xgboost"
    assert select_best({"lightgbm": 0.5, "xgboost": 0.5}) == "lightgbm"
    with pytest.raises(ValueError):
        select_best({})


def test_lightgbm_learns_rare_fraud_without_class_weight():
    sim = Simulator(SimConfig(n_users=3_000, days=14, seed=9, scenario_rates={
        "velocity_burst": 30.0, "impossible_travel": 30.0, "upi_pin_testing": 30.0}))
    feats = build_features(pd.concat([sim.day(d) for d in range(14)], ignore_index=True), sim.accounts())
    tr, va, _ = time_split(feats, 10, 2)
    cal = fit_calibrated("lightgbm", tr, va, n_estimators=60)
    assert cal.model.get_params().get("scale_pos_weight") is None  # no class weight (see make_model)
