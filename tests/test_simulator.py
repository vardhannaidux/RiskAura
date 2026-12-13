import numpy as np
import pytest

from simulator import SCENARIOS, SimConfig, Simulator


@pytest.fixture(scope="module")
def sim():
    return Simulator(SimConfig(n_users=3_000, days=3, seed=7))


def test_every_scenario_produces_labelled_fraud(sim):
    assert len(SCENARIOS) == 12
    for name in SCENARIOS:
        df = sim.inject(name, count=2)
        fraud = df[df["label_is_fraud"]]
        assert len(fraud) > 0, name
        assert set(fraud["label_scenario"]) == {name}
        assert (df["amount"] > 0).all()


def test_day_is_sorted_and_clean(sim):
    df = sim.day(0)
    assert df["event_time"].is_monotonic_increasing
    assert df["txn_id"].is_unique
    for col in ["txn_id", "payer_id", "payee_id", "amount", "device_id"]:
        assert df[col].notna().all(), col
    rate = df["label_is_fraud"].mean()
    assert 0 < rate < 0.05


def test_reproducible():
    a = Simulator(SimConfig(n_users=1_000, days=1, seed=1)).day(0)
    b = Simulator(SimConfig(n_users=1_000, days=1, seed=1)).day(0)
    assert len(a) == len(b)
    assert np.allclose(a["amount"].to_numpy(), b["amount"].to_numpy())


def test_drift_lowers_fraud_amounts():
    cfg = SimConfig(n_users=2_000, days=30, seed=3, drift_start_day=0, drift_full_after_days=1)
    drifted = Simulator(cfg).inject("sim_swap_takeover", day_idx=5, count=30)
    base = Simulator(SimConfig(n_users=2_000, seed=3)).inject("sim_swap_takeover", count=30)
    assert drifted["amount"].mean() < base["amount"].mean()


def test_no_self_payments_across_seeds():
    """Regression: contacts could include the payer, producing payer == payee P2P rows."""
    from simulator.config import SimConfig as _Cfg
    from simulator.engine import Simulator as _Sim

    for seed in (25, 26, 29, 33):
        df = _Sim(_Cfg(n_users=2_000, days=1, seed=seed)).day(0)
        assert not (df["payer_id"] == df["payee_id"]).any(), seed


def test_no_scenario_emits_a_self_payment():
    """Regression: mule_ring_layering could route a hop from a mule to itself, crashing the attack API."""
    from simulator.api import records_for_stream
    from simulator.config import SimConfig as _Cfg
    from simulator.engine import Simulator as _Sim
    from simulator.scenarios import SCENARIOS

    sim = _Sim(_Cfg(n_users=2_000, days=1, seed=3))
    for name in SCENARIOS:
        for _ in range(15):
            df = sim.inject(name, count=2)
            assert not (df["payer_id"] == df["payee_id"]).any(), name
            records_for_stream(df, 1_800_000_000_000)   # validates every row like the attack API does
