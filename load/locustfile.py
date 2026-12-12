"""Locust load test for the gateway (spec: 100 / 500 / 1,000 transactions per second).

Half the traffic is the synchronous path (POST /v1/score, the payment app waiting for a decision), half
the asynchronous path (POST /v1/transactions, 202 then Kafka). Every request carries a fresh txn_id so
idempotency never short-circuits it. Run through load/run_load.py, which records p50/p99 per rate.

Env: RISKAURA_LOAD_RATE (requests/s per user, default 5), RISKAURA_DEV_PASSWORD, RISKAURA_LOAD_POOL.
"""
from __future__ import annotations

import itertools
import os
import threading
import time
import uuid

from locust import constant_throughput, events, task
from locust.contrib.fasthttp import FastHttpUser

_POOL: list[dict] = []
_ids = itertools.count()
_lock = threading.Lock()
_RUN = uuid.uuid4().hex[:6]


@events.init.add_listener
def _build_pool(environment, **_kw) -> None:
    """Pre-generate realistic transactions once, so request time is not spent simulating."""
    from simulator.api import records_for_stream
    from simulator.config import SimConfig
    from simulator.engine import Simulator

    n = int(os.environ.get("RISKAURA_LOAD_POOL", "20000"))
    sim = Simulator(SimConfig(n_users=20_000, days=1, seed=11))
    df = sim.day(0).head(n)      # ~30k rows a day; next_txn() wraps around with fresh ids
    _POOL.extend(records_for_stream(df, int(time.time() * 1000)))


def next_txn() -> dict:
    with _lock:
        i = next(_ids)
    t = dict(_POOL[i % len(_POOL)])
    # unique per request across forked Locust processes (each has its own counter) and pool wrap-around
    t["txn_id"] = f"L{_RUN}{os.getpid() % 100000:05d}{i:09d}"
    return t


class GatewayUser(FastHttpUser):
    wait_time = constant_throughput(float(os.environ.get("RISKAURA_LOAD_RATE", "5")))

    def on_start(self) -> None:
        pw = os.environ.get("RISKAURA_DEV_PASSWORD", "riskaura-dev")
        r = self.client.post("/v1/auth/login", json={"username": "analyst", "password": pw})
        self.headers = {"Authorization": f"Bearer {r.json()['access_token']}"}

    @task
    def score(self) -> None:
        with self.client.post("/v1/score", json=next_txn(), headers=self.headers, name="POST /v1/score",
                              catch_response=True) as r:
            if r.status_code != 200:
                r.failure(f"status {r.status_code}")
            elif r.json().get("degraded"):
                r.failure("degraded decision")

    @task
    def ingest(self) -> None:
        with self.client.post("/v1/transactions", json=next_txn(), headers=self.headers,
                              name="POST /v1/transactions", catch_response=True) as r:
            if r.status_code != 202:
                r.failure(f"status {r.status_code}")
