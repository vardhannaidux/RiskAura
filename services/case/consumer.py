"""``txn.decision`` consumer for the case service: persists each decision and opens cases for REVIEW.

At-least-once delivery is safe: ``record_decision`` and ``open_case`` are idempotent per txn.
Malformed records are logged and skipped so one bad message cannot stall the queue.
"""
from __future__ import annotations

import asyncio
import json
from typing import Protocol

from pydantic import ValidationError

from services.case.main import CaseRepository, DecisionIn, open_case
from services.common.events import TOPIC_DECISION
from services.common.kafka_commit import commit_with_retry
from services.common.logging import setup_logging
from services.common.models import Decision

log = setup_logging("case")
CONSUMER_GROUP = "case"


class Source(Protocol):
    def poll(self, timeout: float) -> bytes | None: ...
    def commit(self) -> None: ...
    def close(self) -> None: ...


async def handle_decision(raw: bytes | str | dict, repo: CaseRepository):
    """Persist one decision. Returns the case if one was opened or already existed, else None."""
    try:
        body = raw if isinstance(raw, dict) else json.loads(raw)
        d = Decision.model_validate(body).model_dump(mode="json")
    except (ValueError, TypeError, ValidationError) as e:
        log.warning("dropping malformed txn.decision record: %s", str(e)[:200])
        return None
    await repo.record_decision(d)
    if d["decision"] != "REVIEW":
        return None
    return await open_case(repo, DecisionIn(txn_id=d["txn_id"], payer_id=d["payer_id"], decision=d["decision"],
                                            risk_score=d["risk_score"], reason_codes=d["reason_codes"]),
                           actor="system")


async def run_decision_consumer(source: Source, repo: CaseRepository, stop: asyncio.Event,
                                poll_timeout: float = 0.5) -> int:
    handled = 0
    try:
        while not stop.is_set():
            raw = await asyncio.to_thread(source.poll, poll_timeout)
            if raw is None:
                continue
            await handle_decision(raw, repo)
            await asyncio.to_thread(commit_with_retry, source.commit)
            handled += 1
    finally:
        source.close()
    return handled


class KafkaSource:
    def __init__(self, bootstrap: str, group: str = CONSUMER_GROUP):
        from confluent_kafka import Consumer

        self._c = Consumer({"bootstrap.servers": bootstrap, "group.id": group,
                            "enable.auto.commit": False, "auto.offset.reset": "earliest",
                            "topic.metadata.refresh.interval.ms": 10000})
        self._c.subscribe([TOPIC_DECISION])

    def poll(self, timeout: float) -> bytes | None:
        msg = self._c.poll(timeout)
        if msg is None or msg.error():
            return None
        return msg.value()

    def commit(self) -> None:
        self._c.commit(asynchronous=False)

    def close(self) -> None:
        self._c.close()

