"""Feature service loop: consume ``txn.raw``, compute online features, update Redis, produce ``txn.features``.

Output record: the scoring view of the transaction plus a ``features`` mapping, keyed by payer_id.
Bad records (not JSON, schema violations) go to ``txn.dlq`` and their offset is committed.
A Redis failure is *not* a bad record: when a Postgres fallback store is configured the features are
computed from the ``feature_history`` table instead (``features_source: "postgres"``); without one the
message is retried without committing its offset. Every record is also written to the Postgres history
(best effort while Redis is up) so the fallback has the full picture when Redis goes down.
Offsets are committed only after the output has been produced and flushed (at-least-once, with
the scoring guard making the downstream side effectively exactly-once).
"""
from __future__ import annotations

import json
import logging
import os
import signal
import threading
import time
from typing import Any, Protocol

from pydantic import ValidationError
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError

from services.common import metrics as M
from services.common import tracing
from services.common.events import TOPIC_DLQ, TOPIC_FEATURES, TOPIC_RAW, EventProducer
from services.common.kafka_commit import commit_with_retry
from services.common.models import Transaction
from services.feature.fallback import PgFeatureStore
from services.feature.features import OnlineFeatureStore

SERVICE = "feature"
log = logging.getLogger(__name__)


class ConsumedMessage(Protocol):
    def error(self) -> Any: ...
    def value(self) -> bytes | None: ...
    def topic(self) -> str: ...


class Consumer(Protocol):
    def subscribe(self, topics: list[str]) -> None: ...
    def poll(self, timeout: float) -> ConsumedMessage | None: ...
    def commit(self, message: ConsumedMessage, asynchronous: bool = False) -> Any: ...
    def close(self) -> None: ...


class FeatureProcessor:
    """Transforms one raw record into one feature record (or a DLQ record). Pure apart from store/producer."""

    def __init__(self, store: OnlineFeatureStore, producer: EventProducer,
                 fallback: PgFeatureStore | None = None) -> None:
        self.store = store
        self.producer = producer
        self.fallback = fallback

    def _dead_letter(self, raw: bytes | str | None, reason: str, errors: Any) -> None:
        M.DLQ.labels(SERVICE, reason).inc()
        text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else str(raw)
        self.producer.produce(TOPIC_DLQ, None, {
            "source": SERVICE, "reason": reason, "errors": errors,
            "raw": text[:4000], "received_at": int(time.time() * 1000)})

    def handle(self, raw: bytes | str | None, headers: dict[str, Any] | None = None) -> str:
        """Returns ``ok`` or ``dlq``. Raises on infrastructure errors (Redis) so the caller can retry.

        ``headers`` carry the gateway's trace context; the feature span and the outgoing record join it.
        """
        with tracing.span("feature.handle", context=tracing.extract_context(headers)):
            return self._handle(raw)

    def _handle(self, raw: bytes | str | None) -> str:
        try:
            payload = json.loads(raw) if raw is not None else None
        except ValueError as e:
            self._dead_letter(raw, "json", [{"msg": str(e)}])
            return "dlq"
        if not isinstance(payload, dict):
            self._dead_letter(raw, "json", [{"msg": "record is not a JSON object"}])
            return "dlq"
        try:
            txn = Transaction.model_validate(payload).model_dump(exclude={"label_is_fraud", "label_scenario"})
        except ValidationError as e:
            errors = json.loads(e.json(include_url=False, include_input=False))
            self._dead_letter(raw, "schema", errors)
            return "dlq"

        with M.FEATURE_LATENCY.time(), tracing.span("feature.compute"):
            feats, source = self._features(txn)
        self.producer.produce(TOPIC_FEATURES, txn["payer_id"],
                              {**txn, "features": feats, "features_source": source},
                              headers=tracing.inject_headers())
        return "ok"

    def _features(self, txn: dict[str, Any]) -> tuple[dict[str, float], str]:
        try:
            feats = self.store.compute_and_update(txn)
        except (RedisConnectionError, RedisTimeoutError):
            if self.fallback is None:
                raise  # no fallback configured: the caller retries the record
            log.warning("redis unavailable; computing features from postgres history", exc_info=True)
            feats = self.fallback.compute_and_record(txn)
            M.FEATURE_SOURCE.labels(SERVICE, "postgres").inc()
            return feats, "postgres"
        if self.fallback is not None:
            try:
                self.fallback.record_history(txn)
            except Exception:  # best effort: Postgres trouble must not stall the Redis path
                M.FEATURE_HISTORY_ERRORS.labels(SERVICE).inc()
                log.exception("feature history write failed; fallback history will have a gap")
        M.FEATURE_SOURCE.labels(SERVICE, "redis").inc()
        return feats, "redis"


def run(consumer: Consumer, processor: FeatureProcessor, stop: threading.Event,
        retry_sleep: float = 0.5, poll_timeout: float = 0.5) -> dict[str, int]:
    """Poll until ``stop`` is set. Returns counts of outcomes (ok / dlq / retried)."""
    counts = {"ok": 0, "dlq": 0, "retried": 0}
    consumer.subscribe([TOPIC_RAW])
    try:
        while not stop.is_set():
            msg = consumer.poll(poll_timeout)
            if msg is None:
                continue
            if msg.error():
                log.warning("consumer error: %s", msg.error())
                continue
            outcome = _process_with_retry(msg, processor, stop, counts, retry_sleep)
            if outcome is None:  # shutting down mid-retry: leave the offset uncommitted
                break
            processor.producer.flush()
            commit_with_retry(lambda m=msg: consumer.commit(message=m, asynchronous=False), stop)
            counts[outcome] += 1
    finally:
        processor.producer.flush()
        consumer.close()
    return counts


def _process_with_retry(msg: ConsumedMessage, processor: FeatureProcessor, stop: threading.Event,
                        counts: dict[str, int], retry_sleep: float) -> str | None:
    """Retry the same record until it succeeds (ok/dlq) or shutdown is requested (returns None)."""
    while True:
        try:
            raw_headers = msg.headers() if callable(getattr(msg, "headers", None)) else None
            return processor.handle(msg.value(), headers=tracing.headers_from_kafka(raw_headers))
        except Exception:  # Redis or producer failure: keep this offset, retry the same record
            log.exception("feature processing failed; retrying record")
            counts["retried"] += 1
            if stop.wait(retry_sleep):
                return None


def install_signal_handlers(stop: threading.Event) -> None:  # pragma: no cover - process wiring
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())


def main() -> None:  # pragma: no cover - needs broker and Redis
    tracing.setup_tracing("feature")  # no-op unless OTEL_EXPORTER_OTLP_ENDPOINT is set
    import redis
    from confluent_kafka import Consumer as KafkaConsumer
    from prometheus_client import start_http_server

    from services.common.events import KafkaEventProducer
    from services.common.logging import setup_logging
    from services.common.settings import get_settings

    setup_logging(SERVICE)
    s = get_settings()
    start_http_server(int(os.environ.get("METRICS_PORT", "8000")))   # /metrics for Prometheus
    consumer = KafkaConsumer({
        "bootstrap.servers": s.kafka_bootstrap, "group.id": f"{SERVICE}-features",
        "auto.offset.reset": "earliest", "enable.auto.commit": False,
        "topic.metadata.refresh.interval.ms": 10000,
    })
    producer = KafkaEventProducer(s.kafka_bootstrap, client_id=SERVICE)
    from sqlalchemy import create_engine

    store = OnlineFeatureStore(redis.Redis.from_url(s.redis_url, decode_responses=True))
    fallback = PgFeatureStore(create_engine(s.postgres_sync_dsn, pool_pre_ping=True))
    stop = threading.Event()
    install_signal_handlers(stop)
    run(consumer, FeatureProcessor(store, producer, fallback), stop)


if __name__ == "__main__":  # pragma: no cover
    main()
