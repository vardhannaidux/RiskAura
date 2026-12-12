"""Online feature computation (features 13-17), shared by the Redis store and the Postgres fallback.

Contract: features for a transaction use only events strictly *before* it was processed
(state is read first, then updated), so there is no leakage of the current or future events.

The math lives in ``compute_features(txn, snapshot)``: a pure function of the transaction and a
``Snapshot`` of payer/payee/device history. Two stores build that snapshot:
  * ``OnlineFeatureStore`` (this module): Redis keys below, the primary path.
  * ``PgFeatureStore`` (``services/feature/fallback.py``): the ``feature_history`` table, used when Redis
    is unreachable. Same definitions, so the two paths give the same features on the same history.

Redis keys (all expire after 48 h of inactivity unless noted):
  vel:{payer}     ZSET  member "txn_id|amount|ts", score event_time ms
  prof:{payer}    HASH  ewma_amt, ewma_hour, n                 (30 days)
  devs:{payer}    SET   device ids used by payer               (30 days)
  devacc:{device} SET   accounts that used the device          (30 days)
  last:{payer}    HASH  lat, lon, ts
  payees:{payer}  SET   payees paid before                     (30 days)
  fanin:{payee}   ZSET  member payer, score event_time ms
  acct:{id}       HASH  created (ms)                           (no expiry; loaded from accounts table)
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

WINDOWS = {"1m": 60_000, "10m": 600_000, "1h": 3_600_000, "24h": 86_400_000}
DAY_MS = 86_400_000
TTL = 2 * 86_400
PAYEES_TTL = 30 * 86_400
EWMA_ALPHA = 0.1
MIN_DT_S = 60.0           # floor for travel-speed denominator

FEATURE_NAMES = [
    "amount", "log_amount", "hour", "is_night",
    *[f"payer_cnt_{w}" for w in WINDOWS], *[f"payer_amt_{w}" for w in WINDOWS],
    "amount_vs_ewma", "hour_dev", "profile_n",
    "is_new_device", "device_accounts", "new_device_large_amount",
    "distance_km", "travel_speed_kmh", "secs_since_last",
    "is_first_time_payee", "payee_account_age_days", "payer_account_age_days", "payee_fanin_24h",
    "pin_attempts", "sim_changed_recently", "is_collect", "is_qr", "is_refund", "payee_is_merchant",
]


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(a)))


def txn_hour(ts: int) -> float:
    """Hour of day in IST (UTC+5:30), fractional."""
    return (ts // 3_600_000 + 5.5) % 24


@dataclass(frozen=True)
class Profile:
    """Payer behavioural profile before the current transaction."""
    n: int
    ewma_amt: float
    ewma_hour: float


def next_profile(prof: Profile | None, amount: float, hour: float) -> Profile:
    """One EWMA step. Shared by the Redis update and the Postgres replay so both agree."""
    if prof is None or prof.n == 0:
        return Profile(1, amount, hour)
    ewma_amt = (1 - EWMA_ALPHA) * prof.ewma_amt + EWMA_ALPHA * amount
    # circular mean is overkill here; nudge the hour along the shorter arc
    d = ((hour - prof.ewma_hour + 12) % 24) - 12
    return Profile(prof.n + 1, ewma_amt, (prof.ewma_hour + EWMA_ALPHA * d) % 24)


@dataclass
class Snapshot:
    """History of the payer, payee, device and accounts, as seen before the current transaction."""
    vel: list[tuple[int, float]] = field(default_factory=list)   # (event_time ms, amount), last 24 h
    prof: Profile | None = None
    known_dev: bool = False            # payer has used this device
    dev_n: int = 0                     # accounts that used this device
    dev_has_payer: bool = False        # payer is among them
    last: tuple[float, float, int] | None = None   # (lat, lon, ts) of payer's previous transaction
    known_payee: bool = False          # payer has paid this payee before
    payee_created: int | None = None
    payer_created: int | None = None
    fanin: set[str] = field(default_factory=set)   # distinct payers paying this payee, last 24 h


def compute_features(txn: dict[str, Any], s: Snapshot) -> dict[str, float]:
    ts = int(txn["event_time"])
    payer = txn["payer_id"]
    amount = float(txn["amount"])

    f: dict[str, float] = {}
    f["amount"] = amount
    f["log_amount"] = math.log1p(amount)
    hour = txn_hour(ts)
    f["hour"] = hour
    f["is_night"] = float(hour < 5)

    # velocity
    for w, span in WINDOWS.items():
        sel = [a for t, a in s.vel if t > ts - span]
        f[f"payer_cnt_{w}"] = float(len(sel))
        f[f"payer_amt_{w}"] = float(sum(sel))

    # behavioural profile
    prof = s.prof
    n = prof.n if prof else 0
    ewma_amt = prof.ewma_amt if prof else amount
    ewma_hour = prof.ewma_hour if prof else hour
    f["amount_vs_ewma"] = amount / max(ewma_amt, 1.0) if n else 1.0
    dh = abs(hour - ewma_hour)
    f["hour_dev"] = min(dh, 24 - dh) if n else 0.0
    f["profile_n"] = float(n)

    # device
    is_new_device = float(not s.known_dev and n > 0)
    f["is_new_device"] = is_new_device
    f["device_accounts"] = float(s.dev_n + (0 if s.dev_has_payer else 1))
    f["new_device_large_amount"] = float(is_new_device and amount > 3 * max(ewma_amt, 1.0))

    # location
    if s.last:
        last_lat, last_lon, last_ts = s.last
        dist = haversine_km(last_lat, last_lon, float(txn["lat"]), float(txn["lon"]))
        dt_s = max((ts - last_ts) / 1000.0, 0.0)
        f["distance_km"] = dist
        f["travel_speed_kmh"] = dist / (max(dt_s, MIN_DT_S) / 3600.0)
        f["secs_since_last"] = dt_s
    else:
        f["distance_km"] = 0.0
        f["travel_speed_kmh"] = 0.0
        f["secs_since_last"] = -1.0

    # payee
    f["is_first_time_payee"] = float(not s.known_payee)
    f["payee_account_age_days"] = (ts - s.payee_created) / DAY_MS if s.payee_created else -1.0
    f["payer_account_age_days"] = (ts - s.payer_created) / DAY_MS if s.payer_created else -1.0
    f["payee_fanin_24h"] = float(len(s.fanin | {payer}))

    # passthrough / categorical
    f["pin_attempts"] = float(txn.get("pin_attempts", 1))
    f["sim_changed_recently"] = float(bool(txn.get("sim_changed_recently", False)))
    tt = txn.get("txn_type")
    f["is_collect"] = float(tt == "COLLECT")
    f["is_qr"] = float(tt == "QR")
    f["is_refund"] = float(tt == "REFUND")
    f["payee_is_merchant"] = float(txn.get("payee_type") == "MERCHANT")
    return f


class OnlineFeatureStore:
    def __init__(self, redis):
        self.r = redis  # sync redis.Redis(decode_responses=True) or fakeredis.FakeRedis

    # ---------- reference data ----------
    def register_accounts(self, rows: list[tuple[str, int]]) -> None:
        """rows: (account_id, created_at epoch ms)."""
        pipe = self.r.pipeline(transaction=False)
        for acc, created in rows:
            pipe.hset(f"acct:{acc}", "created", int(created))
        pipe.execute()

    # ---------- main entry ----------
    def compute_and_update(self, txn: dict[str, Any]) -> dict[str, float]:
        feats = self.compute(txn)
        self.update(txn)
        return feats

    def compute(self, txn: dict[str, Any]) -> dict[str, float]:
        return compute_features(txn, self.snapshot(txn))

    def snapshot(self, txn: dict[str, Any]) -> Snapshot:
        ts = int(txn["event_time"])
        payer, payee, device = txn["payer_id"], txn["payee_id"], txn["device_id"]

        pipe = self.r.pipeline(transaction=False)
        pipe.zrangebyscore(f"vel:{payer}", f"({ts - WINDOWS['24h']}", ts)          # 0
        pipe.hgetall(f"prof:{payer}")                                              # 1
        pipe.sismember(f"devs:{payer}", device)                                    # 2
        pipe.scard(f"devacc:{device}")                                             # 3
        pipe.sismember(f"devacc:{device}", payer)                                  # 4
        pipe.hgetall(f"last:{payer}")                                              # 5
        pipe.sismember(f"payees:{payer}", payee)                                   # 6
        pipe.hget(f"acct:{payee}", "created")                                      # 7
        pipe.hget(f"acct:{payer}", "created")                                      # 8
        pipe.zrangebyscore(f"fanin:{payee}", f"({ts - DAY_MS}", ts)                # 9
        vel, prof, known_dev, dev_n, dev_has_payer, last, known_payee, payee_c, payer_c, fanin = pipe.execute()

        events = []
        for m in vel:
            # member "txn_id|amount|ts": the timestamp is in the member because scores are not returned
            parts = m.split("|")
            events.append((int(parts[2]), float(parts[1])))
        profile = None
        if prof:
            profile = Profile(int(prof.get("n", 0)), float(prof.get("ewma_amt", 0.0)),
                              float(prof.get("ewma_hour", 0.0)))
        return Snapshot(
            vel=events,
            prof=profile,
            known_dev=bool(known_dev),
            dev_n=int(dev_n or 0),
            dev_has_payer=bool(dev_has_payer),
            last=(float(last["lat"]), float(last["lon"]), int(last["ts"])) if last else None,
            known_payee=bool(known_payee),
            payee_created=int(payee_c) if payee_c else None,
            payer_created=int(payer_c) if payer_c else None,
            fanin=set(fanin),
        )

    def update(self, txn: dict[str, Any]) -> None:
        ts = int(txn["event_time"])
        payer, payee, device = txn["payer_id"], txn["payee_id"], txn["device_id"]
        amount = float(txn["amount"])

        prof = self.r.hgetall(f"prof:{payer}")
        current = None
        if prof:
            current = Profile(int(prof.get("n", 0)), float(prof["ewma_amt"]), float(prof["ewma_hour"]))
        new = next_profile(current, amount, txn_hour(ts))

        pipe = self.r.pipeline(transaction=False)
        vk = f"vel:{payer}"
        pipe.zadd(vk, {f"{txn['txn_id']}|{amount}|{ts}": ts})
        pipe.zremrangebyscore(vk, "-inf", f"({ts - DAY_MS}")
        pipe.expire(vk, TTL)
        pipe.hset(f"prof:{payer}", mapping={"ewma_amt": new.ewma_amt, "ewma_hour": new.ewma_hour, "n": new.n})
        pipe.expire(f"prof:{payer}", PAYEES_TTL)
        pipe.sadd(f"devs:{payer}", device)
        pipe.expire(f"devs:{payer}", PAYEES_TTL)
        pipe.sadd(f"devacc:{device}", payer)
        pipe.expire(f"devacc:{device}", PAYEES_TTL)
        pipe.hset(f"last:{payer}", mapping={"lat": txn["lat"], "lon": txn["lon"], "ts": ts})
        pipe.expire(f"last:{payer}", TTL)
        pipe.sadd(f"payees:{payer}", payee)
        pipe.expire(f"payees:{payer}", PAYEES_TTL)
        fk = f"fanin:{payee}"
        pipe.zadd(fk, {payer: ts})
        pipe.zremrangebyscore(fk, "-inf", f"({ts - DAY_MS}")
        pipe.expire(fk, TTL)
        pipe.execute()
