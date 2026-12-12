"""T57: Redis-down feature fallback. Parity between the Redis and Postgres stores, and processor wiring.

Postgres is SQLite in memory (same SQLAlchemy Core code as production); Redis is fakeredis.
"""
from __future__ import annotations

import json
import random
import threading
from typing import Any

import fakeredis
import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import create_engine, select
from sqlalchemy.pool import StaticPool

from services.common import metrics as M
from services.common.events import TOPIC_DLQ, TOPIC_FEATURES
from services.feature.fallback import PgFeatureStore, feature_history
from services.feature.features import FEATURE_NAMES, OnlineFeatureStore
from services.feature.main import FeatureProcessor, run

T0 = 1_788_000_000_000  # epoch ms
MIN = 60_000
HOUR = 3_600_000
ACCOUNTS = [(f"U{i}", T0 - (400 + i) * 86_400_000) for i in range(6)] + [("M1", T0 - 900 * 86_400_000)]


def make_txns(n: int, seed: int = 7) -> list[dict[str, Any]]:
    """In-order synthetic history over ~2 days across a few payers, payees, devices and cities."""
    rng = random.Random(seed)
    payers = [f"U{i}" for i in range(4)]
    payees = ["U4", "U5", "M1"]
    devices = ["D1", "D2", "D3"]
    cities = [(19.07, 72.88), (28.61, 77.20), (12.97, 77.59)]
    out = []
    t = T0
    for i in range(n):
        t += rng.randint(20, 40 * MIN)
        payer = rng.choice(payers)
        payee = rng.choice(payees)
        lat, lon = rng.choice(cities)
        out.append({
            "txn_id": f"T{i:04d}", "event_time": t, "payer_id": payer, "payee_id": payee,
            "payer_vpa": f"{payer.lower()}@okaxis", "payee_vpa": f"{payee.lower()}@okicici",
            "payee_type": "MERCHANT" if payee == "M1" else "PERSON",
            "amount": round(rng.uniform(20, 5000), 2), "txn_type": rng.choice(["P2P", "QR", "COLLECT"]),
            "channel": "APP", "device_id": rng.choice(devices), "lat": lat, "lon": lon,
            "pin_attempts": rng.randint(1, 3), "sim_changed_recently": rng.random() < 0.05,
        })
    return out


def assert_same(a: dict[str, float], b: dict[str, float]) -> None:
    assert set(a) == set(b) == set(FEATURE_NAMES)
    for k in FEATURE_NAMES:
        assert a[k] == pytest.approx(b[k], rel=1e-9, abs=1e-9), k


@pytest.fixture
def redis_store() -> OnlineFeatureStore:
    store = OnlineFeatureStore(fakeredis.FakeRedis(decode_responses=True))
    store.register_accounts(ACCOUNTS)
    return store


@pytest.fixture
def pg_store() -> PgFeatureStore:
    engine = create_engine("sqlite://", poolclass=StaticPool)
    store = PgFeatureStore(engine)
    store.create_schema()
    store.register_accounts(ACCOUNTS)
    return store


def test_redis_and_postgres_paths_give_the_same_features(redis_store, pg_store):
    for txn in make_txns(120):
        assert_same(redis_store.compute_and_update(txn), pg_store.compute_and_record(txn))
    assert pg_store.count_history() == 120


def test_fallback_after_redis_history_matches_pure_redis(redis_store, pg_store):
    """Records processed on the Redis path are also in Postgres, so a later fallback sees them."""
    txns = make_txns(80)
    expected = [redis_store.compute_and_update(t) for t in txns]
    for txn in txns[:50]:
        pg_store.record_history(txn)  # what the processor does on the Redis path
    for txn, exp in zip(txns[50:], expected[50:], strict=True):
        assert_same(pg_store.compute_and_record(txn), exp)


def test_recording_is_idempotent_for_redelivered_records(pg_store):
    txn = make_txns(1)[0]
    pg_store.compute_and_record(txn)
    pg_store.record_history(txn)
    assert pg_store.count_history() == 1


def test_fallback_excludes_the_current_transaction(pg_store):
    txn = make_txns(1)[0]
    pg_store.compute_and_record(txn)
    # the same txn_id again must not count itself as history
    again = pg_store.compute_and_record(txn)
    assert again["payer_cnt_24h"] == 0.0


class FakeProducer:
    def __init__(self) -> None:
        self.records: list[tuple[str, Any, dict[str, Any]]] = []

    def produce(self, topic: str, key: Any, value: dict[str, Any], headers: Any = None) -> None:
        self.records.append((topic, key, value))

    def flush(self) -> None:
        pass


class DownRedis:
    """Stands in for OnlineFeatureStore when the Redis server cannot be reached."""

    def compute_and_update(self, txn: dict[str, Any]) -> dict[str, float]:
        raise RedisConnectionError("redis is down")


def _raw(txn: dict[str, Any]) -> bytes:
    return json.dumps(txn).encode()


def test_processor_falls_back_to_postgres_when_redis_is_down(pg_store):
    txns = make_txns(5)
    producer = FakeProducer()
    processor = FeatureProcessor(DownRedis(), producer, fallback=pg_store)  # type: ignore[arg-type]
    before = M.FEATURE_SOURCE.labels("feature", "postgres")._value.get()
    for txn in txns:
        assert processor.handle(_raw(txn)) == "ok"
    assert [r[0] for r in producer.records] == [TOPIC_FEATURES] * 5
    assert all(r[2]["features_source"] == "postgres" for r in producer.records)
    assert set(producer.records[-1][2]["features"]) == set(FEATURE_NAMES)
    assert M.FEATURE_SOURCE.labels("feature", "postgres")._value.get() - before == 5
    assert pg_store.count_history() == 5


def test_processor_marks_redis_records_and_keeps_history(redis_store, pg_store):
    producer = FakeProducer()
    processor = FeatureProcessor(redis_store, producer, fallback=pg_store)
    for txn in make_txns(3):
        processor.handle(_raw(txn))
    assert all(r[2]["features_source"] == "redis" for r in producer.records)
    assert pg_store.count_history() == 3


def test_history_write_failure_does_not_stall_the_redis_path(redis_store):
    class BrokenPg(PgFeatureStore):
        def record_history(self, txn: dict[str, Any]) -> None:
            raise RuntimeError("postgres is down")

    producer = FakeProducer()
    processor = FeatureProcessor(redis_store, producer, fallback=BrokenPg(None))  # type: ignore[arg-type]
    assert processor.handle(_raw(make_txns(1)[0])) == "ok"
    assert producer.records[0][2]["features_source"] == "redis"


def test_without_a_fallback_redis_outage_is_retried_not_dropped():
    processor = FeatureProcessor(DownRedis(), FakeProducer())  # type: ignore[arg-type]
    with pytest.raises(RedisConnectionError):
        processor.handle(_raw(make_txns(1)[0]))


def test_bad_records_still_go_to_the_dlq_with_fallback(pg_store):
    producer = FakeProducer()
    processor = FeatureProcessor(DownRedis(), producer, fallback=pg_store)  # type: ignore[arg-type]
    assert processor.handle(b"not json") == "dlq"
    assert producer.records[0][0] == TOPIC_DLQ


class _Consumer:
    """Serves messages, then sets ``stop`` once they are drained (the run loop exits on the next check)."""

    def __init__(self, messages: list[bytes], stop: threading.Event) -> None:
        self.messages = list(messages)
        self.stop = stop
        self.committed = 0

    def subscribe(self, topics: list[str]) -> None:
        pass

    def poll(self, timeout: float):
        if not self.messages:
            self.stop.set()
            return None
        raw = self.messages.pop(0)

        class Msg:
            def error(self):
                return None

            def value(self):
                return raw

            def topic(self):
                return "txn.raw"

        return Msg()

    def commit(self, message, asynchronous: bool = False) -> None:
        self.committed += 1

    def close(self) -> None:
        pass


def test_run_loop_commits_every_record_on_the_fallback_path(pg_store):
    txns = make_txns(4)
    stop = threading.Event()
    consumer = _Consumer([_raw(t) for t in txns], stop)
    processor = FeatureProcessor(DownRedis(), FakeProducer(), fallback=pg_store)  # type: ignore[arg-type]
    counts = run(consumer, processor, stop, poll_timeout=0.01)
    assert counts["ok"] == 4
    assert consumer.committed == 4
    with pg_store.engine.connect() as conn:
        assert conn.execute(select(feature_history.c.txn_id)).all()
