import numpy as np
import pandas as pd
import pytest

from ml import drift as D
from ml.features_offline import build_features
from services.common import metrics as M
from services.common.events import TOPIC_ALERTS, InMemoryProducer
from services.common.models import Alert
from simulator import SimConfig, Simulator


def test_psi_identical_is_near_zero():
    rng = np.random.default_rng(0)
    x = rng.normal(size=5000)
    assert D.psi(x, x.copy()) == pytest.approx(0.0, abs=1e-9)


def test_psi_shift_grows_with_shift():
    rng = np.random.default_rng(1)
    ref = rng.normal(size=5000)
    small = D.psi(ref, rng.normal(0.1, 1, 5000))
    large = D.psi(ref, rng.normal(1.0, 1, 5000))
    assert 0 < small < 0.1 < large


def test_psi_drops_nans_and_needs_samples():
    ref = np.r_[np.arange(100, dtype=float), [np.nan] * 10]
    assert D.psi(ref, np.arange(100, dtype=float)) == pytest.approx(0.0, abs=1e-9)
    assert np.isnan(D.psi(np.arange(5.0), np.arange(100.0)))


def test_psi_constant_reference():
    ref = np.zeros(200)
    assert D.psi(ref, np.zeros(200)) == pytest.approx(0.0, abs=1e-9)
    assert D.psi(ref, np.ones(200)) > 1.0


def test_psi_is_nonnegative_for_random_pairs():
    rng = np.random.default_rng(2)
    for _ in range(5):
        assert D.psi(rng.exponential(size=800), rng.exponential(2.0, size=800)) >= 0


def _frame(df_days: list[pd.DataFrame]) -> pd.DataFrame:
    return pd.concat(df_days, ignore_index=True)


@pytest.fixture(scope="module")
def sim_windows():
    sim = Simulator(SimConfig(n_users=3000, days=8, seed=7))
    days = [sim.day(d) for d in range(8)]
    burst = sim.inject("sim_swap_takeover", day_idx=6, count=2000)
    return {
        "ref": build_features(_frame(days[:4])),
        "stable": build_features(_frame(days[4:8])),
        "burst": build_features(_frame(days[4:8] + [burst])),
    }


def test_stable_windows_do_not_alert(sim_windows):
    m = D.DriftMonitor(set_gauges=False)
    r = m.evaluate(sim_windows["ref"], sim_windows["stable"])
    assert r.breaches == [] and not r.drifted
    assert r.max_feature_psi < 0.2
    assert D.drift_alert(r) is None


def test_injected_fraud_burst_breaches_and_alerts(sim_windows):
    m = D.DriftMonitor(set_gauges=True, clock=lambda: 1_700_000_000_000)
    r = m.evaluate(sim_windows["ref"], sim_windows["burst"])
    assert r.drifted and "amount" in r.breaches
    assert r.max_feature_psi > 1.0
    assert M.FEATURE_PSI.labels("amount")._value.get() == pytest.approx(r.feature_psi["amount"])

    prod = InMemoryProducer()
    alert = D.publish_drift_alert(r, prod)
    assert alert is not None
    assert prod.on(TOPIC_ALERTS) == [alert]
    model = Alert.model_validate(alert)
    assert model.kind == "DRIFT" and model.severity in {"MEDIUM", "HIGH"}
    assert "amount" in model.subject_ids and model.created_at == 1_700_000_000_000


def test_score_drift_is_reported_separately():
    rng = np.random.default_rng(3)
    feats = pd.DataFrame({"amount": rng.normal(size=400)})
    m = D.DriftMonitor(features=["amount"], set_gauges=True)
    same = m.evaluate(feats, feats, rng.beta(1, 20, 400), rng.beta(1, 20, 400))
    assert "score" not in same.breaches
    shifted = m.evaluate(feats, feats, rng.beta(1, 20, 400), rng.beta(20, 2, 400))
    assert "score" in shifted.breaches
    assert M.SCORE_PSI._value.get() == pytest.approx(shifted.score_psi)


def test_missing_feature_columns_are_skipped():
    ref = pd.DataFrame({"amount": np.arange(100.0)})
    r = D.DriftMonitor(features=["amount", "not_a_feature"], set_gauges=False).evaluate(ref, ref)
    assert list(r.feature_psi) == ["amount"]
    assert r.score_psi != r.score_psi  # NaN when no scores supplied
