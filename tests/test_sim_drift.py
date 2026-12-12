import numpy as np
import pandas as pd
import pytest

from ml.drift import psi
from simulator import SimConfig, Simulator
from simulator.drift import apply_fraud_drift
from simulator.normal import COLUMNS


def _fraud_frame(n: int = 3000, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    day = pd.Timestamp("2026-10-01")
    df = pd.DataFrame(0, index=range(n), columns=COLUMNS, dtype=object)
    df["event_time"] = day + pd.to_timedelta(rng.integers(0, 6 * 3600, n), unit="s")  # night-time fraud
    df["amount"] = np.exp(rng.normal(np.log(20_000), 0.4, n))
    df["channel"] = "APP"
    df["payee_id"] = "M_OLD"
    df["payee_vpa"] = "old@ybl"
    df["label_is_fraud"] = True
    return df


def _mules() -> pd.DataFrame:
    return pd.DataFrame({
        "mule_id": ["M_NEW", "M_OLD"],
        "vpa": ["new@ybl", "old@ybl"],
        "created_at": [pd.Timestamp("2026-09-30"), pd.Timestamp("2026-01-01")],
    })


def test_zero_strength_is_identity():
    f = _fraud_frame(200)
    out = apply_fraud_drift(f, 0.0, np.random.default_rng(1), _mules())
    pd.testing.assert_frame_equal(out, f)


def test_legitimate_rows_are_never_touched():
    f = _fraud_frame(500)
    f["label_is_fraud"] = False
    out = apply_fraud_drift(f, 1.0, np.random.default_rng(1), _mules())
    pd.testing.assert_frame_equal(out, f)


def test_psi_of_drifted_features_rises_with_strength():
    base = _fraud_frame()
    ref_amt = base["amount"].to_numpy(float)
    ref_hour = base["event_time"].dt.hour.to_numpy(float)
    amt_psi, hour_psi = [], []
    for s in (0.0, 0.25, 0.5, 1.0):
        out = apply_fraud_drift(base, s, np.random.default_rng(5), _mules())
        amt_psi.append(psi(ref_amt, out["amount"].to_numpy(float)))
        hour_psi.append(psi(ref_hour, out["event_time"].dt.hour.to_numpy(float)))
    assert amt_psi[0] == pytest.approx(0.0, abs=1e-9)
    assert hour_psi[0] == pytest.approx(0.0, abs=1e-9)
    assert amt_psi == sorted(amt_psi) and amt_psi[-1] > amt_psi[1] > 0
    assert hour_psi == sorted(hour_psi) and hour_psi[-1] > hour_psi[1] > 0


def test_channel_and_payee_age_shift():
    out = apply_fraud_drift(_fraud_frame(2000), 1.0, np.random.default_rng(2), _mules())
    assert (out["channel"] == "INTENT").mean() > 0.9
    assert (out["payee_id"] == "M_OLD").all()  # only the aged mule is eligible
    assert out["event_time"].dt.normalize().eq(pd.Timestamp("2026-10-01")).all()


def test_drift_rate_sets_strength_per_day():
    cfg = SimConfig(drift_start_day=2, drift_rate=0.1)
    assert cfg.drift(1) == 0.0
    assert cfg.drift(2) == pytest.approx(0.1)
    assert cfg.drift(11) == pytest.approx(1.0)
    assert cfg.drift(40) == 1.0
    default = SimConfig(drift_start_day=0)
    assert default.drift(6) == pytest.approx(7 / 14)


def test_simulator_drift_moves_fraud_amounts_over_days():
    cfg = SimConfig(n_users=2_000, days=4, seed=3, drift_start_day=2, drift_rate=0.5)
    sim = Simulator(cfg)
    early = sim.inject("upi_pin_testing", day_idx=1, count=500)  # strength 0

    late = sim.inject("upi_pin_testing", day_idx=3, count=500)
    hour_psi = psi(early["event_time"].dt.hour.to_numpy(float), late["event_time"].dt.hour.to_numpy(float))
    amount_psi = psi(early["amount"].to_numpy(float), late["amount"].to_numpy(float))
    assert hour_psi > 0.1 and amount_psi > 0.1
