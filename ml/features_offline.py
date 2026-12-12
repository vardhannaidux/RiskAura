"""Offline (pandas) feature builder, point-in-time correct and equal to the online store.

Mirrors ``services.feature.features.OnlineFeatureStore``: transactions are processed in
(event_time, original order) and each row's features use only rows *before* it in that order.
Known deliberate difference: Redis key TTLs (wall-clock) are not modelled.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from services.feature.features import (
    DAY_MS,
    EWMA_ALPHA,
    FEATURE_NAMES,
    MIN_DT_S,
    WINDOWS,
)

_EPOCH = pd.Timestamp("1970-01-01")


def to_epoch_ms(s: pd.Series) -> np.ndarray:
    s = pd.to_datetime(s)
    if getattr(s.dt, "tz", None) is not None:
        s = s.dt.tz_convert("UTC").dt.tz_localize(None)
    return ((s - _EPOCH) // pd.Timedelta(milliseconds=1)).to_numpy(dtype="int64")


def load_transactions(data_dir: str | Path) -> pd.DataFrame:
    files = sorted((Path(data_dir) / "transactions").glob("day=*.parquet"))
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)


def _haversine(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    a = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * np.arcsin(np.minimum(1.0, np.sqrt(a)))


def _ewma(amounts: np.ndarray, hours: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Profile state *before* each event (row 0 gets its own values, as in the online store)."""
    n = len(amounts)
    ea, eh = np.empty(n), np.empty(n)
    ea[0], eh[0] = amounts[0], hours[0]
    for i in range(1, n):
        ea[i] = (1 - EWMA_ALPHA) * ea[i - 1] + EWMA_ALPHA * amounts[i - 1]
        d = ((hours[i - 1] - eh[i - 1] + 12) % 24) - 12
        eh[i] = (eh[i - 1] + EWMA_ALPHA * d) % 24
    return ea, eh


def _fanin(payers: np.ndarray, ts: np.ndarray) -> np.ndarray:
    out = np.empty(len(ts))
    cnt: Counter = Counter()
    lo = 0
    for i in range(len(ts)):
        while ts[lo] <= ts[i] - DAY_MS:      # drop prior rows outside (ts-24h, ts]
            if lo < i:
                cnt[payers[lo]] -= 1
                if cnt[payers[lo]] == 0:
                    del cnt[payers[lo]]
            lo += 1
        out[i] = len(cnt) + (0 if payers[i] in cnt else 1)
        cnt[payers[i]] += 1
    return out


def build_features(txns: pd.DataFrame, accounts: pd.DataFrame | None = None, graph: bool = False) -> pd.DataFrame:
    """Return txn_id, event_time, label columns (if present) and every name in FEATURE_NAMES.

    ``graph=True`` adds the point-in-time graph features (``ml.graph_features.GRAPH_COLUMNS``).
    """
    df = txns.copy()
    df["_ts"] = to_epoch_ms(df["event_time"])
    df = df.sort_values("_ts", kind="stable").reset_index(drop=True)
    ts = df["_ts"].to_numpy()
    amount = df["amount"].to_numpy(dtype=float)
    f = pd.DataFrame(index=df.index)
    f["amount"] = amount
    f["log_amount"] = np.log1p(amount)
    hour = (ts // 3_600_000 + 5.5) % 24
    f["hour"] = hour
    f["is_night"] = (hour < 5).astype(float)

    # Per-payer features go into plain numpy arrays (writing through f.loc per payer is O(payers x rows)).
    n = len(df)
    col: dict[str, np.ndarray] = {}
    for w in WINDOWS:
        col[f"payer_cnt_{w}"] = np.zeros(n)
        col[f"payer_amt_{w}"] = np.zeros(n)
    for c in ("amount_vs_ewma", "hour_dev", "profile_n", "distance_km", "travel_speed_kmh"):
        col[c] = np.zeros(n)
    col["secs_since_last"] = np.full(n, -1.0)
    ewma_amt = np.zeros(n)
    lat_all, lon_all = df["lat"].to_numpy(dtype=float), df["lon"].to_numpy(dtype=float)

    for _, idx in df.groupby("payer_id", sort=False).indices.items():
        idx = np.sort(idx)
        t, a, h = ts[idx], amount[idx], hour[idx]
        k = len(idx)
        pos = np.arange(k)
        csum = np.concatenate([[0.0], np.cumsum(a)])
        for w, span in WINDOWS.items():
            start = np.searchsorted(t, t - span, side="right")
            start = np.minimum(start, pos)
            col[f"payer_cnt_{w}"][idx] = pos - start
            col[f"payer_amt_{w}"][idx] = csum[pos] - csum[start]
        ea, eh = _ewma(a, h)
        ewma_amt[idx] = ea
        has = pos > 0
        col["amount_vs_ewma"][idx] = np.where(has, a / np.maximum(ea, 1.0), 1.0)
        dh = np.abs(h - eh)
        col["hour_dev"][idx] = np.where(has, np.minimum(dh, 24 - dh), 0.0)
        col["profile_n"][idx] = pos
        if k > 1:
            lat, lon = lat_all[idx], lon_all[idx]
            dist = _haversine(lat[:-1], lon[:-1], lat[1:], lon[1:])
            dt = np.maximum((t[1:] - t[:-1]) / 1000.0, 0.0)
            col["distance_km"][idx[1:]] = dist
            col["travel_speed_kmh"][idx[1:]] = dist / (np.maximum(dt, MIN_DT_S) / 3600.0)
            col["secs_since_last"][idx[1:]] = dt

    # new device = first time this payer uses this device, except on the payer's very first txn
    first_pair = ~df.duplicated(["payer_id", "device_id"]).to_numpy()
    new_dev = first_pair & (col["profile_n"] > 0)
    col["is_new_device"] = new_dev.astype(float)
    col["new_device_large_amount"] = (new_dev & (amount > 3 * np.maximum(ewma_amt, 1.0))).astype(float)
    for c, v in col.items():
        f[c] = v

    # device sharing: distinct payers on the device including the current one
    pair_first = ~df.duplicated(["device_id", "payer_id"])
    f["device_accounts"] = pair_first.astype(float).groupby(df["device_id"]).cumsum()
    # payee features
    f["is_first_time_payee"] = (~df.duplicated(["payer_id", "payee_id"])).astype(float)
    fanin = np.zeros(n)
    payers = df["payer_id"].to_numpy()
    for _, idx in df.groupby("payee_id", sort=False).indices.items():
        idx = np.sort(idx)
        fanin[idx] = _fanin(payers[idx], ts[idx])
    f["payee_fanin_24h"] = fanin

    created: dict[str, int] = {}
    if accounts is not None:
        created = dict(zip(accounts["account_id"], to_epoch_ms(accounts["created_at"]), strict=True))
    for col, key in (("payee_account_age_days", "payee_id"), ("payer_account_age_days", "payer_id")):
        c = df[key].map(created)
        f[col] = np.where(c.notna(), (ts - c.fillna(0).to_numpy()) / DAY_MS, -1.0)

    f["pin_attempts"] = df.get("pin_attempts", pd.Series(1, index=df.index)).astype(float)
    f["sim_changed_recently"] = df.get("sim_changed_recently", pd.Series(False, index=df.index)).astype(float)
    tt = df["txn_type"]
    f["is_collect"] = (tt == "COLLECT").astype(float)
    f["is_qr"] = (tt == "QR").astype(float)
    f["is_refund"] = (tt == "REFUND").astype(float)
    f["payee_is_merchant"] = (df["payee_type"] == "MERCHANT").astype(float)

    if graph:
        from ml.graph_features import GRAPH_COLUMNS, graph_feature_frame

        f = pd.concat([f, graph_feature_frame(df)], axis=1)
        cols = [*FEATURE_NAMES, *GRAPH_COLUMNS]
    else:
        cols = list(FEATURE_NAMES)
    meta = [c for c in ("txn_id", "event_time", "payer_id", "payee_id", "label_is_fraud", "label_scenario")
            if c in df.columns]
    return pd.concat([df[meta], f[cols]], axis=1)
