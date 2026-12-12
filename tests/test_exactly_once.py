import json
import threading
from datetime import UTC, datetime

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from services.scoring import ledger as L
from services.scoring.ledger import DecisionLedger, Outbox, Processed, decision_row, run_exactly_once


def _decision(txn_id: str, payer: str = "P1", decision: str = "APPROVE") -> dict:
    return {"txn_id": txn_id, "payer_id": payer, "decided_at": 1_767_225_600_000, "decision": decision,
            "risk_score": 0.1, "layer_scores": {"gbm": 0.1, "rules": 0.0}, "reason_codes": ["R1"],
            "rules_fired": [], "model_version": "v1", "challenger_score": None, "degraded": False,
            "latency_ms": 1.5}


class Feed:
    """A replayable 'topic': poll() hands out records in order and sets ``stop`` once they run out."""

    def __init__(self, records):
        self.records = list(records)
        self.pos = 0
        self.closed = False
        self.stop = threading.Event()

    def poll(self, timeout):
        if self.pos >= len(self.records):
            self.stop.set()
            return None
        rec = self.records[self.pos]
        self.pos += 1
        return rec

    def close(self):
        self.closed = True


class Recorder:
    def __init__(self):
        self.sent = []

    def produce(self, topic, key, value, headers=None):
        self.sent.append((topic, key, value))

    def flush(self):
        pass


def _handler(value, outbox: Outbox):
    if value == b"bad":
        outbox.produce("txn.dlq", None, {"reason": "BAD_RECORD"})
        return None
    body = json.loads(value)
    outbox.produce("txn.decision", body["payer_id"], body)
    return body


def _records(n: int, bad_at: tuple[int, ...] = (), topic: str = "txn.features", partition: int = 0):
    out = []
    for i in range(n):
        value = b"bad" if i in bad_at else json.dumps(_decision(f"T{i}", payer=f"P{i % 3}")).encode()
        out.append((topic, partition, i, value))
    return out


@pytest.fixture
def ledger(tmp_path):
    led = DecisionLedger(sa.create_engine(f"sqlite:///{tmp_path / 'd.db'}"))
    led.create_all()
    return led


def _count(led: DecisionLedger, table) -> int:
    with led.engine.connect() as c:
        return c.execute(sa.select(sa.func.count()).select_from(table)).scalar()


def test_each_good_record_is_stored_once_and_bad_ones_are_consumed(ledger):
    feed = Feed(_records(7, bad_at=(2,)))
    recorder = Recorder()
    counters = run_exactly_once(feed, ledger, _handler, recorder, feed.stop, batch_size=3, poll_timeout=0)
    assert counters["handled"] == 7 and counters["stored"] == 6
    assert _count(ledger, L.decisions) == 6
    assert ledger.last_offset("txn.features", 0) == 6
    assert sum(1 for t, *_ in recorder.sent if t == "txn.dlq") == 1
    assert feed.closed


def test_restart_replays_everything_without_duplicates(ledger):
    records = _records(5)
    first = Feed(records)
    run_exactly_once(first, ledger, _handler, Recorder(), first.stop,
                     batch_size=2, poll_timeout=0)
    assert _count(ledger, L.decisions) == 5
    # Kafka re-delivers from the beginning (offsets were never committed to Kafka): nothing new is stored.
    again = Feed(records)
    recorder = Recorder()
    counters = run_exactly_once(again, ledger, _handler, recorder, again.stop,
                                batch_size=2, poll_timeout=0)
    assert counters["skipped_duplicate"] == 5 and counters["handled"] == 0
    assert _count(ledger, L.decisions) == 5 and recorder.sent == []


def test_failed_batch_is_rolled_back_and_replayed_once(ledger, monkeypatch):
    records = _records(6)
    real_commit = DecisionLedger.commit
    calls = {"n": 0}

    def flaky(self, batch, now=None):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("database went away mid-transaction")
        return real_commit(self, batch, now)

    monkeypatch.setattr(DecisionLedger, "commit", flaky)
    feed = Feed(records)
    recorder = Recorder()
    with pytest.raises(RuntimeError):
        run_exactly_once(feed, ledger, _handler, recorder, feed.stop,
                         batch_size=2, poll_timeout=0)
    assert _count(ledger, L.decisions) == 2                 # only the first batch is durable
    assert ledger.last_offset("txn.features", 0) == 1
    assert all(t == "txn.decision" for t, *_ in recorder.sent) and len(recorder.sent) == 2  # no leaked outbox

    monkeypatch.setattr(DecisionLedger, "commit", real_commit)
    restart = Feed(records)                                  # the consumer resumes from the stored offset
    counters = run_exactly_once(restart, ledger, _handler, recorder, restart.stop,
                                batch_size=2, poll_timeout=0)
    assert counters["skipped_duplicate"] == 2 and counters["stored"] == 4
    assert _count(ledger, L.decisions) == 6
    assert len({r[0] for r in ledger.engine.connect().execute(sa.select(L.decisions.c.txn_id)).all()}) == 6


def test_decision_already_stored_without_offset_is_not_duplicated(ledger):
    # Crash after the decision insert but before the offset row: the replay must not add a second row.
    ledger.commit([Processed("txn.features", 0, 0, _decision("T0"))])
    with ledger.engine.begin() as c:
        c.execute(L.processed_offsets.delete())
    feed = Feed(_records(1))
    counters = run_exactly_once(feed, ledger, _handler, Recorder(), feed.stop,
                                batch_size=5, poll_timeout=0)
    assert counters["handled"] == 1 and counters["stored"] == 0
    assert _count(ledger, L.decisions) == 1
    assert ledger.last_offset("txn.features", 0) == 0


def test_offsets_only_move_forward(ledger):
    ledger.commit([Processed("t", 1, 10, _decision("A"))])
    ledger.commit([Processed("t", 1, 4, None)])          # an older offset must not win
    assert ledger.last_offset("t", 1) == 10
    assert ledger.last_offset("t", 2) is None


def test_decision_row_maps_epoch_ms_and_lists():
    row = decision_row({**_decision("X", decision="DECLINE"), "challenger_score": 0.7})
    assert row["decided_at"] == datetime(2026, 1, 1, tzinfo=UTC)
    assert row["decision"] == "DECLINE" and row["challenger_score"] == 0.7
    assert row["reason_codes"] == ["R1"] and row["layer_scores"] == {"gbm": 0.1, "rules": 0.0}


def test_outbox_is_empty_until_the_batch_commits(ledger):
    seen_before_commit = []
    real_commit = DecisionLedger.commit

    def spy(self, batch, now=None):
        seen_before_commit.append(len(recorder.sent))
        return real_commit(self, batch, now)

    recorder = Recorder()
    feed = Feed(_records(2))
    DecisionLedger.commit = spy
    try:
        run_exactly_once(feed, ledger, _handler, recorder, feed.stop,
                         batch_size=5, poll_timeout=0)
    finally:
        DecisionLedger.commit = real_commit
    assert seen_before_commit == [0] and len(recorder.sent) == 2


def test_migration_0002_creates_offsets_table(tmp_path):
    url = f"sqlite:///{(tmp_path / 'm.db').as_posix()}"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")
    insp = sa.inspect(sa.create_engine(url))
    assert insp.has_table("processed_offsets") and insp.has_table("decisions")
    cols = {c["name"] for c in insp.get_columns("processed_offsets")}
    assert cols == {"consumer_group", "topic", "partition", "offset", "updated_at"}
    command.downgrade(cfg, "0001_users")
    assert not sa.inspect(sa.create_engine(url)).has_table("processed_offsets")
