import numpy as np
import pandas as pd
import pytest

from ml.features_offline import build_features
from ml.train_gbm import MODELS, recall_at_review_rate, time_split, train_all
from simulator import SimConfig, Simulator


@pytest.fixture(scope="module")
def feats():
    sim = Simulator(SimConfig(n_users=1_500, days=10, seed=5,
                              scenario_rates={"velocity_burst": 30.0, "impossible_travel": 30.0,
                                              "upi_pin_testing": 30.0}))
    txns = pd.concat([d for _, d in sim.run()], ignore_index=True)
    return build_features(txns, sim.accounts())


def test_time_split_is_ordered(feats):
    tr, va, te = time_split(feats, train_days=6, valid_days=2)
    assert len(tr) and len(va) and len(te)
    assert tr["event_time"].max() < va["event_time"].min() <= va["event_time"].max() < te["event_time"].min()


def test_recall_at_review_rate():
    y = np.array([1, 0, 0, 0, 1, 0, 0, 0, 0, 0])
    s = np.array([0.9, 0.1, 0.2, 0.1, 0.3, 0.0, 0.0, 0.0, 0.0, 0.0])
    assert recall_at_review_rate(y, s, 0.1) == 0.5
    assert recall_at_review_rate(y, s, 0.3) == 1.0


def test_train_all_small(feats, tmp_path):
    res = train_all(feats, ("lightgbm", "xgboost", "catboost"), train_days=6, valid_days=2, n_estimators=30,
                    tracking_uri=f"file:{tmp_path / 'mlruns'}", out_dir=tmp_path / "models")
    assert set(res) == set(MODELS)
    for m in res.values():
        assert 0 <= m["pr_auc"] <= 1 and "recall_at_1pct" in m
    assert res["lightgbm"]["pr_auc"] > 0.1
    assert (tmp_path / "models" / "lightgbm.joblib").exists()
