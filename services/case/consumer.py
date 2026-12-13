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



# ---- live feed for the case service: decisions open cases, raw transactions feed investigation ----

MAX_RECENT_TXNS = 200_000


class TopicSource(Protocol):
    def poll(self, timeout: float) -> tuple[str, bytes] | None: ...
    def commit(self) -> None: ...
    def close(self) -> None: ...


class KafkaTopicSource:
    """Consumer on the given topics (default ``txn.decision`` + ``txn.raw``); ``poll`` returns (topic, value)."""

    def __init__(self, bootstrap: str, group: str = "case-live", topics: tuple[str, ...] | None = None):
        from confluent_kafka import Consumer

        from services.common.events import TOPIC_RAW

        self._c = Consumer({"bootstrap.servers": bootstrap, "group.id": group,
                            "enable.auto.commit": False, "auto.offset.reset": "earliest",
                            "topic.metadata.refresh.interval.ms": 10000})
        self._c.subscribe(list(topics or (TOPIC_DECISION, TOPIC_RAW)))

    def poll(self, timeout: float) -> tuple[str, bytes] | None:
        msg = self._c.poll(timeout)
        if msg is None or msg.error():
            return None
        return msg.topic(), msg.value()

    def commit(self) -> None:
        self._c.commit(asynchronous=False)

    def close(self) -> None:
        self._c.close()


async def handle_live(topic: str, raw: bytes | str | dict, repo: CaseRepository | None, investigation) -> None:
    """Route one record: decisions -> repo (when given) + investigation; raw transactions -> investigation."""
    if topic == TOPIC_DECISION:
        if repo is not None:
            await handle_decision(raw, repo)
        try:
            d = raw if isinstance(raw, dict) else json.loads(raw)
            if hasattr(investigation, "decisions") and d.get("txn_id"):
                investigation.decisions[d["txn_id"]] = d
        except ValueError:
            pass
        return
    if not hasattr(investigation, "transactions"):
        return
    try:
        t = raw if isinstance(raw, dict) else json.loads(raw)
    except ValueError:
        return
    if not isinstance(t, dict) or "payer_id" not in t or "payee_id" not in t:
        return
    txns = investigation.transactions
    txns.append(t)
    if len(txns) > MAX_RECENT_TXNS:            # keep memory bounded: drop the oldest 10%
        del txns[: MAX_RECENT_TXNS // 10]


async def run_live_consumer(source: TopicSource, repo: CaseRepository | None, investigation, stop: asyncio.Event,
                            poll_timeout: float = 0.5, commit_every: int = 500,
                            commit_interval_s: float = 2.0) -> int:
    """Commit offsets in batches (every ``commit_every`` records or ``commit_interval_s``): handling is
    idempotent per txn, so a redelivered batch after a crash is harmless, and catching up stays fast."""
    import time

    handled, pending, last_commit = 0, 0, time.monotonic()
    try:
        while not stop.is_set():
            try:
                item = await asyncio.to_thread(source.poll, poll_timeout)
                if item is not None:
                    await handle_live(item[0], item[1], repo, investigation)
                    handled += 1
                    pending += 1
            except Exception:
                log.exception("case consumer error; backing off")
                await asyncio.sleep(1.0)
                continue
            if pending and (pending >= commit_every or time.monotonic() - last_commit >= commit_interval_s):
                await asyncio.to_thread(commit_with_retry, source.commit)
                pending, last_commit = 0, time.monotonic()
    finally:
        if pending:
            await asyncio.to_thread(commit_with_retry, source.commit)
        source.close()
    return handled
