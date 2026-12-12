"""Helpers shared by the integration and chaos tests: talk to the running Compose stack."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any

import httpx

GATEWAY = os.environ.get("RISKAURA_GATEWAY", "http://localhost:8000")
BOOTSTRAP = os.environ.get("RISKAURA_KAFKA", "localhost:9092")
ROOT = Path(__file__).resolve().parents[2]
DOCKER = shutil.which("docker") or r"C:\Program Files\Docker\Docker\resources\bin\docker.exe"
COMPOSE = [DOCKER, "compose", "--profile", "core", "--profile", "services"]


def login() -> str:
    pw = os.environ.get("RISKAURA_DEV_PASSWORD", "riskaura-dev")
    r = httpx.post(f"{GATEWAY}/v1/auth/login", json={"username": "analyst", "password": pw}, timeout=10)
    r.raise_for_status()
    return r.json()["access_token"]


def make_txns(n: int) -> list[dict[str, Any]]:
    """n valid transactions with ids unique to this call, timed from now."""
    from simulator.api import records_for_stream
    from simulator.config import SimConfig
    from simulator.engine import Simulator

    sim = Simulator(SimConfig(n_users=2_000, days=1, seed=int(time.time() * 1000) % 100_000))
    recs = records_for_stream(sim.day(0).head(n), int(time.time() * 1000))
    run = uuid.uuid4().hex[:6]
    for r in recs:
        r["txn_id"] = f"{r['txn_id'][:20]}S{run}"
    assert len({r["txn_id"] for r in recs}) == len(recs) == n
    return recs


def compose(*args: str, timeout: float = 180) -> None:
    subprocess.run([*COMPOSE, *args], check=True, timeout=timeout, capture_output=True, cwd=ROOT)


def produce_raw(records: list[Any], topic: str = "txn.raw") -> None:
    """Write straight to Kafka, bypassing the gateway (dicts as JSON, bytes as they are)."""
    from confluent_kafka import Producer

    p = Producer({"bootstrap.servers": BOOTSTRAP})
    for r in records:
        if isinstance(r, bytes):
            p.produce(topic, value=r)
        else:
            p.produce(topic, key=r["payer_id"], value=json.dumps(r).encode())
    assert p.flush(30) == 0, "not every record reached Kafka"


def wait_http(url: str, timeout: float = 120) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if httpx.get(url, timeout=3).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(2)
    raise TimeoutError(url)


class DecisionWatcher:
    """Consumes txn.decision from 'now' and counts decisions per txn_id (to spot losses and duplicates)."""

    def __init__(self, topic: str = "txn.decision") -> None:
        from confluent_kafka import Consumer

        self.c = Consumer({"bootstrap.servers": BOOTSTRAP, "group.id": f"watch-{uuid.uuid4().hex}",
                           "auto.offset.reset": "latest", "enable.auto.commit": False})
        self.c.subscribe([topic])
        self.seen: dict[str, list[dict[str, Any]]] = {}
        deadline = time.time() + 30
        while not self.c.assignment() and time.time() < deadline:
            self.c.poll(0.5)
        assert self.c.assignment(), f"could not join a consumer group on {topic}"

    def drain(self, want: set[str], timeout: float) -> set[str]:
        """Poll until every id in ``want`` was seen or time runs out; return the missing ids."""
        deadline = time.time() + timeout
        while want - set(self.seen) and time.time() < deadline:
            self.poll(1.0)
        self.poll(3.0)   # a short grace period to catch late duplicates
        return want - set(self.seen)

    def poll(self, timeout: float) -> None:
        end = time.time() + timeout
        while time.time() < end:
            m = self.c.poll(0.5)
            if m is None or m.error():
                continue
            try:
                d = json.loads(m.value())
            except ValueError:
                continue
            tid = d.get("txn_id")
            if tid:
                self.seen.setdefault(tid, []).append(d)

    def duplicates(self, ids: set[str]) -> dict[str, int]:
        return {t: len(v) for t, v in self.seen.items() if t in ids and len(v) > 1}

    def close(self) -> None:
        self.c.close()


def post_all(token: str, txns: list[dict[str, Any]], path: str = "/v1/transactions",
             retries: int = 0) -> dict[str, int]:
    """POST each txn, retrying 503/connection errors up to ``retries`` times; returns txn_id -> status."""
    out: dict[str, int] = {}
    with httpx.Client(base_url=GATEWAY, headers={"Authorization": f"Bearer {token}"}, timeout=10) as http:
        for t in txns:
            for attempt in range(retries + 1):
                try:
                    code = http.post(path, json=t).status_code
                except httpx.HTTPError:
                    code = 0
                if code not in (0, 503) or attempt == retries:
                    break
                time.sleep(2)
            out[t["txn_id"]] = code
    return out
