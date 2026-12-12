import numpy as np
import pandas as pd
import pytest

from ml.features_offline import build_features
from ml.train_gbm import evaluate, fit_calibrated, time_split
from simulator import SimConfig, Simulator
from simulator.camouflage import apply_camouflage

BASE = SimConfig().scenario_rates


def _users() -> pd.DataFrame:
    return pd.DataFrame({"user_id": ["U1", "U2"], "avg_amount": [50.0, 50.0], "active_hour": [15.0, 15.0],
                         "device_id": ["DEV_U1", "DEV_U2"]})


def _mules() -> pd.DataFrame:
    return pd.DataFrame({"mule_id": ["NEW", "OLD"], "vpa": ["n@ybl", "o@ybl"],
                         "created_at": [pd.Timestamp("2026-09-01"), pd.Timestamp("2026-01-01")]})


def _fraud(n: int = 400) -> pd.DataFrame:
    rng = np.random.default_rng(0)
    base = pd.Timestamp("2026-10-01")
    rows = pd.DataFrame({
        "txn_id": [f"F{i}" for i in range(n)],
        "event_time": base + pd.to_timedelta(np.sort(rng.integers(0, 3600 * 3, n)), unit="s"),
        "payer_id": ["U1" if i % 2 == 0 else "U2" for i in range(n)],
        "payer_vpa": "x", "payee_id": "NEW", "payee_vpa": "n@ybl", "payee_type": "PERSON",
        "amount": 40_000.0, "txn_type": "P2P", "channel": "INTENT", "device_id": "DF0000001",
        "label_is_fraud": True, "label_scenario": "account_takeover",
        "incident_id": [f"inc{i // 10}" for i in range(n)],
    })
    return rows


def test_zero_camouflage_is_identity():
    f = _fraud(50)
    pd.testing.assert_frame_equal(apply_camouflage(f, 0.0, np.random.default_rng(1), _users(), _mules()), f)


def test_full_camouflage_mimics_victim_profile():
    single = _fraud().assign(incident_id=lambda d: d["txn_id"])  # one-hop incidents: no spreading
    out = apply_camouflage(single, 1.0, np.random.default_rng(1), _users(), _mules())
    assert (out["channel"] == "APP").all()
    assert (out["device_id"] == out["payer_id"].map({"U1": "DEV_U1", "U2": "DEV_U2"})).all()
    assert (out["payee_id"] == "OLD").all()                       # aged mule only
    assert out["amount"].median() == pytest.approx(50.0, rel=0.4)   # near the victim's usual amount
    hours = out["event_time"].dt.hour
    assert hours.between(9, 21).mean() > 0.9                      # victim's active hour (15h) +/- 6h


def test_legitimate_rows_untouched():
    f = _fraud(60)
    f["label_is_fraud"] = False
    pd.testing.assert_frame_equal(apply_camouflage(f, 1.0, np.random.default_rng(2), _users(), _mules()), f)


def test_hops_spread_over_longer_gaps_within_incident():
    f = _fraud(200)
    span = lambda d: (d.groupby("incident_id")["event_time"].agg(lambda t: t.max() - t.min())
                      .mean().total_seconds())
    flat = apply_camouflage(f, 0.0, np.random.default_rng(3), _users(), _mules())
    spread = apply_camouflage(f, 1.0, np.random.default_rng(3), _users(), _mules())
    assert span(spread) > span(flat) * 2
    assert (spread["event_time"].dt.normalize() == pd.Timestamp("2026-10-01")).all()  # stays in its day


def test_pr_auc_falls_as_camouflage_rises():
    prs = {}
    for c in (0.0, 1.0):
        cfg = SimConfig(n_users=4_000, days=28, seed=3, camouflage=c,
                        scenario_rates={k: v * 8 for k, v in BASE.items()})
        sim = Simulator(cfg)
        feats = build_features(pd.concat([sim.day(d) for d in range(28)], ignore_index=True), sim.accounts())
        tr, va, te = time_split(feats, 18, 5)
        cal = fit_calibrated("xgboost", tr, va, n_estimators=60)
        prs[c] = evaluate(te["label_is_fraud"].to_numpy(dtype=int), cal.predict_proba(te))["pr_auc"]
    assert prs[1.0] < prs[0.0] - 0.03, prs


def test_camouflage_setting_flows_through_simulator():
    sim = Simulator(SimConfig(n_users=800, days=2, seed=5, camouflage=1.0,
                              scenario_rates={"account_takeover": 30.0}))
    df = sim.inject("account_takeover", day_idx=0, count=20)
    fraud = df[df["label_is_fraud"]]
    assert len(fraud) > 0 and (fraud["channel"] == "APP").all()
