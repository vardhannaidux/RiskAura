"""Concept-drift injector: fraud behaviour shifts gradually at a set rate.

Strength s in [0, 1] is the share of full drift reached (see ``SimConfig.drift``). At strength s,
each fraudulent transaction drifts with probability s, and a drifted transaction is moved towards:
  * amount mix   - log-space blend of the amount towards a mid-size ~INR 800 target;
  * hour         - later in the day by up to 8 hours (wraps inside the same calendar day);
  * channel      - APP moves to INTENT;
  * payee age    - payee is an aged mule account (opened >= 120 days before the day).
Legitimate traffic is never touched.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

HOUR_SHIFT_MAX = 8.0        # hours of maximum time-of-day shift at full drift
AMOUNT_TARGET = 800.0       # rupees, centre of the drifted amount mix
AMOUNT_SIGMA = 0.5
PAYEE_MIN_AGE_DAYS = 120


def apply_fraud_drift(
    fraud: pd.DataFrame,
    strength: float,
    rng: np.random.Generator,
    mules: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Return a copy of ``fraud`` with drifted rows shifted at ``strength``; identity when strength is 0."""
    if strength <= 0 or fraud.empty:
        return fraud
    s = float(min(1.0, strength))
    out = fraud.copy()
    n = len(out)
    hit = out["label_is_fraud"].to_numpy(dtype=bool) & (rng.random(n) < s)
    if not hit.any():
        return out
    idx = np.flatnonzero(hit)

    # amount mix: log-space blend towards a mid-size target
    amt = out["amount"].to_numpy(dtype=float)
    target = np.exp(rng.normal(np.log(AMOUNT_TARGET), AMOUNT_SIGMA, size=len(idx)))
    blended = np.exp((1 - s) * np.log(amt[idx]) + s * np.log(target))
    out.loc[out.index[idx], "amount"] = np.round(np.clip(blended, 1.0, 200_000.0), 2)

    # hour: shift later in the day, wrapping inside the same calendar day
    ts = pd.to_datetime(out["event_time"])
    day0 = ts.dt.normalize().to_numpy()[idx]
    secs = (ts.to_numpy()[idx] - day0).astype("timedelta64[s]").astype(np.int64)
    shift = int(HOUR_SHIFT_MAX * 3600 * s)
    new_secs = (secs + shift) % 86_400
    out.loc[out.index[idx], "event_time"] = day0 + pd.to_timedelta(new_secs, unit="s")

    # channel: app payments drift to intent (UPI deep-link) flows
    ch = out["channel"].to_numpy(dtype=object)
    app = idx[ch[idx] == "APP"]
    out.loc[out.index[app], "channel"] = "INTENT"

    # payee age: move drifted payees onto aged mule accounts
    if mules is not None and len(mules) and "created_at" in mules and "mule_id" in mules:
        day_ref = pd.Timestamp(out["event_time"].min()).normalize()
        aged = mules[pd.to_datetime(mules["created_at"]) <= day_ref - pd.Timedelta(days=PAYEE_MIN_AGE_DAYS)]
        if len(aged):
            pick = aged.iloc[rng.integers(0, len(aged), size=len(idx))]
            use = rng.random(len(idx)) < s
            rows = out.index[idx[use]]
            out.loc[rows, "payee_id"] = pick["mule_id"].to_numpy()[use]
            out.loc[rows, "payee_vpa"] = pick["vpa"].to_numpy()[use]
    return out
