"""End-to-end smoke test against the running Compose stack (core + services profiles).

gateway POST /v1/transactions -> txn.raw -> feature service -> txn.features -> scoring -> txn.decision.
Run with scripts/smoke.ps1, or: RISKAURA_INTEGRATION=1 pytest -m integration tests/integration
"""
import os
import time
import uuid

import httpx
import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.environ.get("RISKAURA_INTEGRATION") != "1", reason="set RISKAURA_INTEGRATION=1"),
]

GATEWAY = os.environ.get("RISKAURA_GATEWAY", "http://localhost:8000")
BOOTSTRAP = os.environ.get("RISKAURA_KAFKA", "localhost:9092")
N = int(os.environ.get("RISKAURA_SMOKE_N", "100"))
TIMEOUT_S = float(os.environ.get("RISKAURA_SMOKE_TIMEOUT", "120"))


@pytest.fixture(scope="module")
def token() -> str:
    pw = os.environ.get("RISKAURA_DEV_PASSWORD", "riskaura-dev")
    r = httpx.post(f"{GATEWAY}/v1/auth/login", json={"username": "analyst", "password": pw}, timeout=10)
    r.raise_for_status()
    return r.json()["access_token"]


@pytest.fixture(scope="module")
def txns() -> list[dict]:
    from simulator.api import records_for_stream
    from simulator.config import SimConfig
    from simulator.engine import Simulator

    sim = Simulator(SimConfig(n_users=2_000, days=1, seed=int(time.time()) % 100_000))
    recs = records_for_stream(sim.day(0).head(N), int(time.time() * 1000))
    run = uuid.uuid4().hex[:6]                       # unique ids so reruns are not deduplicated
    for r in recs:
        r["txn_id"] = f"{r['txn_id'][:20]}S{run}"
    assert len({r["txn_id"] for r in recs}) == len(recs) == N
    return recs


def test_stack_is_healthy():
    for port in (8000, 8002, 8003, 8005):
        assert httpx.get(f"http://localhost:{port}/healthz", timeout=5).status_code == 200, port
    assert httpx.get("http://localhost:8001/metrics", timeout=5).status_code == 200   # feature service


def test_async_path_produces_a_decision_for_every_transaction(token, txns):
    from confluent_kafka import Consumer

    c = Consumer({"bootstrap.servers": BOOTSTRAP, "group.id": f"smoke-{uuid.uuid4().hex}",
                  "auto.offset.reset": "latest", "enable.auto.commit": False})
    c.subscribe(["txn.decision"])
    deadline = time.time() + 20
    while not c.assignment() and time.time() < deadline:   # join the group before producing
        c.poll(0.5)
    assert c.assignment(), "could not join txn.decision consumer group"

    hdr = {"Authorization": f"Bearer {token}"}
    with httpx.Client(base_url=GATEWAY, headers=hdr, timeout=10) as http:
        for t in txns:
            r = http.post("/v1/transactions", json=t)
            assert r.status_code == 202, (r.status_code, r.text[:300])

    import json
    want = {t["txn_id"] for t in txns}
    got: dict[str, dict] = {}
    deadline = time.time() + TIMEOUT_S
    while want - set(got) and time.time() < deadline:
        m = c.poll(1.0)
        if m is None or m.error():
            continue
        d = json.loads(m.value())
        if d.get("txn_id") in want:
            got[d["txn_id"]] = d
    c.close()
    missing = want - set(got)
    assert not missing, f"{len(missing)}/{N} transactions got no decision within {TIMEOUT_S}s"
    for d in got.values():
        assert d["decision"] in {"APPROVE", "REVIEW", "DECLINE"} and 0 <= d["risk_score"] <= 1
    # models from ./models are loaded (python -m ml.export_models), so decisions are not rules-only
    live = [d for d in got.values() if {"gbm", "anomaly"} <= set(d["layer_scores"]) and not d["degraded"]]
    assert len(live) == len(got), f"{len(got) - len(live)} decisions ran without the model layers"


def test_sync_score_path(token, txns):
    t = dict(txns[0], txn_id=txns[0]["txn_id"][:-1] + "Z")
    r = httpx.post(f"{GATEWAY}/v1/score", json=t, headers={"Authorization": f"Bearer {token}"}, timeout=10)
    assert r.status_code == 200, r.text[:300]
    assert r.json()["decision"] in {"APPROVE", "REVIEW", "DECLINE"}


def test_duplicate_transaction_is_not_ingested_twice(token, txns):
    r = httpx.post(f"{GATEWAY}/v1/transactions", json=txns[0], headers={"Authorization": f"Bearer {token}"},
                   timeout=10)
    assert r.status_code == 200 and r.json()["status"] == "duplicate"
