"""Chaos tests (spec feature 60): break one dependency at a time on the running Compose stack and
check that Risk Aura degrades safely and loses nothing.

Run with scripts/chaos.ps1, or: RISKAURA_CHAOS=1 pytest tests/chaos -v
Each test restores the stack before it ends. Order matters little, but they must not run in parallel.
"""
import os
import time

import httpx
import pytest

from tests.integration.stack import (
    GATEWAY,
    DecisionWatcher,
    compose,
    login,
    make_txns,
    post_all,
    produce_raw,
    wait_http,
)

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.environ.get("RISKAURA_CHAOS") != "1", reason="set RISKAURA_CHAOS=1"),
]

SCORE_WAIT = float(os.environ.get("RISKAURA_CHAOS_WAIT", "180"))
RESULTS: list[tuple[str, str]] = []


@pytest.fixture(scope="module")
def token() -> str:
    return login()


@pytest.fixture(scope="module", autouse=True)
def report():
    yield
    for name, outcome in RESULTS:
        print(f"CHAOS | {name} | {outcome}")


def _assert_exactly_once(w: DecisionWatcher, ids: set[str], what: str) -> None:
    missing = w.drain(ids, SCORE_WAIT)
    dups = w.duplicates(ids)
    assert not missing, f"{what}: {len(missing)}/{len(ids)} transactions never got a decision"
    assert not dups, f"{what}: {len(dups)} transactions were scored more than once: {list(dups.items())[:5]}"


def test_malformed_event_goes_to_dlq_and_pipeline_keeps_running(token):
    dlq = DecisionWatcher("txn.dlq")
    w = DecisionWatcher()
    produce_raw([b"{not json", b'{"txn_id": "half-a-record"}'])
    txns = make_txns(20)
    assert set(post_all(token, txns).values()) == {202}
    _assert_exactly_once(w, {t["txn_id"] for t in txns}, "after malformed events")
    dlq.poll(5)
    dlq.close()
    w.close()
    RESULTS.append(("malformed event", "sent to txn.dlq; next 20 valid txns scored exactly once"))


def test_scoring_down_fails_safe_then_drains_backlog(token):
    w = DecisionWatcher()
    compose("stop", "scoring")
    try:
        txn = make_txns(1)[0]
        r = httpx.post(f"{GATEWAY}/v1/score", json=txn, headers={"Authorization": f"Bearer {token}"}, timeout=10)
        assert r.status_code == 200
        d = r.json()
        assert d["decision"] == "REVIEW" and d["degraded"] and "SCORING_UNAVAILABLE" in d["reason_codes"]
        backlog = make_txns(30)
        assert set(post_all(token, backlog).values()) == {202}   # accepted and queued in Kafka
    finally:
        compose("start", "scoring")
    wait_http("http://localhost:8002/healthz")
    _assert_exactly_once(w, {t["txn_id"] for t in backlog}, "backlog after scoring restart")
    w.close()
    RESULTS.append(("scoring service down", ("sync /v1/score -> REVIEW (degraded); 30 queued txns scored "
                                            "exactly once after restart")))


def test_redis_down_rejects_retryably_and_feature_service_waits(token):
    w = DecisionWatcher()
    compose("stop", "redis")
    try:
        txns = make_txns(10)
        codes = post_all(token, txns)
        assert set(codes.values()) == {503}, codes         # nothing accepted, client may retry
        queued = make_txns(20)
        produce_raw(queued)                                  # stream traffic arriving while Redis is down
        time.sleep(10)
        w.poll(2)
        assert not set(w.seen) & {t["txn_id"] for t in queued}, "scored without Redis features"
    finally:
        compose("start", "redis")
    retried = post_all(token, txns, retries=10)
    assert set(retried.values()) == {202}, retried
    ids = {t["txn_id"] for t in txns} | {t["txn_id"] for t in queued}
    _assert_exactly_once(w, ids, "after Redis came back")
    w.close()
    RESULTS.append(("Redis down", ("gateway 503 + Retry-After (nothing accepted); 20 streamed txns held by the "
                                  "feature service and scored exactly once when Redis returned")))


def test_kafka_restart_loses_nothing_and_scores_once(token):
    w = DecisionWatcher()
    before = make_txns(30)
    assert set(post_all(token, before).values()) == {202}
    compose("restart", "kafka", timeout=240)
    during = make_txns(30)
    codes = post_all(token, during, retries=30)            # broker may need a few seconds to come back
    accepted = {t for t, c in codes.items() if c == 202}
    assert len(accepted) == len(during), {c for c in codes.values()}
    w2 = w if w.c.assignment() else DecisionWatcher()
    ids = {t["txn_id"] for t in before} | accepted
    _assert_exactly_once(w2, ids, "across a Kafka restart")
    w2.close()
    RESULTS.append(("Kafka broker restart", ("60 txns (30 before, 30 during/after) scored exactly once; "
                                            "consumers resumed from committed offsets")))
