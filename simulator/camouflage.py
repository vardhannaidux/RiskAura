"""Camouflage (T40): fraudsters blend in with their victims and slow down.

``camouflage`` in 0..1 is the share of fraud transactions that mimic the victim's habits:
  * amount   - drawn around the victim's usual average amount;
  * hour     - moved to the victim's usual active hour (+/- 3 h);
  * channel  - APP, the victim's usual channel;
  * device   - the victim's registered device (no new-device signal);
  * payee    - an aged mule account (opened >= 120 days before the day), not a fresh one.
Within each fraud incident, the hops are also spread over longer gaps: each step after the first is
delayed by up to ``4 h * camouflage`` more than the last. Legitimate traffic is never touched.
At camouflage 0 the function is the identity, so existing data stays reproducible.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

MAX_EXTRA_GAP_S = 4 * 3600.0
AMOUNT_SIGMA = 0.5
HOUR_SIGMA_S = 3 * 3600.0
DAY_END_S = 86_399


AGED_MULE_DAYS = 120


def apply_camouflage(fraud: pd.DataFrame, strength: float, rng: np.random.Generator,
                     users: pd.DataFrame | None = None, mules: pd.DataFrame | None = None) -> pd.DataFrame:
    if strength <= 0 or fraud.empty or not fraud["label_is_fraud"].any():
        return fraud
    s = float(min(1.0, strength))
    out = fraud.copy()
    out["event_time"] = pd.to_datetime(out["event_time"]).dt.as_unit("ns")
    n = len(out)
    fraud_mask = out["label_is_fraud"].to_numpy(dtype=bool)
    hit = fraud_mask & (rng.random(n) < s)

    if users is not None and len(users):
        profile = users.drop_duplicates("user_id").set_index("user_id")[["avg_amount", "active_hour", "device_id"]]
        payer_ids = out["payer_id"].to_numpy()
        known = np.isin(payer_ids, profile.index.to_numpy()) & hit
        idx = np.flatnonzero(known)
        if len(idx):
            prof = profile.loc[payer_ids[idx]]
            avg = prof["avg_amount"].to_numpy(dtype=float)
            out.loc[out.index[idx], "amount"] = np.round(
                np.clip(np.exp(rng.normal(np.log(avg), AMOUNT_SIGMA)), 1.0, 200_000.0), 2)
            ts = pd.to_datetime(out["event_time"])
            day0 = ts.dt.normalize().to_numpy()[idx]
            hour_s = prof["active_hour"].to_numpy(dtype=float) * 3600.0
            secs = np.clip(hour_s + rng.normal(0.0, HOUR_SIGMA_S, len(idx)), 0, DAY_END_S).astype(np.int64)
            out.loc[out.index[idx], "event_time"] = day0 + pd.to_timedelta(secs, unit="s")
            out.loc[out.index[idx], "device_id"] = prof["device_id"].to_numpy(dtype=object)
        out.loc[out.index[np.flatnonzero(hit)], "channel"] = "APP"

    if mules is not None and len(mules) and hit.any():
        day_ref = pd.Timestamp(out["event_time"].min()).normalize()
        aged = mules[pd.to_datetime(mules["created_at"]) <= day_ref - pd.Timedelta(days=AGED_MULE_DAYS)]
        idx = np.flatnonzero(hit & (out["payee_type"].to_numpy() == "PERSON"))
        if len(aged) and len(idx):
            pick = aged.iloc[rng.integers(0, len(aged), size=len(idx))]
            out.loc[out.index[idx], "payee_id"] = pick["mule_id"].to_numpy()
            out.loc[out.index[idx], "payee_vpa"] = pick["vpa"].to_numpy()

    # slower mule hops: cumulative extra delay within each incident
    fr = out.loc[out["incident_id"].notna() & fraud_mask].sort_values(["incident_id", "event_time"],
                                                                      kind="stable")
    if len(fr):
        gaps = rng.uniform(0.0, MAX_EXTRA_GAP_S, len(fr)) * s
        first = fr["incident_id"].ne(fr["incident_id"].shift()).to_numpy()
        gaps[first] = 0.0
        cum = pd.Series(gaps, index=fr.index).groupby(fr["incident_id"]).cumsum()
        ts = pd.to_datetime(fr["event_time"]) + pd.to_timedelta(cum.to_numpy(), unit="s")
        day_end = pd.to_datetime(fr["event_time"]).dt.normalize() + pd.Timedelta(seconds=DAY_END_S)
        out.loc[fr.index, "event_time"] = pd.Series(np.minimum(ts.to_numpy(), day_end.to_numpy()), index=fr.index)
    return out
