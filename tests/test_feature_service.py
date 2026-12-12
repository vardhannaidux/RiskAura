import json
import threading

import fakeredis
import pytest

from services.common.events import TOPIC_DLQ, TOPIC_FEATURES, TOPIC_RAW, InMemoryProducer
from services.feature import main as fmain
from services.feature.features import FEATURE_NAMES, OnlineFeatureStore


def make_txn(i: int = 1, **over) -> dict:
    base = {
        "txn_id": f"T{i:04d}", "event_time": 1_700_000_000_000 + i * 1000,
        "payer_id": "U1", "payer_vpa": "u1@bank", "payee_id": "M9", "payee_vpa": "m9@bank",
        "payee_type": "MERCHANT", "amount": 250.0, "txn_type": "P2P", "channel": "APP",
        "device_id": "D1", "lat": 12.97, "lon": 77.59, "pin_attempts": 1,
    }
    base.update(over)
    return base


class Msg:
    def __init__(self, value, topic=TOPIC_RAW, err=None):
        self._v, self._t, self._e = value, topic, err

    def value(self):
        return self._v

    def topic(self):
        return self._t

    def error(self):
        return self._e


class FakeConsumer:
    def __init__(self, messages):
        self.messages = list(messages)
        self.subscribed = None
        self.committed = []
        self.closed = False
        self.stop: threading.Event | None = None

    def subscribe(self, topics):
        self.subscribed = topics

    def poll(self, timeout):
        if not self.messages:
            if self.stop is not None:
                self.stop.set()
            return None
        return self.messages.pop(0)

    def commit(self, message, asynchronous=False):
        self.committed.append(message)

    def close(self):
        self.closed = True


class FlakyStore:
    """Wraps a real store; raises on the first N calls to simulate a Redis outage."""

    def __init__(self, inner, failures):
        self.inner = inner
        self.failures = failures

    def compute_and_update(self, txn):
        if self.failures > 0:
            self.failures -= 1
            raise ConnectionError("redis down")
        return self.inner.compute_and_update(txn)


@pytest.fixture
def store():
    return OnlineFeatureStore(fakeredis.FakeRedis(decode_responses=True))


def test_handle_emits_features_keyed_by_payer(store):
    prod = InMemoryProducer()
    proc = fmain.FeatureProcessor(store, prod)
    assert proc.handle(json.dumps(make_txn(1)).encode()) == "ok"
    out = prod.on(TOPIC_FEATURES)
    assert len(out) == 1
    assert [k for t, k, _ in prod.messages if t == TOPIC_FEATURES] == ["U1"]
    assert out[0]["txn_id"] == "T0001"
    assert set(FEATURE_NAMES) <= set(out[0]["features"])
    assert out[0]["features"]["amount"] == 250.0


def test_features_use_state_before_current_txn(store):
    prod = InMemoryProducer()
    proc = fmain.FeatureProcessor(store, prod)
    proc.handle(json.dumps(make_txn(1)).encode())
    proc.handle(json.dumps(make_txn(2)).encode())
    first, second = prod.on(TOPIC_FEATURES)
    assert first["features"]["payer_cnt_1h"] == 0.0
    assert second["features"]["payer_cnt_1h"] == 1.0


def test_labels_are_stripped_from_output(store):
    prod = InMemoryProducer()
    fmain.FeatureProcessor(store, prod).handle(
        json.dumps(make_txn(1, label_is_fraud=True, label_scenario="MULE")).encode())
    out = prod.on(TOPIC_FEATURES)[0]
    assert "label_is_fraud" not in out and "label_scenario" not in out


@pytest.mark.parametrize("raw", [b"not json", b"[1,2]", b"null"])
def test_non_object_or_bad_json_goes_to_dlq(store, raw):
    prod = InMemoryProducer()
    assert fmain.FeatureProcessor(store, prod).handle(raw) == "dlq"
    dlq = prod.on(TOPIC_DLQ)
    assert len(dlq) == 1 and dlq[0]["reason"] == "json" and dlq[0]["source"] == "feature"
    assert prod.on(TOPIC_FEATURES) == []


def test_schema_violation_goes_to_dlq(store):
    prod = InMemoryProducer()
    bad = make_txn(1, amount=-5)
    assert fmain.FeatureProcessor(store, prod).handle(json.dumps(bad).encode()) == "dlq"
    dlq = prod.on(TOPIC_DLQ)[0]
    assert dlq["reason"] == "schema" and dlq["errors"]
    assert prod.on(TOPIC_FEATURES) == []


def test_run_commits_each_good_message_and_stops(store):
    prod = InMemoryProducer()
    stop = threading.Event()
    msgs = [Msg(json.dumps(make_txn(1)).encode()), Msg(b"junk"), Msg(json.dumps(make_txn(2)).encode())]
    cons = FakeConsumer(msgs)
    cons.stop = stop
    counts = fmain.run(cons, fmain.FeatureProcessor(store, prod), stop, poll_timeout=0)
    assert counts == {"ok": 2, "dlq": 1, "retried": 0}
    assert cons.subscribed == [TOPIC_RAW]
    assert len(cons.committed) == 3
    assert cons.closed is True
    assert len(prod.on(TOPIC_FEATURES)) == 2 and len(prod.on(TOPIC_DLQ)) == 1


def test_redis_failure_retries_without_commit(store):
    prod = InMemoryProducer()
    stop = threading.Event()
    cons = FakeConsumer([Msg(json.dumps(make_txn(1)).encode())])
    cons.stop = stop
    proc = fmain.FeatureProcessor(FlakyStore(store, failures=2), prod)
    counts = fmain.run(cons, proc, stop, retry_sleep=0, poll_timeout=0)
    # the same record fails twice (not DLQ'd), then succeeds on the third attempt
    assert counts == {"ok": 1, "dlq": 0, "retried": 2}
    assert prod.on(TOPIC_DLQ) == [] and len(prod.on(TOPIC_FEATURES)) == 1
    assert len(cons.committed) == 1
    assert cons.closed


def test_shutdown_during_outage_leaves_offset_uncommitted():
    class DownStore:
        def __init__(self, stop):
            self.stop = stop

        def compute_and_update(self, txn):
            self.stop.set()  # shutdown requested while Redis is down
            raise ConnectionError("redis down")

    stop = threading.Event()
    cons = FakeConsumer([Msg(json.dumps(make_txn(1)).encode())])
    counts = fmain.run(cons, fmain.FeatureProcessor(DownStore(stop), InMemoryProducer()), stop,
                       retry_sleep=0, poll_timeout=0)
    assert counts == {"ok": 0, "dlq": 0, "retried": 1}
    assert cons.committed == []
    assert cons.closed


def test_consumer_error_message_is_skipped_not_committed(store):
    prod = InMemoryProducer()
    stop = threading.Event()
    cons = FakeConsumer([Msg(None, err="broker down")])
    cons.stop = stop
    counts = fmain.run(cons, fmain.FeatureProcessor(store, prod), stop, poll_timeout=0)
    assert counts == {"ok": 0, "dlq": 0, "retried": 0}
    assert cons.committed == []


def test_stop_set_before_start_exits_immediately(store):
    stop = threading.Event()
    stop.set()
    cons = FakeConsumer([Msg(json.dumps(make_txn(1)).encode())])
    counts = fmain.run(cons, fmain.FeatureProcessor(store, InMemoryProducer()), stop)
    assert counts == {"ok": 0, "dlq": 0, "retried": 0}
    assert cons.closed and cons.messages
