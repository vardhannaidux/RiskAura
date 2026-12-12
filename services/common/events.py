"""Kafka producer behind a small interface so services can be tested without a broker."""
from __future__ import annotations

import json
import logging
from typing import Any, Protocol

log = logging.getLogger(__name__)

TOPIC_RAW = "txn.raw"
TOPIC_ENRICHED = "txn.enriched"
TOPIC_FEATURES = "txn.features"
TOPIC_DECISION = "txn.decision"
TOPIC_ALERTS = "alerts"
TOPIC_LABELS = "labels"
TOPIC_DLQ = "txn.dlq"
TOPIC_SIM_CONTROL = "sim.control"


class EventProducer(Protocol):
    def produce(self, topic: str, key: str | None, value: dict[str, Any],
                headers: dict[str, str] | None = None) -> None: ...
    def flush(self, timeout: float = 5.0) -> None: ...


class KafkaEventProducer:
    """JSON over Kafka with idempotent producer settings. Avro + Schema Registry is layered on later."""

    def __init__(self, bootstrap: str, client_id: str = "riskaura"):
        from confluent_kafka import Producer

        self._p = Producer({
            "bootstrap.servers": bootstrap,
            "client.id": client_id,
            "enable.idempotence": True,
            "acks": "all",
            "linger.ms": 2,
            "compression.type": "lz4",
        })

    def _on_delivery(self, err, msg) -> None:
        if err is not None:
            log.error("kafka delivery failed topic=%s err=%s", msg.topic(), err)

    def produce(self, topic: str, key: str | None, value: dict[str, Any],
                headers: dict[str, str] | None = None) -> None:
        from services.common.tracing import kafka_headers

        self._p.produce(topic, key=key, value=json.dumps(value, default=str).encode(),
                        headers=kafka_headers(headers) if headers else None, on_delivery=self._on_delivery)
        self._p.poll(0)

    def flush(self, timeout: float = 5.0) -> None:
        self._p.flush(timeout)


class InMemoryProducer:
    """Test double: records every message."""

    def __init__(self) -> None:
        self.messages: list[tuple[str, str | None, dict[str, Any]]] = []
        self.headers: list[dict[str, str]] = []

    def produce(self, topic: str, key: str | None, value: dict[str, Any],
                headers: dict[str, str] | None = None) -> None:
        self.messages.append((topic, key, value))
        self.headers.append(dict(headers or {}))

    def flush(self, timeout: float = 5.0) -> None:
        return None

    def on(self, topic: str) -> list[dict[str, Any]]:
        return [v for t, _, v in self.messages if t == topic]
