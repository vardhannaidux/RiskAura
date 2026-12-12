import zlib

import fakeredis
import numpy as np
import pandas as pd
import pytest

from ml import skew
from ml.skew import check_skew, compare
from services.feature.features import FEATURE_NAMES, OnlineFeatureStore
from simulator import SimConfig, Simulator


@pytest.fixture(scope="module")
def data():
    sim = Simulator(SimConfig(n_users=800, days=2, seed=21))
    txns = pd.concat([sim.day(0), sim.day(1)], ignore_index=True)
    return txns, sim.accounts()


def _frame(n: int = 300, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    f = pd.DataFrame({name: rng.normal(size=n) for name in FEATURE_NAMES}, index=[f"T{i}" for i in range(n)])
    f.index.name = "txn_id"
    return f


def test_identical_frames_have_zero_mismatch():
    f = _frame()
    r = compare(f, f.copy())
    assert r.n_sampled == 300 and r.passed
    assert all(v == 0.0 for v in r.mismatch_rate.values())


def test_mismatch_rate_is_counted_per_feature_and_tolerance_applies():
    off = _frame()
    on = off.copy()
    on.iloc[:6, on.columns.get_loc("amount_vs_ewma")] += 1.0     # 6 of 300 rows = 2%
    r = compare(on, off, tolerance=0.01)
    assert r.mismatch_rate["amount_vs_ewma"] == pytest.approx(0.02)
    assert r.worst == ("amount_vs_ewma", pytest.approx(0.02)) and not r.passed
    assert compare(on, off, tolerance=0.05).passed


def test_nan_matches_nan_and_missing_ids_are_ignored():
    off = _frame(20)
    on = off.copy()
    off.iloc[0, 0] = np.nan
    on.iloc[0, 0] = np.nan
    on = on.drop(index=["T5"])
    r = compare(on, off)
    assert r.n_sampled == 19 and r.mismatch_rate[FEATURE_NAMES[0]] == 0.0


def test_check_skew_passes_on_real_pipeline(data):
    txns, accounts = data
    r = check_skew(txns, accounts, fakeredis.FakeRedis(decode_responses=True), sample_size=200, seed=1)
    assert r.n_sampled == 200 and r.passed
    assert r.worst[1] == 0.0


class _BrokenStore(OnlineFeatureStore):
    """Simulates a serving bug: one feature drifts from the offline definition for 10% of rows."""

    def compute(self, txn):
        feats = super().compute(txn)
        if zlib.crc32(txn["txn_id"].encode()) % 10 == 0:
            feats["amount_vs_ewma"] = feats["amount_vs_ewma"] * 1.5
        return feats


def test_check_skew_fails_for_a_broken_online_feature(data, monkeypatch):
    txns, accounts = data
    monkeypatch.setattr(skew, "OnlineFeatureStore", _BrokenStore)
    r = check_skew(txns, accounts, fakeredis.FakeRedis(decode_responses=True), sample_size=300, seed=1)
    assert not r.passed
    name, rate = r.worst
    assert name == "amount_vs_ewma" and rate > 0.05


def test_report_serialises_to_strict_json():
    import json

    r = compare(_frame(50), _frame(50, seed=3), tolerance=0.5)
    data = json.loads(json.dumps(r.as_dict(), allow_nan=False))
    assert isinstance(data["passed"], bool)
    assert set(data["mismatch_rate"]) == set(FEATURE_NAMES)
