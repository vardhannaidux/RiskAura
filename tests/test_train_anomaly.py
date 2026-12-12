import numpy as np
import pandas as pd
import pytest

from ml.features_offline import build_features
from ml.train_anomaly import AutoencoderLayer, IForestLayer, recall_by_scenario, unseen_fraud_experiment
from simulator import SimConfig, Simulator


@pytest.fixture(scope="module")
def feats():
    rates = {"velocity_burst": 20.0, "impossible_travel": 20.0, "synthetic_identity": 20.0,
             "dormant_account_revival": 20.0}
    sim = Simulator(SimConfig(n_users=1_500, days=8, seed=9, scenario_rates=rates))
    return build_features(pd.concat([d for _, d in sim.run()], ignore_index=True), sim.accounts())


def test_layers_score_fraud_higher(feats):
    legit = feats[~feats["label_is_fraud"]]
    fraud = feats[feats["label_is_fraud"]]
    assert len(fraud) > 0
    for layer in (IForestLayer(n_estimators=50).fit(legit), AutoencoderLayer(epochs=5).fit(legit)):
        s_l, s_f = layer.score(legit.head(500)), layer.score(fraud)
        assert np.isfinite(s_l).all() and np.isfinite(s_f).all()
        assert np.median(s_f) > np.median(s_l)


def test_recall_by_scenario():
    df = pd.DataFrame({"label_is_fraud": [True, True, False, False], "label_scenario": ["a", "a", "", ""]})
    r = recall_by_scenario(df, np.array([0.9, 0.1, 0.2, 0.0]), ("a", "b"), review_rate=0.25)
    assert r["a"] == 0.5 and np.isnan(r["b"])


def test_unseen_experiment(feats):
    res = unseen_fraud_experiment(feats, train_days=5, valid_days=1, n_estimators=30, ae_epochs=3,
                                  review_rate=0.02)
    assert set(res) == {"gbm", "isolation_forest", "autoencoder"}
    assert set(res["gbm"]) == {"synthetic_identity", "dormant_account_revival"}
