"""Legitimate daily UPI activity, vectorised with numpy."""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from .agents import N_CONTACTS, Population
from .config import MERCHANT_CATEGORIES

COLUMNS = [
    "txn_id", "event_time", "payer_id", "payer_vpa", "payee_id", "payee_vpa", "payee_type",
    "amount", "txn_type", "channel", "device_id", "ip_address", "lat", "lon", "city",
    "merchant_category", "sim_changed_recently", "pin_attempts",
    "label_is_fraud", "label_scenario", "incident_id",
]


def ip_for(key: np.ndarray | list[int]) -> list[str]:
    return [f"49.{(k >> 16) & 255}.{(k >> 8) & 255}.{k & 255}" for k in key]


def normal_day(pop: Population, d: date, rng: np.random.Generator) -> pd.DataFrame:
    u = pop.users
    mult = Population.day_multiplier(d, u["salary_day"].to_numpy())
    counts = rng.poisson(u["daily_rate"].to_numpy() * mult)
    payer = np.repeat(np.arange(len(u)), counts)
    n = len(payer)
    if n == 0:
        return pd.DataFrame(columns=COLUMNS)

    is_merchant = rng.random(n) < 0.65
    day0 = pd.Timestamp(d)

    # Time of day around each user's habit; seconds resolution.
    hour = np.clip(rng.normal(u["active_hour"].to_numpy()[payer], 3.0), 0, 23.999)
    event_time = day0 + pd.to_timedelta((hour * 3600).astype(np.int64), unit="s")

    payee_id = np.empty(n, dtype=object)
    payee_vpa = np.empty(n, dtype=object)
    payee_type = np.where(is_merchant, "MERCHANT", "PERSON").astype(object)
    amount = np.empty(n)
    lat = u["lat"].to_numpy()[payer].copy()
    lon = u["lon"].to_numpy()[payer].copy()
    category = np.full(n, None, dtype=object)

    # ---- merchant payments: mostly in the payer's city ----
    mi = np.flatnonzero(is_merchant)
    payer_city = u["city_idx"].to_numpy()[payer[mi]]
    away = rng.random(len(mi)) < 0.05
    m_pos = np.empty(len(mi), dtype=np.int64)
    for c in np.unique(payer_city):
        sel = payer_city == c
        pool = pop.city_merchants[int(c)]
        m_pos[sel] = rng.choice(pool, size=int(sel.sum()))
    if away.any():
        m_pos[away] = rng.integers(0, len(pop.merchants), size=int(away.sum()))
    m = pop.merchants
    payee_id[mi] = m["merchant_id"].to_numpy()[m_pos]
    payee_vpa[mi] = m["vpa"].to_numpy()[m_pos]
    cat_idx = m["category_idx"].to_numpy()[m_pos]
    category[mi] = m["category"].to_numpy()[m_pos]
    cat_mean = np.array([c[2] for c in MERCHANT_CATEGORIES])[cat_idx]
    cat_sigma = np.array([c[3] for c in MERCHANT_CATEGORIES])[cat_idx]
    amount[mi] = np.exp(rng.normal(np.log(cat_mean), cat_sigma))
    lat[mi] = m["lat"].to_numpy()[m_pos]
    lon[mi] = m["lon"].to_numpy()[m_pos]

    # ---- person-to-person: to regular contacts ----
    pi = np.flatnonzero(~is_merchant)
    contact = pop.contacts[payer[pi], rng.integers(0, N_CONTACTS, size=len(pi))]
    payee_id[pi] = u["user_id"].to_numpy()[contact]
    payee_vpa[pi] = u["vpa"].to_numpy()[contact]
    amount[pi] = np.exp(rng.normal(np.log(u["avg_amount"].to_numpy()[payer[pi]]), 0.9))
    # Rent / family transfers around salary day.
    big = rng.random(len(pi)) < 0.02
    amount[pi[big]] *= rng.uniform(10, 30, size=int(big.sum()))

    amount = np.round(np.clip(amount, 1.0, 200_000.0), 2)

    txn_type = np.where(is_merchant, np.where(rng.random(n) < 0.55, "QR", "P2M"), "P2P").astype(object)
    channel = np.where(txn_type == "QR", "QR", np.where(rng.random(n) < 0.8, "APP", "INTENT")).astype(object)

    # A few merchant refunds back to the user (legitimate).
    refund = is_merchant & (rng.random(n) < 0.004)

    device = np.where(rng.random(n) < 0.03,
                      u["second_device_id"].to_numpy()[payer],
                      u["device_id"].to_numpy()[payer]).astype(object)
    pin = np.where(rng.random(n) < 0.03, 2, 1)

    df = pd.DataFrame({
        "txn_id": [f"T{d:%Y%m%d}N{i:08d}" for i in range(n)],
        "event_time": event_time,
        "payer_id": u["user_id"].to_numpy()[payer],
        "payer_vpa": u["vpa"].to_numpy()[payer],
        "payee_id": payee_id,
        "payee_vpa": payee_vpa,
        "payee_type": payee_type,
        "amount": amount,
        "txn_type": txn_type,
        "channel": channel,
        "device_id": device,
        "ip_address": ip_for(payer.tolist()),
        "lat": lat,
        "lon": lon,
        "city": u["city"].to_numpy()[payer],
        "merchant_category": category,
        "sim_changed_recently": False,
        "pin_attempts": pin,
        "label_is_fraud": False,
        "label_scenario": None,
        "incident_id": None,
    })

    # Swap direction for refunds: merchant pays user back.
    if refund.any():
        r = np.flatnonzero(refund)
        df.loc[r, ["payer_id", "payee_id"]] = df.loc[r, ["payee_id", "payer_id"]].to_numpy()
        df.loc[r, ["payer_vpa", "payee_vpa"]] = df.loc[r, ["payee_vpa", "payer_vpa"]].to_numpy()
        df.loc[r, "payee_type"] = "PERSON"
        df.loc[r, "txn_type"] = "REFUND"
        df.loc[r, "channel"] = "APP"
        df.loc[r, "device_id"] = "MERCHANT_POS"

    return df[COLUMNS]
