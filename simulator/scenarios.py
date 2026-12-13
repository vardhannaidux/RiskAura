"""The 12 injectable, labelled UPI fraud scenarios.

Every scenario function takes a ScenarioContext and returns a list of transaction dicts.
Fraudulent transactions carry label_is_fraud=True, label_scenario=<name>, incident_id=<id>.
Concept drift (ctx.drift in 0..1) makes fraud stealthier: reused victim devices,
smaller amounts, and activity spread over more time.
"""
from __future__ import annotations

import zlib
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd

from .agents import Population
from .config import CITIES, FRAUD_HOTSPOT_CITIES

CITY_INDEX = {c[0]: i for i, c in enumerate(CITIES)}


@dataclass
class ScenarioContext:
    pop: Population
    day: date
    rng: np.random.Generator
    drift: float = 0.0
    rows: list[dict] = field(default_factory=list)
    new_accounts: list[dict] = field(default_factory=list)
    _n: int = 0
    _incident: int = 0

    # ---------- helpers ----------
    def next_incident(self, scenario: str) -> str:
        self._incident += 1
        return f"{scenario}-{self.day:%Y%m%d}-{self._incident:04d}"

    def rand_time(self, h_from: float = 0, h_to: float = 24) -> pd.Timestamp:
        h = self.rng.uniform(h_from, h_to - 0.5)
        return pd.Timestamp(self.day) + pd.Timedelta(seconds=int(h * 3600))

    def gap(self, lo_s: float, hi_s: float) -> pd.Timedelta:
        spread = 1.0 + 3.0 * self.drift
        return pd.Timedelta(seconds=float(self.rng.uniform(lo_s, hi_s) * spread))

    def amt(self, lo: float, hi: float) -> float:
        scale = 1.0 - 0.5 * self.drift
        return round(float(self.rng.uniform(lo, hi)) * scale, 2)

    def victim(self, active_only: bool = True) -> int:
        u = self.pop.users
        while True:
            i = int(self.rng.integers(0, len(u)))
            if not active_only or not u.at[i, "dormant"]:
                return i

    def fraud_device(self, incident: str, victim_idx: int | None = None) -> str:
        if victim_idx is not None and self.rng.random() < 0.6 * self.drift:
            return str(self.pop.users.at[victim_idx, "device_id"])
        return f"DF{zlib.crc32(incident.encode()) % 10_000_000:07d}"

    def hotspot(self) -> tuple[float, float, str]:
        name = str(self.rng.choice(FRAUD_HOTSPOT_CITIES))
        _, lat, lon, _ = CITIES[CITY_INDEX[name]]
        return lat + self.rng.normal(0, 0.05), lon + self.rng.normal(0, 0.05), name

    def mule(self, ring: int | None = None) -> int:
        m = self.pop.mules
        if ring is None:
            return int(self.rng.integers(0, len(m)))
        members = np.flatnonzero(m["ring_id"].to_numpy() == ring)
        return int(self.rng.choice(members))

    def user_party(self, i: int) -> dict:
        u = self.pop.users
        return {"id": u.at[i, "user_id"], "vpa": u.at[i, "vpa"], "type": "PERSON",
                "lat": u.at[i, "lat"], "lon": u.at[i, "lon"], "city": u.at[i, "city"],
                "device": u.at[i, "device_id"], "ip_key": i}

    def mule_party(self, j: int) -> dict:
        m = self.pop.mules
        return {"id": m.at[j, "mule_id"], "vpa": m.at[j, "vpa"], "type": "PERSON",
                "lat": m.at[j, "lat"], "lon": m.at[j, "lon"], "city": m.at[j, "city"],
                "device": m.at[j, "device_id"], "ip_key": 5_000_000 + j}

    def merchant_party(self, k: int) -> dict:
        m = self.pop.merchants
        return {"id": m.at[k, "merchant_id"], "vpa": m.at[k, "vpa"], "type": "MERCHANT",
                "lat": m.at[k, "lat"], "lon": m.at[k, "lon"], "city": m.at[k, "city"],
                "device": "MERCHANT_POS", "ip_key": 7_000_000 + k, "category": m.at[k, "category"]}

    def add(self, t: pd.Timestamp, payer: dict, payee: dict, amount: float, *, txn_type: str = "P2P",
            channel: str = "APP", device: str | None = None, lat: float | None = None,
            lon: float | None = None, city: str | None = None, scenario: str | None = None,
            incident: str | None = None, fraud: bool = True, sim: bool = False, pin: int = 1,
            ip_key: int | None = None) -> None:
        if payer["id"] == payee["id"]:
            # A random pick can land on the same account (e.g. a mule hop back to itself). UPI rejects
            # self-payments and so does Transaction validation, so the money simply stays put.
            return
        self._n += 1
        k = ip_key if ip_key is not None else payer["ip_key"]
        self.rows.append({
            "txn_id": f"T{self.day:%Y%m%d}F{self._n:08d}",
            "event_time": t,
            "payer_id": payer["id"], "payer_vpa": payer["vpa"],
            "payee_id": payee["id"], "payee_vpa": payee["vpa"], "payee_type": payee["type"],
            "amount": max(1.0, round(float(amount), 2)),
            "txn_type": txn_type, "channel": channel,
            "device_id": device or payer["device"],
            "ip_address": f"49.{(k >> 16) & 255}.{(k >> 8) & 255}.{k & 255}",
            "lat": float(lat if lat is not None else payer["lat"]),
            "lon": float(lon if lon is not None else payer["lon"]),
            "city": city or payer["city"],
            "merchant_category": payee.get("category"),
            "sim_changed_recently": sim, "pin_attempts": pin,
            "label_is_fraud": fraud,
            "label_scenario": scenario if fraud else None,
            "incident_id": incident,
        })

    def new_account(self, prefix: str, role: str, city: str, age_days: int, kind: str = "PERSON",
                    device: str | None = None) -> dict:
        idx = len(self.new_accounts)
        acc_id = f"{prefix}{self.day:%y%m%d}{idx:04d}"
        _, lat, lon, _ = CITIES[CITY_INDEX[city]]
        acc = {"account_id": acc_id, "vpa": f"{acc_id.lower()}@ybl", "city": city,
               "created_at": pd.Timestamp(self.day) - pd.Timedelta(days=age_days),
               "kind": kind, "is_mule": False, "ring_id": -1, "fraud_role": role}
        self.new_accounts.append(acc)
        return {"id": acc_id, "vpa": acc["vpa"], "type": kind, "lat": lat, "lon": lon, "city": city,
                "device": device or f"DN{acc_id}", "ip_key": 8_000_000 + idx}


# ======================= the 12 scenarios =======================

def upi_pin_testing(ctx: ScenarioContext) -> None:
    s = "upi_pin_testing"
    inc = ctx.next_incident(s)
    v = ctx.user_party(ctx.victim())
    dev = ctx.fraud_device(inc)
    lat, lon, city = ctx.hotspot()
    sink = ctx.mule_party(ctx.mule())
    t = ctx.rand_time(0, 6) if ctx.rng.random() < 0.6 else ctx.rand_time()
    for _ in range(int(ctx.rng.integers(3, 9))):
        ctx.add(t, v, sink, ctx.rng.uniform(1, 10), device=dev, lat=lat, lon=lon, city=city,
                scenario=s, incident=inc, pin=int(ctx.rng.integers(2, 5)), ip_key=9_000_000)
        t += ctx.gap(10, 40)
    for _ in range(int(ctx.rng.integers(1, 3))):
        ctx.add(t, v, sink, ctx.amt(5_000, 40_000), device=dev, lat=lat, lon=lon, city=city,
                scenario=s, incident=inc, pin=1, ip_key=9_000_000)
        t += ctx.gap(30, 120)


def account_takeover(ctx: ScenarioContext) -> None:
    s = "account_takeover"
    inc = ctx.next_incident(s)
    vi = ctx.victim()
    v = ctx.user_party(vi)
    dev = ctx.fraud_device(inc, vi)
    lat, lon, city = ctx.hotspot()
    avg = float(ctx.pop.users.at[vi, "avg_amount"])
    t = ctx.rand_time()
    for _ in range(int(ctx.rng.integers(3, 7))):
        ctx.add(t, v, ctx.mule_party(ctx.mule()), ctx.amt(avg * 10, avg * 40), device=dev,
                lat=lat, lon=lon, city=city, scenario=s, incident=inc, ip_key=9_100_000)
        t += ctx.gap(60, 600)


def sim_swap_takeover(ctx: ScenarioContext) -> None:
    s = "sim_swap_takeover"
    inc = ctx.next_incident(s)
    vi = ctx.victim()
    v = ctx.user_party(vi)
    dev = ctx.fraud_device(inc)
    t = ctx.rand_time()
    for _ in range(int(ctx.rng.integers(2, 5))):
        ctx.add(t, v, ctx.mule_party(ctx.mule()), ctx.amt(10_000, 100_000), device=dev,
                scenario=s, incident=inc, sim=True)
        t += ctx.gap(120, 480)


def impossible_travel(ctx: ScenarioContext) -> None:
    s = "impossible_travel"
    inc = ctx.next_incident(s)
    vi = ctx.victim()
    v = ctx.user_party(vi)
    home = CITY_INDEX[v["city"]]
    # Pick a city more than ~1000 km away.
    far = [i for i, c in enumerate(CITIES)
           if abs(c[1] - CITIES[home][1]) + abs(c[2] - CITIES[home][2]) > 9]
    fi = int(ctx.rng.choice(far)) if far else (home + 5) % len(CITIES)
    name, flat, flon, _ = CITIES[fi]
    t = ctx.rand_time(8, 22)
    # Genuine payment at home first (not fraud).
    shop = ctx.merchant_party(int(ctx.rng.choice(ctx.pop.city_merchants[home])))
    ctx.add(t, v, shop, ctx.rng.uniform(100, 1500), txn_type="QR", channel="QR",
            lat=shop["lat"], lon=shop["lon"], fraud=False, incident=inc)
    t += ctx.gap(300, 2400)
    dev = v["device"] if ctx.rng.random() < 0.5 else ctx.fraud_device(inc, vi)
    for _ in range(int(ctx.rng.integers(1, 4))):
        far_shop = ctx.merchant_party(int(ctx.rng.choice(ctx.pop.city_merchants[fi])))
        payee = far_shop if ctx.rng.random() < 0.5 else ctx.mule_party(ctx.mule())
        ctx.add(t, v, payee, ctx.amt(2_000, 30_000), device=dev, lat=flat, lon=flon, city=name,
                scenario=s, incident=inc, ip_key=9_200_000)
        t += ctx.gap(60, 600)


def collect_request_scam(ctx: ScenarioContext) -> None:
    s = "collect_request_scam"
    inc = ctx.next_incident(s)
    scam_idx = ctx.mule()
    scammer = ctx.mule_party(scam_idx)
    t0 = ctx.rand_time(9, 20)
    total = 0.0
    last = t0
    for _ in range(int(ctx.rng.integers(5, 16))):
        v = ctx.user_party(ctx.victim())
        t = t0 + ctx.gap(0, 3 * 3600)
        a = ctx.amt(1_000, 25_000)
        total += a
        ctx.add(t, v, scammer, a, txn_type="COLLECT", channel="COLLECT_REQUEST",
                scenario=s, incident=inc)
        last = max(last, t)
    # Scammer moves the money on quickly.
    ring = int(ctx.pop.mules.at[scam_idx, "ring_id"])
    t = last + ctx.gap(120, 900)
    for part in (total * 0.5, total * 0.47):
        ctx.add(t, scammer, ctx.mule_party(ctx.mule(ring)), part, scenario=s, incident=inc)
        t += ctx.gap(30, 300)


def fake_qr_merchant(ctx: ScenarioContext) -> None:
    s = "fake_qr_merchant"
    inc = ctx.next_incident(s)
    city_i = int(ctx.rng.integers(0, len(CITIES)))
    city = CITIES[city_i][0]
    fake = ctx.new_account("MF", "fake_merchant", city, int(ctx.rng.integers(1, 15)), kind="MERCHANT")
    fake["category"] = "street_vendor"
    users_in_city = np.flatnonzero(ctx.pop.users["city_idx"].to_numpy() == city_i)
    if len(users_in_city) == 0:
        return
    t0 = ctx.rand_time(8, 18)
    total = 0.0
    last = t0
    for _ in range(int(ctx.rng.integers(20, 61))):
        vi = int(ctx.rng.choice(users_in_city))
        v = ctx.user_party(vi)
        t = t0 + ctx.gap(0, 4 * 3600)
        a = ctx.amt(200, 2_000)
        total += a
        ctx.add(t, v, fake, a, txn_type="QR", channel="QR", lat=fake["lat"], lon=fake["lon"],
                scenario=s, incident=inc)
        last = max(last, t)
    t = last + ctx.gap(300, 1800)
    for share in (0.5, 0.3, 0.18):
        ctx.add(t, fake, ctx.mule_party(ctx.mule()), total * share, device=fake["device"],
                scenario=s, incident=inc)
        t += ctx.gap(60, 600)


def mule_ring_layering(ctx: ScenarioContext) -> None:
    s = "mule_ring_layering"
    inc = ctx.next_incident(s)
    n_rings = int(ctx.pop.mules["ring_id"].max()) + 1
    ring = int(ctx.rng.integers(0, n_rings))
    entry_idx = ctx.mule(ring)
    entry = ctx.mule_party(entry_idx)
    t = ctx.rand_time(9, 21)
    total = 0.0
    for _ in range(int(ctx.rng.integers(2, 6))):
        a = ctx.amt(50_000, 300_000)
        total += a
        ctx.add(t + ctx.gap(0, 1800), ctx.user_party(ctx.victim()), entry, a, scenario=s, incident=inc)
    t += pd.Timedelta(minutes=35)

    layer = [(entry, total)]
    for depth in range(int(ctx.rng.integers(2, 4))):
        nxt = []
        for src, bal in layer:
            k = int(ctx.rng.integers(2, 5)) if depth == 0 else int(ctx.rng.integers(2, 4))
            keep = bal * ctx.rng.uniform(0.01, 0.03)          # mule commission
            parts = ctx.rng.dirichlet(np.ones(k)) * (bal - keep)
            for p in parts:
                # Mostly same ring; sometimes a neighbouring ring (cross-ring links for the GNN).
                r = ring if ctx.rng.random() < 0.8 else int(ctx.rng.integers(0, n_rings))
                dst = ctx.mule_party(ctx.mule(r))
                t += ctx.gap(30, 240)
                ctx.add(t, src, dst, p, scenario=s, incident=inc)
                nxt.append((dst, p))
        layer = nxt
    # Cash-out: final hop to a few accounts.
    for src, bal in layer:
        if ctx.rng.random() < 0.5:
            t += ctx.gap(60, 300)
            ctx.add(t, src, ctx.mule_party(ctx.mule()), bal * 0.98, scenario=s, incident=inc)


def synthetic_identity(ctx: ScenarioContext) -> None:
    s = "synthetic_identity"
    inc = ctx.next_incident(s)
    _, _, city = ctx.hotspot()
    shared = [f"DS{zlib.crc32(inc.encode()) % 1_000_000:06d}{j}" for j in range(2)]
    ids = [ctx.new_account("S", "synthetic", city, int(ctx.rng.integers(1, 11)),
                           device=shared[i % 2]) for i in range(int(ctx.rng.integers(4, 9)))]
    # Build-up: small transfers among themselves.
    for _ in range(len(ids) * 3):
        a, b = ctx.rng.choice(len(ids), size=2, replace=False)
        ctx.add(ctx.rand_time(8, 20), ids[a], ids[b], ctx.amt(50, 800), scenario=s, incident=inc)
    # Bust-out: everyone sends a large amount out at roughly the same time.
    t = ctx.rand_time(20, 23.5)
    for acc in ids:
        ctx.add(t, acc, ctx.mule_party(ctx.mule()), ctx.amt(15_000, 60_000), scenario=s, incident=inc)
        t += ctx.gap(20, 180)


def refund_abuse(ctx: ScenarioContext) -> None:
    s = "refund_abuse"
    inc = ctx.next_incident(s)
    ab = ctx.user_party(ctx.victim())
    merchants = [ctx.merchant_party(int(ctx.rng.integers(0, len(ctx.pop.merchants)))) for _ in range(2)]
    t = ctx.rand_time(9, 20)
    for _ in range(int(ctx.rng.integers(3, 7))):
        m = merchants[int(ctx.rng.integers(0, 2))]
        ctx.add(t, m, ab, ctx.amt(500, 5_000), txn_type="REFUND", channel="APP", device="MERCHANT_POS",
                lat=m["lat"], lon=m["lon"], city=m["city"], scenario=s, incident=inc)
        t += ctx.gap(600, 3600)


def velocity_burst(ctx: ScenarioContext) -> None:
    s = "velocity_burst"
    inc = ctx.next_incident(s)
    vi = ctx.victim()
    v = ctx.user_party(vi)
    dev = ctx.fraud_device(inc, vi)
    t = ctx.rand_time()
    for _ in range(int(ctx.rng.integers(10, 31))):
        payee = (ctx.merchant_party(int(ctx.rng.integers(0, len(ctx.pop.merchants))))
                 if ctx.rng.random() < 0.6 else ctx.mule_party(ctx.mule()))
        ctx.add(t, v, payee, ctx.amt(200, 3_000), txn_type="P2M" if payee["type"] == "MERCHANT" else "P2P",
                device=dev, scenario=s, incident=inc)
        t += ctx.gap(4, 15)


def dormant_account_revival(ctx: ScenarioContext) -> None:
    s = "dormant_account_revival"
    inc = ctx.next_incident(s)
    dormant = np.flatnonzero(ctx.pop.users["dormant"].to_numpy())
    if len(dormant) == 0:
        return
    vi = int(ctx.rng.choice(dormant))
    v = ctx.user_party(vi)
    dev = ctx.fraud_device(inc)
    lat, lon, city = ctx.hotspot()
    t = ctx.rand_time()
    for _ in range(int(ctx.rng.integers(2, 5))):
        ctx.add(t, v, ctx.mule_party(ctx.mule()), ctx.amt(8_000, 80_000), device=dev,
                lat=lat, lon=lon, city=city, scenario=s, incident=inc, ip_key=9_300_000)
        t += ctx.gap(120, 900)


def cash_out_fan_out(ctx: ScenarioContext) -> None:
    s = "cash_out_fan_out"
    inc = ctx.next_incident(s)
    hub = ctx.mule_party(ctx.mule())
    t = ctx.rand_time(9, 21)
    total = ctx.amt(100_000, 500_000)
    ctx.add(t, ctx.user_party(ctx.victim()), hub, total, scenario=s, incident=inc)
    t += ctx.gap(120, 600)
    k = int(ctx.rng.integers(10, 41))
    for p in ctx.rng.dirichlet(np.ones(k) * 5) * total * 0.97:
        ctx.add(t, hub, ctx.mule_party(ctx.mule()), p, scenario=s, incident=inc)
        t += ctx.gap(5, 40)


SCENARIOS: dict[str, Callable[[ScenarioContext], None]] = {
    "upi_pin_testing": upi_pin_testing,
    "account_takeover": account_takeover,
    "sim_swap_takeover": sim_swap_takeover,
    "impossible_travel": impossible_travel,
    "collect_request_scam": collect_request_scam,
    "fake_qr_merchant": fake_qr_merchant,
    "mule_ring_layering": mule_ring_layering,
    "synthetic_identity": synthetic_identity,
    "refund_abuse": refund_abuse,
    "velocity_burst": velocity_burst,
    "dormant_account_revival": dormant_account_revival,
    "cash_out_fan_out": cash_out_fan_out,
}
