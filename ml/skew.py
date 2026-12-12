"""Training-serving skew check (feature 20).

Replays the transactions through the online feature store (Redis, features 13-17) in event-time order,
then compares the features served online for a random sample of txn_ids with the offline features
from ``ml.features_offline``. Per feature it reports the share of sampled rows that disagree; the
check fails when any feature's mismatch rate is above ``tolerance``.

The replay builds Redis state from scratch, so the store must start empty. The CLI refuses a
non-empty Redis database instead of flushing it.

CLI: ``python -m ml.skew --data-dir data/simulated --redis-url redis://localhost:6379/15 --sample 500``
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ml.features_offline import build_features, load_transactions, to_epoch_ms
from services.feature.features import FEATURE_NAMES, OnlineFeatureStore

DEFAULT_TOLERANCE = 0.001   # at most 0.1% of sampled rows may disagree on any single feature
RTOL = 1e-6
ATOL = 1e-6


@dataclass
class SkewReport:
    n_sampled: int
    mismatch_rate: dict[str, float]
    tolerance: float

    @property
    def worst(self) -> tuple[str, float]:
        name = max(self.mismatch_rate, key=self.mismatch_rate.__getitem__)
        return name, self.mismatch_rate[name]

    @property
    def passed(self) -> bool:
        return all(rate <= self.tolerance for rate in self.mismatch_rate.values())

    def as_dict(self) -> dict[str, Any]:
        return {"n_sampled": self.n_sampled, "tolerance": self.tolerance, "passed": self.passed,
                "worst": {"feature": self.worst[0], "mismatch_rate": self.worst[1]},
                "mismatch_rate": self.mismatch_rate}


def compare(online: pd.DataFrame, offline: pd.DataFrame, features: list[str] | None = None,
            tolerance: float = DEFAULT_TOLERANCE) -> SkewReport:
    """Both frames are indexed by txn_id. Only ids present on both sides are compared; NaN == NaN."""
    names = features or FEATURE_NAMES
    ids = online.index.intersection(offline.index)
    on, off = online.loc[ids], offline.loc[ids]
    rates: dict[str, float] = {}
    for name in names:
        a = pd.to_numeric(on[name], errors="coerce").to_numpy(dtype=float)
        b = pd.to_numeric(off[name], errors="coerce").to_numpy(dtype=float)
        both_nan = np.isnan(a) & np.isnan(b)
        close = np.isclose(a, b, rtol=RTOL, atol=ATOL, equal_nan=False) | both_nan
        rates[name] = float((~close).mean()) if len(ids) else 0.0
    return SkewReport(n_sampled=len(ids), mismatch_rate=rates, tolerance=tolerance)


def online_features(store: OnlineFeatureStore, txns: pd.DataFrame, sample_ids: set[str]) -> pd.DataFrame:
    """Replay every transaction in event-time order (state must see the full history) and keep the
    online feature vector of the sampled ones."""
    rows = txns.copy()
    rows["event_time"] = to_epoch_ms(rows["event_time"])
    rows = rows.sort_values("event_time", kind="stable")
    out: dict[str, dict[str, float]] = {}
    for rec in rows.to_dict("records"):
        rec["amount"] = float(rec["amount"])
        feats = store.compute_and_update(rec)
        if rec["txn_id"] in sample_ids:
            out[rec["txn_id"]] = feats
    frame = pd.DataFrame.from_dict(out, orient="index")
    frame.index.name = "txn_id"
    return frame.reindex(columns=FEATURE_NAMES)


def check_skew(txns: pd.DataFrame, accounts: pd.DataFrame, redis_client: Any, *, sample_size: int = 500,
               seed: int = 0, tolerance: float = DEFAULT_TOLERANCE) -> SkewReport:
    """Run the full check against an empty Redis client (sync redis or fakeredis)."""
    store = OnlineFeatureStore(redis_client)
    store.register_accounts(list(zip(accounts["account_id"], to_epoch_ms(accounts["created_at"]).tolist(),
                                     strict=True)))
    offline = build_features(txns, accounts).set_index("txn_id")
    ids = offline.index.to_numpy()
    rng = np.random.default_rng(seed)
    sample = rng.choice(ids, size=min(sample_size, len(ids)), replace=False)
    online = online_features(store, txns, set(sample.tolist()))
    return compare(online, offline.loc[sample], tolerance=tolerance)


def main(argv: list[str] | None = None) -> int:
    import redis

    p = argparse.ArgumentParser(prog="ml.skew", description="Training-serving skew check")
    p.add_argument("--data-dir", default="data/simulated")
    p.add_argument("--redis-url", required=True, help="a dedicated, empty Redis DB (e.g. /15)")
    p.add_argument("--sample", type=int, default=500)
    p.add_argument("--tolerance", type=float, default=DEFAULT_TOLERANCE)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", default="reports/skew.json")
    args = p.parse_args(argv)

    client = redis.Redis.from_url(args.redis_url, decode_responses=True)
    if client.dbsize() != 0:
        print("refusing to run: the Redis database is not empty (use a dedicated DB index)", file=sys.stderr)
        return 2
    txns = load_transactions(args.data_dir)
    accounts = pd.read_parquet(Path(args.data_dir) / "accounts.parquet")
    try:
        report = check_skew(txns, accounts, client, sample_size=args.sample, seed=args.seed,
                            tolerance=args.tolerance)
    finally:
        client.flushdb()  # we only ever run against an empty DB, so leave it empty again
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report.as_dict(), indent=2, allow_nan=False))
    name, rate = report.worst
    print(f"sampled={report.n_sampled} worst={name} mismatch={rate:.4%} tolerance={args.tolerance:.2%} "
          f"-> {'PASS' if report.passed else 'FAIL'}")
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
