"""Exactly-once decisions in PostgreSQL (T43).

Each scored batch is written in ONE database transaction:
  * one row per transaction in ``decisions`` (``txn_id`` is the primary key; ``ON CONFLICT DO NOTHING``);
  * the highest consumed offset per (consumer group, topic, partition) in ``processed_offsets``
    (only ever moved forward).
If the transaction fails, neither the decisions nor the offsets are stored, so the batch is replayed
after a restart. If it succeeds but the process dies before the Kafka side is updated, the replay
hits the primary key and the offset check, so no decision is stored twice.

Kafka publishing of decisions happens after the commit and is at-least-once; the ``decisions`` table
is the record of truth, keyed by ``txn_id``.

Schema: ``decisions`` already exists in ``db/init/001_schema.sql``; ``processed_offsets`` is added by
the Alembic revision ``0002_exactly_once``. ``metadata`` below mirrors both for SQLAlchemy Core.
"""
from __future__ import annotations

import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Engine

from services.common import audit, tracing

CONSUMER_GROUP = "scoring"
_JSON = sa.JSON().with_variant(JSONB(), "postgresql")
_TEXT_ARRAY = ARRAY(sa.Text()).with_variant(sa.JSON(), "sqlite")

metadata = sa.MetaData()
decisions = sa.Table(
    "decisions", metadata,
    sa.Column("txn_id", sa.Text, primary_key=True),
    sa.Column("payer_id", sa.Text, nullable=False),
    sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("decision", sa.Text, nullable=False),
    sa.Column("risk_score", sa.Float, nullable=False),
    sa.Column("layer_scores", _JSON, nullable=False),
    sa.Column("reason_codes", _TEXT_ARRAY, nullable=False),
    sa.Column("rules_fired", _TEXT_ARRAY, nullable=False),
    sa.Column("model_version", sa.Text, nullable=False),
    sa.Column("challenger_score", sa.Float),
    sa.Column("degraded", sa.Boolean, nullable=False),
    sa.Column("latency_ms", sa.Float, nullable=False),
)
processed_offsets = sa.Table(
    "processed_offsets", metadata,
    sa.Column("consumer_group", sa.Text, primary_key=True),
    sa.Column("topic", sa.Text, primary_key=True),
    sa.Column("partition", sa.Integer, primary_key=True),
    sa.Column("offset", sa.BigInteger, nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
)


@dataclass(frozen=True)
class Processed:
    """One consumed record. ``decision`` is None when the record went to the DLQ (still consumed)."""

    topic: str
    partition: int
    offset: int
    decision: dict[str, Any] | None = None


def _insert(engine: Engine):
    return pg_insert if engine.dialect.name == "postgresql" else sqlite_insert


def decision_row(d: dict[str, Any]) -> dict[str, Any]:
    decided_ms = int(d["decided_at"])
    return {
        "txn_id": str(d["txn_id"]), "payer_id": str(d["payer_id"]),
        "decided_at": datetime.fromtimestamp(decided_ms / 1000, tz=UTC),
        "decision": str(d["decision"]), "risk_score": float(d["risk_score"]),
        "layer_scores": dict(d.get("layer_scores") or {}),
        "reason_codes": list(d.get("reason_codes") or []), "rules_fired": list(d.get("rules_fired") or []),
        "model_version": str(d["model_version"]),
        "challenger_score": None if d.get("challenger_score") is None else float(d["challenger_score"]),
        "degraded": bool(d.get("degraded", False)), "latency_ms": float(d["latency_ms"]),
    }


class DecisionLedger:
    def __init__(self, engine: Engine, group: str = CONSUMER_GROUP):
        self.engine = engine
        self.group = group

    def last_offset(self, topic: str, partition: int) -> int | None:
        """Highest offset already committed for this group, or None when nothing was processed."""
        stmt = sa.select(processed_offsets.c.offset).where(
            processed_offsets.c.consumer_group == self.group,
            processed_offsets.c.topic == topic,
            processed_offsets.c.partition == partition,
        )
        with self.engine.connect() as conn:
            value = conn.execute(stmt).scalar()
        return None if value is None else int(value)

    def commit(self, records: Iterable[Processed], now: datetime | None = None) -> int:
        """Write a batch atomically. Returns how many new decisions were stored."""
        batch = list(records)
        if not batch:
            return 0
        with tracing.span("db.decisions.commit", attributes={"records": len(batch)}):
            return self._commit(batch, now)

    def _commit(self, batch: list[Processed], now: datetime | None) -> int:
        ins = _insert(self.engine)
        now = now or datetime.now(UTC)
        newest: dict[tuple[str, int], int] = {}
        inserted = 0
        with self.engine.begin() as conn:
            for rec in batch:
                if rec.decision is not None:
                    stmt = ins(decisions).values(**decision_row(rec.decision))
                    stmt = stmt.on_conflict_do_nothing(index_elements=["txn_id"])
                    inserted += conn.execute(stmt).rowcount or 0
                key = (rec.topic, rec.partition)
                newest[key] = max(newest.get(key, -1), rec.offset)
            for (topic, partition), offset in newest.items():
                row = {"consumer_group": self.group, "topic": topic, "partition": partition,
                       "offset": offset, "updated_at": now}
                stmt = ins(processed_offsets).values(**row)
                stmt = stmt.on_conflict_do_update(
                    index_elements=["consumer_group", "topic", "partition"],
                    set_={"offset": stmt.excluded.offset, "updated_at": stmt.excluded.updated_at},
                    where=processed_offsets.c.offset < stmt.excluded.offset,
                )
                conn.execute(stmt)
            # same transaction: the audit entry exists if and only if this batch's decisions do
            audit.append(conn, actor="scoring", action="decision_batch", entity_type="decisions",
                         entity_id=self.group, at=now,
                         details={"records": len(batch), "stored": inserted,
                                  "decisions": sum(1 for r in batch if r.decision is not None),
                                  "offsets": {f"{t}:{p}": o for (t, p), o in newest.items()}})
        return inserted

    def create_all(self) -> None:
        """Test helper and dev bootstrap. Production schema comes from init SQL and Alembic."""
        metadata.create_all(self.engine, tables=[decisions, processed_offsets])
        audit.AuditLog(self.engine).create_all()


class Outbox:
    """Stands in for the Kafka producer while a batch is open: messages are published only after the
    batch commits, so a rolled-back batch never leaks decisions downstream."""

    def __init__(self) -> None:
        self.messages: list[tuple[str, str | None, Any, dict[str, str] | None]] = []

    def produce(self, topic: str, key: str | None, value: Any, headers: dict[str, str] | None = None) -> None:
        self.messages.append((topic, key, value, headers))

    def flush(self) -> None:
        return None


class Source(Protocol):
    def poll(self, timeout: float) -> tuple[str, int, int, bytes | str] | None: ...
    def close(self) -> None: ...


def run_exactly_once(source: Source, ledger: DecisionLedger, handler: Callable[[Any, Outbox], dict[str, Any] | None],
                     producer: Any, stop: threading.Event, *, batch_size: int = 100,
                     poll_timeout: float = 0.5) -> dict[str, int]:
    """Consume ``(topic, partition, offset, value)`` records until ``stop`` is set.

    ``handler(value, outbox)`` scores one record (returns the decision or None for a DLQ'd record).
    Records whose offset is already in the ledger are skipped (replay after a restart). Each batch is
    committed in one transaction; only then are its outbox messages published. An exception leaves the
    open batch uncommitted, so it is replayed on restart. Returns counters.
    """
    counters = {"handled": 0, "skipped_duplicate": 0, "stored": 0}
    batch: list[Processed] = []
    outbox = Outbox()
    last_seen: dict[tuple[str, int], int | None] = {}

    def flush() -> None:
        if not batch:
            return
        counters["stored"] += ledger.commit(batch)
        for topic, key, value, headers in outbox.messages:
            producer.produce(topic, key, value, headers=headers)
        producer.flush()
        for rec in batch:
            last_seen[(rec.topic, rec.partition)] = rec.offset
        batch.clear()
        outbox.messages.clear()

    try:
        while not stop.is_set():
            msg = source.poll(poll_timeout)
            if msg is None:
                flush()
                continue
            topic, partition, offset, value = msg
            key = (topic, partition)
            if key not in last_seen:
                last_seen[key] = ledger.last_offset(topic, partition)
            done = last_seen[key]
            if done is not None and offset <= done:
                counters["skipped_duplicate"] += 1
                continue
            decision = handler(value, outbox)
            batch.append(Processed(topic, partition, offset, decision))
            counters["handled"] += 1
            if len(batch) >= batch_size:
                flush()
        flush()
    finally:
        source.close()
    return counters


class KafkaOffsetSource:  # pragma: no cover - needs a broker; exercised in the Compose smoke test
    """confluent-kafka consumer for ``run_exactly_once``. Offsets are NOT committed to Kafka: the
    ledger is the source of truth, so on assignment each partition seeks to ``ledger offset + 1``."""

    def __init__(self, bootstrap: str, ledger: DecisionLedger, topic: str):
        from confluent_kafka import Consumer

        self._ledger = ledger
        self.last_headers: dict[str, Any] = {}
        self._c = Consumer({"bootstrap.servers": bootstrap, "group.id": f"{ledger.group}-exactly-once",
                            "enable.auto.commit": False, "auto.offset.reset": "earliest",
                            "topic.metadata.refresh.interval.ms": 10000})
        self._c.subscribe([topic], on_assign=self._on_assign)

    def _on_assign(self, consumer, partitions) -> None:
        for tp in partitions:
            last = self._ledger.last_offset(tp.topic, tp.partition)
            if last is not None:
                tp.offset = last + 1
        consumer.assign(partitions)

    def poll(self, timeout: float) -> tuple[str, int, int, bytes] | None:
        msg = self._c.poll(timeout)
        if msg is None or msg.error():
            return None
        from services.common.tracing import headers_from_kafka

        self.last_headers = headers_from_kafka(msg.headers())
        return msg.topic(), msg.partition(), msg.offset(), msg.value()

    def close(self) -> None:
        self._c.close()


def rules_fingerprint(path: Path) -> tuple[str, int] | None:
    """(sha256, rule count) of a rules.json file, or None when the file is missing or unreadable."""
    import hashlib
    import json

    try:
        raw = path.read_bytes()
        rows = json.loads(raw)
    except (OSError, ValueError):
        return None
    return hashlib.sha256(raw).hexdigest(), len(rows) if isinstance(rows, list) else 0
