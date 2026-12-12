import numpy as np
import pandas as pd
import pytest

from ml import benchmarks as B
from ml.quality import check_no_nulls


def _paysim_csv(path, n=400, seed=0):
    rng = np.random.default_rng(seed)
    types = rng.choice(["TRANSFER", "CASH_OUT", "PAYMENT", "DEBIT", "CASH_IN"], n)
    frame = pd.DataFrame({
        "step": np.sort(rng.integers(1, 744, n)),
        "type": types,
        "amount": np.round(rng.lognormal(7, 1, n), 2),
        "nameOrig": [f"C{i % 60}" for i in range(n)],
        "oldbalanceOrg": 0.0, "newbalanceOrig": 0.0,
        "nameDest": [f"M{i % 9}" if i % 3 == 0 else f"C{(i * 7) % 90}" for i in range(n)],
        "oldbalanceDest": 0.0, "newbalanceDest": 0.0,
        "isFraud": (rng.random(n) < 0.15).astype(int),
        "isFlaggedFraud": 0,
    })
    frame.to_csv(path, index=False)
    return frame


def _ieee_dir(folder, n=400, seed=1):
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    tx = pd.DataFrame({
        "TransactionID": np.arange(1000, 1000 + n),
        "isFraud": (rng.random(n) < 0.2).astype(int),
        "TransactionDT": np.sort(rng.integers(86_400, 86_400 * 30, n)),
        "TransactionAmt": np.round(rng.lognormal(4, 1, n), 2),
        "ProductCD": rng.choice(["W", "H", "C", "S", "R"], n),
        "card1": rng.integers(1000, 1040, n),
        "addr1": np.where(rng.random(n) < 0.2, np.nan, rng.integers(100, 110, n)),
    })
    tx.to_csv(folder / "train_transaction.csv", index=False)
    idn = pd.DataFrame({"TransactionID": tx["TransactionID"].iloc[::2],
                        "DeviceInfo": [f"Dev{i % 5}" for i in range(len(tx.iloc[::2]))]})
    idn.to_csv(folder / "train_identity.csv", index=False)
    return tx


def test_paysim_loader_maps_to_our_shape(tmp_path):
    raw = _paysim_csv(tmp_path / "PS.csv")
    df = B.load_paysim(tmp_path / "PS.csv")
    assert list(df.columns) == B.COLUMNS and len(df) == len(raw)
    assert df["event_time"].is_monotonic_increasing
    assert (df["event_time"] >= B.EPOCH).all()
    assert df["label_is_fraud"].mean() == pytest.approx(raw["isFraud"].mean())
    assert set(df["txn_type"]) <= {"P2P", "P2M", "REFUND"}
    assert set(df.loc[df["payee_id"].str.startswith("M"), "payee_type"]) == {"MERCHANT"}
    assert df["txn_type"].eq("REFUND").sum() == (raw.sort_values("step", kind="stable")["type"] == "CASH_IN").sum()
    assert check_no_nulls(df).passed


def test_paysim_rejects_other_csvs(tmp_path):
    (tmp_path / "x.csv").write_text("a,b\n1,2\n")
    with pytest.raises(ValueError, match="not a PaySim file"):
        B.load_paysim(tmp_path / "x.csv")


def test_ieee_loader_joins_identity_and_fills_devices(tmp_path):
    raw = _ieee_dir(tmp_path / "ieee")
    df = B.load_ieee(tmp_path / "ieee")
    assert len(df) == len(raw) and list(df.columns) == B.COLUMNS
    assert df["txn_id"].is_unique
    assert set(df["payee_id"].str.startswith("merch")) == {True}
    with_identity = df[df["txn_id"].isin(raw["TransactionID"].iloc[::2].astype(str))]
    assert with_identity["device_id"].str.startswith("Dev").all()
    without = df[~df["txn_id"].isin(raw["TransactionID"].iloc[::2].astype(str))]
    assert without["device_id"].str.startswith("card-").all()        # no identity row: card-based id
    assert check_no_nulls(df).passed
    assert (df["event_time"] >= B.EPOCH).all()


def test_ieee_without_identity_file(tmp_path):
    _ieee_dir(tmp_path / "ieee")
    (tmp_path / "ieee" / "train_identity.csv").unlink()
    df = B.load_ieee(tmp_path / "ieee", nrows=50)
    assert len(df) == 50 and df["device_id"].str.startswith("card-").all()


def test_chrono_split_is_time_ordered_and_complete(tmp_path):
    _paysim_csv(tmp_path / "PS.csv")
    feats = B.build_features(B.load_paysim(tmp_path / "PS.csv"))
    tr, va, te = B.chrono_split(feats)
    assert len(tr) + len(va) + len(te) == len(feats)
    assert tr["event_time"].max() <= va["event_time"].min() <= te["event_time"].min()
    with pytest.raises(ValueError):
        B.chrono_split(feats, train=0.9, valid=0.2)


def test_end_to_end_evaluation_on_fixture_csvs(tmp_path):
    _paysim_csv(tmp_path / "PS.csv", n=900, seed=5)
    txns = B.load_paysim(tmp_path / "PS.csv")
    res = B.evaluate_benchmark(txns, name="paysim-fixture", n_estimators=30)
    assert res["dataset"] == "paysim-fixture" and res["model"] == "lightgbm"
    assert res["rows"]["train"] > res["rows"]["valid"] > 0 and res["rows"]["test"] > 0
    assert 0.0 <= res["metrics"]["pr_auc"] <= 1.0
    assert set(res["metrics"]) >= {"pr_auc", "recall_at_1pct"}


def test_cli_runs_paysim_from_env(tmp_path, monkeypatch, capsys):
    import json

    _paysim_csv(tmp_path / "PS.csv", n=600, seed=6)
    monkeypatch.setenv("RISKAURA_PAYSIM_CSV", str(tmp_path / "PS.csv"))
    out = tmp_path / "rep" / "paysim.json"
    assert B.main(["paysim", "--trees", "20", "--out", str(out)]) == 0
    assert json.loads(out.read_text())["dataset"] == "paysim"
    monkeypatch.delenv("RISKAURA_PAYSIM_CSV")
    with pytest.raises(SystemExit):
        B.main(["paysim"])


def test_public_csvs_stay_out_of_git():
    from pathlib import Path

    ignore = Path(".gitignore").read_text().splitlines()
    assert "/data/raw/" in ignore and "/data/processed/" in ignore
