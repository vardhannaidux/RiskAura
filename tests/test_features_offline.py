import fakeredis
import numpy as np
import pandas as pd
import pytest

from ml.features_offline import build_features, load_transactions, to_epoch_ms
from services.feature.features import FEATURE_NAMES, OnlineFeatureStore
from simulator import SimConfig, Simulator


@pytest.fixture(scope="module")
def data():
    sim = Simulator(SimConfig(n_users=1_500, days=2, seed=11))
    txns = pd.concat([sim.day(0), sim.day(1)], ignore_index=True)
    return txns, sim.accounts()


def test_online_offline_parity(data):
    txns, accounts = data
    off = build_features(txns, accounts).set_index("txn_id")
    store = OnlineFeatureStore(fakeredis.FakeRedis(decode_responses=True))
    store.register_accounts(list(zip(accounts["account_id"], to_epoch_ms(accounts["created_at"]).tolist(),
                                     strict=True)))
    rows = txns.copy()
    rows["event_time"] = to_epoch_ms(rows["event_time"])
    rows = rows.sort_values("event_time", kind="stable")
    sample = rows.head(1500).to_dict("records")
    for r in sample:
        r["amount"] = float(r["amount"])
        online = store.compute_and_update(r)
        exp = off.loc[r["txn_id"], FEATURE_NAMES]
        got = pd.Series(online)[FEATURE_NAMES]
        np.testing.assert_allclose(got.to_numpy(float), exp.to_numpy(float), rtol=1e-6, atol=1e-6,
                                   err_msg=f"{r['txn_id']}: {(got - exp).abs().idxmax()}")


def test_columns_and_no_future_leak(data):
    txns, accounts = data
    full = build_features(txns, accounts)
    assert set(FEATURE_NAMES) <= set(full.columns)
    cut = full["event_time"].iloc[len(full) // 2]
    part = build_features(txns[txns["event_time"] <= cut], accounts)
    a = full.set_index("txn_id").loc[part["txn_id"], FEATURE_NAMES]
    b = part.set_index("txn_id")[FEATURE_NAMES]
    np.testing.assert_allclose(a.to_numpy(float), b.to_numpy(float), atol=1e-9)


def test_load_transactions(tmp_path, data):
    txns, _ = data
    (tmp_path / "transactions").mkdir()
    txns.to_parquet(tmp_path / "transactions" / "day=2026-09-01.parquet")
    assert len(load_transactions(tmp_path)) == len(txns)
