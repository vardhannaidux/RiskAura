import pandas as pd
import pytest

from ml.gnn import GraphSageMuleModel, node_table, time_respecting_eval
from simulator import SimConfig, Simulator


@pytest.fixture(scope="module")
def world():
    sim = Simulator(SimConfig(n_users=3_000, days=6, seed=4,
                              scenario_rates={"mule_ring_layering": 60.0, "cash_out_fan_out": 40.0}))
    return pd.concat([d for _, d in sim.run()], ignore_index=True), sim.accounts()


def test_node_table_shapes(world):
    txns, _ = world
    feats, ei = node_table(txns.head(2000))
    assert ei.shape[0] == 2 and ei.max() < len(feats)
    assert not feats.isna().any().any()


def test_time_respecting_precision_beats_base_rate(world):
    txns, accounts = world
    res = time_respecting_eval(txns, accounts, k=20, epochs=60)
    assert 0 <= res["precision_at_k"] <= 1
    assert res["precision_at_k"] > res["base_rate"]


def test_predict_is_probability(world):
    txns, accounts = world
    m = GraphSageMuleModel(epochs=5).fit(txns.head(5000), accounts.set_index("account_id")["is_mule"])
    p = m.predict(txns.tail(3000))
    assert ((p >= 0) & (p <= 1)).all() and len(p) > 100
