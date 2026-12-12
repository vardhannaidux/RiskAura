"""Public-benchmark loaders (T42): PaySim and IEEE-CIS mapped onto our transaction/label shape.

The CSVs are never committed. Paths come from the environment or flags:
  RISKAURA_PAYSIM_CSV   path to PaySim's ``PS_*.csv`` (step, type, amount, nameOrig, nameDest, isFraud, ...)
  RISKAURA_IEEE_DIR     folder with IEEE-CIS ``train_transaction.csv`` (+ optional ``train_identity.csv``)

Mapping (what each benchmark gives us, and what we fill in):
  * PaySim: step is an hour index (event_time = epoch + step h); payer = nameOrig, payee = nameDest
    (``M*`` = merchant); type TRANSFER/CASH_OUT -> P2P, PAYMENT/DEBIT -> P2M, CASH_IN -> REFUND.
    No device or geo data: device_id = payer id, lat/lon = 0.
  * IEEE-CIS: TransactionDT is seconds from a reference point; payer = card1, payee = merchant addr1,
    ProductCD -> txn_type; device_id from identity DeviceInfo (else card-based). No geo: lat/lon = 0.

Evaluation is a chronological split (70 / 15 / 15 by time), the same feature builder as production
(``ml.features_offline.build_features``), and a LightGBM model scored by PR-AUC on the test slice.

CLI: ``python -m ml.benchmarks paysim --out reports/benchmarks/paysim.json``
     ``python -m ml.benchmarks ieee --out reports/benchmarks/ieee.json``
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ml.features_offline import build_features
from ml.train_gbm import evaluate, fit_calibrated

EPOCH = pd.Timestamp("2026-01-01")
PAYSIM_TYPE_MAP = {"TRANSFER": "P2P", "CASH_OUT": "P2P", "PAYMENT": "P2M", "DEBIT": "P2M", "CASH_IN": "REFUND"}
IEEE_PRODUCT_MAP = {"W": "P2M", "H": "P2M", "C": "P2M", "S": "P2M", "R": "P2M"}
COLUMNS = ["txn_id", "event_time", "payer_id", "payer_vpa", "payee_id", "payee_vpa", "payee_type", "amount",
           "txn_type", "channel", "device_id", "ip_address", "lat", "lon", "city", "merchant_category",
           "sim_changed_recently", "pin_attempts", "label_is_fraud", "label_scenario", "incident_id"]


def _shape(df: pd.DataFrame) -> pd.DataFrame:
    """Fill the simulator's column set so the feature builder runs unchanged."""
    out = pd.DataFrame(index=df.index)
    out["txn_id"] = df["txn_id"].astype(str)
    out["event_time"] = df["event_time"]
    out["payer_id"] = df["payer_id"].astype(str)
    out["payer_vpa"] = out["payer_id"] + "@bench"
    out["payee_id"] = df["payee_id"].astype(str)
    out["payee_vpa"] = out["payee_id"] + "@bench"
    out["payee_type"] = df["payee_type"]
    out["amount"] = df["amount"].astype(float)
    out["txn_type"] = df["txn_type"]
    out["channel"] = "APP"
    out["device_id"] = df["device_id"].astype(str)
    out["ip_address"] = "0.0.0.0"
    out["lat"] = 0.0
    out["lon"] = 0.0
    out["city"] = "NA"
    out["merchant_category"] = None
    out["sim_changed_recently"] = False
    out["pin_attempts"] = 1
    out["label_is_fraud"] = df["label_is_fraud"].astype(bool)
    out["label_scenario"] = np.where(out["label_is_fraud"], "benchmark", None)
    out["incident_id"] = None
    return out[COLUMNS]


def load_paysim(path: str | Path, nrows: int | None = None) -> pd.DataFrame:
    raw = pd.read_csv(path, nrows=nrows)
    need = {"step", "type", "amount", "nameOrig", "nameDest", "isFraud"}
    missing = need - set(raw.columns)
    if missing:
        raise ValueError(f"not a PaySim file, missing columns: {sorted(missing)}")
    df = pd.DataFrame({
        "txn_id": [f"PS{i:08d}" for i in range(len(raw))],
        "event_time": EPOCH + pd.to_timedelta(raw["step"].astype(int), unit="h"),
        "payer_id": raw["nameOrig"],
        "payee_id": raw["nameDest"],
        "payee_type": np.where(raw["nameDest"].astype(str).str.startswith("M"), "MERCHANT", "PERSON"),
        "amount": raw["amount"],
        "txn_type": raw["type"].map(PAYSIM_TYPE_MAP).fillna("P2P"),
        "device_id": raw["nameOrig"],
        "label_is_fraud": raw["isFraud"] == 1,
    })
    return _shape(df.sort_values("event_time", kind="stable", ignore_index=True))


def load_ieee(folder: str | Path, nrows: int | None = None) -> pd.DataFrame:
    folder = Path(folder)
    tx = pd.read_csv(folder / "train_transaction.csv", nrows=nrows)
    ident_path = folder / "train_identity.csv"
    if ident_path.exists():
        ident = pd.read_csv(ident_path, usecols=["TransactionID", "DeviceInfo"])
        tx = tx.merge(ident, on="TransactionID", how="left")
    else:
        tx["DeviceInfo"] = np.nan
    device = tx["DeviceInfo"].fillna("").astype(str)
    card_dev = "card-" + tx["card1"].astype(str)
    df = pd.DataFrame({
        "txn_id": tx["TransactionID"].astype(str),
        "event_time": EPOCH + pd.to_timedelta(tx["TransactionDT"].astype(float), unit="s"),
        "payer_id": "card" + tx["card1"].astype(str),
        "payee_id": "merch" + tx["addr1"].fillna(-1).astype(int).astype(str),
        "payee_type": "MERCHANT",
        "amount": tx["TransactionAmt"],
        "txn_type": tx["ProductCD"].map(IEEE_PRODUCT_MAP).fillna("P2M"),
        "device_id": np.where(device != "", device, card_dev),
        "label_is_fraud": tx["isFraud"] == 1,
    })
    return _shape(df.sort_values("event_time", kind="stable", ignore_index=True))


def chrono_split(feats: pd.DataFrame, train: float = 0.70, valid: float = 0.15
                 ) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Chronological 70/15/15 split by row order of event time (benchmarks have no day offset)."""
    if not 0 < train < train + valid < 1:
        raise ValueError("need 0 < train < train + valid < 1")
    ordered = feats.sort_values("event_time", kind="stable")
    n = len(ordered)
    a, b = int(n * train), int(n * (train + valid))
    return ordered.iloc[:a], ordered.iloc[a:b], ordered.iloc[b:]


def evaluate_benchmark(txns: pd.DataFrame, *, name: str, n_estimators: int = 200,
                       model: str = "lightgbm", seed: int = 0) -> dict[str, Any]:
    """Features -> chronological split -> one GBM -> test metrics. Works on any frame from the loaders."""
    feats = build_features(txns)
    tr, va, te = chrono_split(feats)
    cal = fit_calibrated(model, tr, va, seed=seed, n_estimators=n_estimators)
    y = te["label_is_fraud"].to_numpy(dtype=int)
    metrics = evaluate(y, cal.predict_proba(te))
    return {"dataset": name, "model": model, "rows": {"train": len(tr), "valid": len(va), "test": len(te)},
            "fraud_rate": float(txns["label_is_fraud"].mean()), "test_fraud": int(y.sum()), "metrics": metrics}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="ml.benchmarks", description="Public benchmark evaluation")
    sub = p.add_subparsers(dest="dataset", required=True)
    ps = sub.add_parser("paysim")
    ps.add_argument("--path", default=os.environ.get("RISKAURA_PAYSIM_CSV"))
    ieee = sub.add_parser("ieee")
    ieee.add_argument("--dir", default=os.environ.get("RISKAURA_IEEE_DIR"))
    for sp in (ps, ieee):
        sp.add_argument("--rows", type=int, default=None, help="read only the first N rows")
        sp.add_argument("--trees", type=int, default=200)
        sp.add_argument("--out", default=None)
    args = p.parse_args(argv)
    if args.dataset == "paysim":
        if not args.path:
            p.error("set RISKAURA_PAYSIM_CSV or pass --path")
        txns, name = load_paysim(args.path, args.rows), "paysim"
    else:
        if not args.dir:
            p.error("set RISKAURA_IEEE_DIR or pass --dir")
        txns, name = load_ieee(args.dir, args.rows), "ieee-cis"
    result = evaluate_benchmark(txns, name=name, n_estimators=args.trees)
    text = json.dumps(result, indent=2, allow_nan=False)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
