"""Synthetic population: users, merchants and mule accounts with persistent habits."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from .config import BANK_HANDLES, CITIES, MERCHANT_CATEGORIES, SimConfig

N_CONTACTS = 8


def _jitter(rng: np.random.Generator, n: int, km: float) -> np.ndarray:
    # ~1 degree latitude = 111 km
    return rng.normal(0.0, km / 111.0, size=n)


@dataclass
class Population:
    users: pd.DataFrame        # index = position; columns described in build()
    merchants: pd.DataFrame
    mules: pd.DataFrame
    contacts: np.ndarray       # (n_users, N_CONTACTS) user positions each user pays regularly
    city_merchants: dict[int, np.ndarray]  # city idx -> merchant positions

    @property
    def n_users(self) -> int:
        return len(self.users)

    @classmethod
    def build(cls, cfg: SimConfig, rng: np.random.Generator) -> Population:
        city_w = np.array([c[3] for c in CITIES])
        city_w = city_w / city_w.sum()
        city_lat = np.array([c[1] for c in CITIES])
        city_lon = np.array([c[2] for c in CITIES])
        start = pd.Timestamp(cfg.start)

        # ---------------- users ----------------
        n = cfg.n_users
        u_city = rng.choice(len(CITIES), size=n, p=city_w)
        age_days = rng.gamma(2.0, 500.0, size=n).astype(int) + 30
        dormant = rng.random(n) < 0.02
        rate = rng.gamma(2.0, cfg.mean_daily_txns_per_user / 2.0, size=n)
        rate[dormant] = 0.0
        users = pd.DataFrame({
            "user_id": [f"U{i:07d}" for i in range(n)],
            "vpa": [f"user{i}@{BANK_HANDLES[i % len(BANK_HANDLES)]}" for i in range(n)],
            "city_idx": u_city,
            "city": [CITIES[c][0] for c in u_city],
            "lat": city_lat[u_city] + _jitter(rng, n, 8),
            "lon": city_lon[u_city] + _jitter(rng, n, 8),
            "device_id": [f"D{i:07d}" for i in range(n)],
            "second_device_id": [f"D{n + i:07d}" for i in range(n)],
            "daily_rate": rate,
            "avg_amount": np.exp(rng.normal(np.log(450), 0.7, size=n)),
            "active_hour": np.clip(rng.normal(15.0, 3.0, size=n), 7, 22),
            "salary_day": rng.choice([1, 1, 1, 5, 7, 10], size=n),
            "created_at": [start - pd.Timedelta(days=int(a)) for a in age_days],
            "dormant": dormant,
            "kind": "PERSON",
        })

        contacts = rng.integers(0, n, size=(n, N_CONTACTS))
        # Bias half the contacts to the same city (friends, family).
        same_city_pool = {c: np.flatnonzero(u_city == c) for c in range(len(CITIES))}
        for c, members in same_city_pool.items():
            if len(members) == 0:
                continue
            rows = members
            contacts[rows, : N_CONTACTS // 2] = rng.choice(members, size=(len(rows), N_CONTACTS // 2))
        # Nobody is their own contact (a self-payment fails Transaction validation). Deterministic fix,
        # no extra random draws, so every other value in a seeded run stays the same.
        own = contacts == np.arange(n)[:, None]
        contacts[own] = (np.nonzero(own)[0] + 1) % n

        # ---------------- merchants ----------------
        m = cfg.merchants
        cat_w = np.array([c[1] for c in MERCHANT_CATEGORIES])
        cat_w = cat_w / cat_w.sum()
        m_city = rng.choice(len(CITIES), size=m, p=city_w)
        m_cat = rng.choice(len(MERCHANT_CATEGORIES), size=m, p=cat_w)
        merchants = pd.DataFrame({
            "merchant_id": [f"M{i:06d}" for i in range(m)],
            "vpa": [f"merchant{i}@{BANK_HANDLES[(i * 7) % len(BANK_HANDLES)]}" for i in range(m)],
            "city_idx": m_city,
            "city": [CITIES[c][0] for c in m_city],
            "lat": city_lat[m_city] + _jitter(rng, m, 6),
            "lon": city_lon[m_city] + _jitter(rng, m, 6),
            "category_idx": m_cat,
            "category": [MERCHANT_CATEGORIES[c][0] for c in m_cat],
            "created_at": [start - pd.Timedelta(days=int(a)) for a in rng.gamma(2.0, 700.0, size=m) + 60],
            "kind": "MERCHANT",
        })
        city_merchants = {c: np.flatnonzero(m_city == c) for c in range(len(CITIES))}
        # Cities with no merchant fall back to all merchants.
        for c in range(len(CITIES)):
            if len(city_merchants[c]) == 0:
                city_merchants[c] = np.arange(m)

        # ---------------- mules ----------------
        k = cfg.mules
        ring_size = 8
        ring_id = np.arange(k) // ring_size
        n_rings = int(ring_id.max()) + 1
        # Each ring shares a small pool of devices: a strong graph signal.
        ring_devices = {r: [f"DM{r:04d}{j}" for j in range(3)] for r in range(n_rings)}
        mule_city = rng.choice(len(CITIES), size=k, p=city_w)
        mules = pd.DataFrame({
            "mule_id": [f"X{i:06d}" for i in range(k)],
            "vpa": [f"acct{900000 + i}@{BANK_HANDLES[(i * 3) % len(BANK_HANDLES)]}" for i in range(k)],
            "ring_id": ring_id,
            "city_idx": mule_city,
            "city": [CITIES[c][0] for c in mule_city],
            "lat": city_lat[mule_city] + _jitter(rng, k, 8),
            "lon": city_lon[mule_city] + _jitter(rng, k, 8),
            "device_id": [ring_devices[r][i % 3] for i, r in enumerate(ring_id)],
            # Mules are mostly young accounts.
            "created_at": [start - pd.Timedelta(days=int(a)) for a in rng.gamma(1.5, 20.0, size=k) + 2],
            "kind": "PERSON",
        })
        return cls(users, merchants, mules, contacts, city_merchants)

    def accounts_table(self) -> pd.DataFrame:
        """All account ids with kind, creation date and (for mules) ring id. Ground truth for the graph layer."""
        u = self.users[["user_id", "vpa", "city", "created_at", "kind"]].rename(columns={"user_id": "account_id"})
        u["is_mule"] = False
        u["ring_id"] = -1
        m = self.merchants[["merchant_id", "vpa", "city", "created_at", "kind"]].rename(
            columns={"merchant_id": "account_id"})
        m["is_mule"] = False
        m["ring_id"] = -1
        x = self.mules[["mule_id", "vpa", "city", "created_at", "kind", "ring_id"]].rename(
            columns={"mule_id": "account_id"})
        x["is_mule"] = True
        return pd.concat([u, m, x], ignore_index=True)

    @staticmethod
    def day_multiplier(d: date, salary_day: np.ndarray) -> np.ndarray:
        from .config import FESTIVALS
        mult = np.full(salary_day.shape, 1.0)
        if d.weekday() >= 5:
            mult *= 1.15
        # Spending bump on salary day and the two days after.
        delta = d.day - salary_day
        mult[(delta >= 0) & (delta <= 2)] *= 1.35
        mult *= FESTIVALS.get(d, 1.0)
        return mult
