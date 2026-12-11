"""Online feature computation on Redis (features 13-17).

Contract: features for a transaction use only events strictly *before* it was processed
(state is read first, then updated), so there is no leakage of the current or future events.

Redis keys (all expire after 48 h of inactivity unless noted):
  vel:{payer}     ZSET  member "txn_id|amount", score event_time ms
  prof:{payer}    HASH  ewma_amt, ewma_hour, n
  devs:{payer}    SET   device ids used by payer
  devacc:{device} SET   accounts that used the device
  last:{payer}    HASH  lat, lon, ts
  payees:{payer}  SET   payees paid before                     (30 days)
  fanin:{payee}   ZSET  member payer, score event_time ms
  acct:{id}       HASH  created (ms)                           (no expiry; loaded from accounts table)
"""
from __future__ import annotations

import math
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
        ts = int(txn["event_time"])
        payer, payee, device = txn["payer_id"], txn["payee_id"], txn["device_id"]
        amount = float(txn["amount"])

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

        f: dict[str, float] = {}
        f["amount"] = amount
        f["log_amount"] = math.log1p(amount)
        hour = (ts // 3_600_000 + 5.5) % 24          # IST
        f["hour"] = hour
        f["is_night"] = float(hour < 5)

        # velocity
        events = []
        for m in vel:
            # member "txn_id|amount"; score is not returned, so the timestamp is stored in the member too
            parts = m.split("|")
            events.append((int(parts[2]), float(parts[1])))
        for w, span in WINDOWS.items():
            sel = [a for t, a in events if t > ts - span]
            f[f"payer_cnt_{w}"] = float(len(sel))
            f[f"payer_amt_{w}"] = float(sum(sel))

        # behavioural profile
        n = int(prof.get("n", 0)) if prof else 0
        ewma_amt = float(prof.get("ewma_amt", amount)) if prof else amount
        ewma_hour = float(prof.get("ewma_hour", hour)) if prof else hour
        f["amount_vs_ewma"] = amount / max(ewma_amt, 1.0) if n else 1.0
        dh = abs(hour - ewma_hour)
        f["hour_dev"] = min(dh, 24 - dh) if n else 0.0
        f["profile_n"] = float(n)

        # device
        is_new_device = float(not known_dev and n > 0)
        f["is_new_device"] = is_new_device
        f["device_accounts"] = float(dev_n + (0 if dev_has_payer else 1))
        f["new_device_large_amount"] = float(is_new_device and amount > 3 * max(ewma_amt, 1.0))

        # location
        if last:
            dist = haversine_km(float(last["lat"]), float(last["lon"]), float(txn["lat"]), float(txn["lon"]))
            dt_s = max((ts - int(last["ts"])) / 1000.0, 0.0)
            f["distance_km"] = dist
            f["travel_speed_kmh"] = dist / (max(dt_s, MIN_DT_S) / 3600.0)
            f["secs_since_last"] = dt_s
        else:
            f["distance_km"] = 0.0
            f["travel_speed_kmh"] = 0.0
            f["secs_since_last"] = -1.0

        # payee
        f["is_first_time_payee"] = float(not known_payee)
        f["payee_account_age_days"] = (ts - int(payee_c)) / DAY_MS if payee_c else -1.0
        f["payer_account_age_days"] = (ts - int(payer_c)) / DAY_MS if payer_c else -1.0
        f["payee_fanin_24h"] = float(len(set(fanin) | {payer}))

        # passthrough / categorical
        f["pin_attempts"] = float(txn.get("pin_attempts", 1))
        f["sim_changed_recently"] = float(bool(txn.get("sim_changed_recently", False)))
        tt = txn.get("txn_type")
        f["is_collect"] = float(tt == "COLLECT")
        f["is_qr"] = float(tt == "QR")
        f["is_refund"] = float(tt == "REFUND")
        f["payee_is_merchant"] = float(txn.get("payee_type") == "MERCHANT")
        return f

    def update(self, txn: dict[str, Any]) -> None:
        ts = int(txn["event_time"])
        payer, payee, device = txn["payer_id"], txn["payee_id"], txn["device_id"]
        amount = float(txn["amount"])
        hour = (ts // 3_600_000 + 5.5) % 24

        prof = self.r.hgetall(f"prof:{payer}")
        n = int(prof.get("n", 0)) if prof else 0
        if n:
            ewma_amt = (1 - EWMA_ALPHA) * float(prof["ewma_amt"]) + EWMA_ALPHA * amount
            # circular mean is overkill here; nudge the hour along the shorter arc
            eh = float(prof["ewma_hour"])
            d = ((hour - eh + 12) % 24) - 12
            ewma_hour = (eh + EWMA_ALPHA * d) % 24
        else:
            ewma_amt, ewma_hour = amount, hour

        pipe = self.r.pipeline(transaction=False)
        vk = f"vel:{payer}"
        pipe.zadd(vk, {f"{txn['txn_id']}|{amount}|{ts}": ts})
        pipe.zremrangebyscore(vk, "-inf", f"({ts - DAY_MS}")
        pipe.expire(vk, TTL)
        pipe.hset(f"prof:{payer}", mapping={"ewma_amt": ewma_amt, "ewma_hour": ewma_hour, "n": n + 1})
        pipe.expire(f"prof:{payer}", 30 * 86_400)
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
