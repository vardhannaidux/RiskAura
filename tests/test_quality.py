import pandas as pd
import pytest

from ml import quality as Q
from ml.features_offline import build_features
from ml.retrain import build_features_step
from simulator import SimConfig, Simulator


@pytest.fixture(scope="module")
def clean():
    sim = Simulator(SimConfig(n_users=1_200, days=3, seed=8, scenario_rates={
        "velocity_burst": 20.0, "account_takeover": 10.0, "impossible_travel": 10.0}))
    txns = pd.concat([sim.day(d) for d in range(3)], ignore_index=True)
    return txns, sim.accounts()


def test_clean_simulated_data_passes_all_checks(clean):
    txns, accounts = clean
    rep = Q.run_checks(txns, accounts, band=(0.0, 0.5))
    assert rep.passed, [r.detail for r in rep.failures]
    assert {r.name for r in rep.results} == {"no_nulls_in_key_fields", "amount_positive", "fraud_rate_in_band",
                                             "event_time_monotonic_per_payer", "no_future_data_in_features"}


def test_nulls_in_key_fields_fail(clean):
    txns, _ = clean
    bad = txns.copy()
    bad.loc[bad.index[:3], "device_id"] = None
    r = Q.check_no_nulls(bad)
    assert not r.passed and "device_id" in r.detail


def test_missing_key_column_fails(clean):
    txns, _ = clean
    assert not Q.check_no_nulls(txns.drop(columns=["payee_id"])).passed


def test_non_positive_amounts_fail(clean):
    txns, _ = clean
    bad = txns.copy()
    bad.loc[bad.index[:2], "amount"] = [0.0, -5.0]
    assert not Q.check_amounts_positive(bad).passed
    assert Q.check_amounts_positive(txns).passed


def test_fraud_rate_band(clean):
    txns, _ = clean
    assert Q.check_fraud_rate(txns, band=(0.0, 0.5)).passed
    flood = txns.assign(label_is_fraud=True)
    assert not Q.check_fraud_rate(flood).passed
    assert Q.check_fraud_rate(txns.drop(columns=["label_is_fraud"])).passed  # no labels: skipped


def test_out_of_order_events_per_payer_fail(clean):
    txns, _ = clean
    shuffled = pd.concat([txns.iloc[:1], txns.iloc[1:].iloc[::-1]], ignore_index=True)
    # reversing file order makes many payers' events go backwards in time
    assert not Q.check_monotonic_per_payer(shuffled).passed
    assert Q.check_monotonic_per_payer(txns.sort_values("event_time", kind="stable")).passed


def test_future_leak_is_detected(clean):
    txns, accounts = clean

    def leaky(df, acc=None):
        out = build_features(df, acc)
        # a "feature" that peeks at the payer's whole history, including later days
        total = out["payer_id"].map(df.groupby("payer_id")["amount"].sum()).to_numpy(dtype=float)
        out["amount_vs_ewma"] = out["amount_vs_ewma"].to_numpy(dtype=float) + total * 1e-3
        return out

    r = Q.check_no_future_leak(txns, accounts, build=leaky)
    assert not r.passed and "amount_vs_ewma" in r.detail
    assert Q.check_no_future_leak(txns, accounts).passed


def test_report_and_assert(clean):
    txns, accounts = clean
    rep = Q.run_checks(txns.assign(amount=-1.0), accounts, leakage=False)
    with pytest.raises(Q.QualityError, match="amount_positive"):
        Q.assert_quality(rep)
    d = Q.report_as_dict(rep)
    assert d["passed"] is False and any(c["name"] == "amount_positive" for c in d["checks"])


def test_feature_step_refuses_bad_data(tmp_path, clean, monkeypatch):
    txns, accounts = clean
    d = tmp_path / "sim"
    (d / "transactions").mkdir(parents=True)
    accounts.to_parquet(d / "accounts.parquet", index=False)
    bad = txns.copy()
    bad["amount"] = -1.0
    for day, part in bad.groupby(pd.to_datetime(bad["event_time"]).dt.date):
        part.to_parquet(d / "transactions" / f"day={day}.parquet", index=False)
    with pytest.raises(Q.QualityError):
        build_features_step(d, tmp_path / "f.parquet")
    assert build_features_step(d, tmp_path / "f2.parquet", check=False)
