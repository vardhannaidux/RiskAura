"""Realtime service: fan out `txn.decision` and `alerts` to dashboard WebSocket clients.

Clients connect to ``/ws?token=<jwt>&topics=txn.decision,alerts`` (viewer role or higher).
A slow client never blocks the others: each has a bounded queue and the oldest message is dropped.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import (
    BackgroundTasks,
    FastAPI,
    Header,
    HTTPException,
    Query,
    WebSocket,
    WebSocketDisconnect,
    status,
)

from services.common import metrics as M
from services.common import retrain_trigger
from services.common.auth import ROLE_RANK, decode_token
from services.common.cors import add_cors
from services.common.events import TOPIC_ALERTS, TOPIC_DECISION, TOPIC_LABELS
from services.common.logging import setup_logging
from services.common.settings import get_settings

SERVICE = "realtime"
# With no traffic the socket would be silent and a dead connection looks like a quiet one; a heartbeat
# frame after this many idle seconds lets the dashboard tell them apart (and keeps proxies from closing it).
HEARTBEAT_S = float(os.environ.get("WS_HEARTBEAT_S", "20"))
log = setup_logging(SERVICE)
TOPICS = (TOPIC_DECISION, TOPIC_ALERTS, TOPIC_LABELS)
QUEUE_SIZE = 500
SEVERITY = {"page": "HIGH", "ticket": "MEDIUM"}


def alerts_from_alertmanager(payload: dict[str, Any], now_ms: int | None = None) -> list[dict[str, Any]]:
    """Turn an Alertmanager webhook payload into `alerts`-topic messages (schemas/avro/alert.avsc)."""
    now_ms = now_ms or int(time.time() * 1000)
    out = []
    for a in payload.get("alerts", []):
        labels, ann = a.get("labels", {}), a.get("annotations", {})
        name = labels.get("alertname", "unknown")
        resolved = a.get("status") == "resolved"
        out.append({
            "alert_id": f"am-{a.get('fingerprint') or name}-{'resolved' if resolved else 'firing'}",
            "created_at": now_ms,
            "kind": "DRIFT" if name == "FeatureDriftPSI" else "SYSTEM",
            "severity": "LOW" if resolved else SEVERITY.get(labels.get("severity", ""), "MEDIUM"),
            "subject_ids": [labels["component"]] if labels.get("component") else [],
            "summary": ("Resolved: " if resolved else "") + ann.get("summary", name),
            "reason_codes": [name],
        })
    return out

# A source yields (topic, message dict). In production: a Kafka consumer; in tests: a fake.
Source = Callable[[], AsyncIterator[tuple[str, dict[str, Any]]]]


class Subscriber:
    def __init__(self, topics: set[str], size: int = QUEUE_SIZE):
        self.topics = topics
        self.queue: asyncio.Queue[str] = asyncio.Queue(maxsize=size)
        self.dropped = 0

    def offer(self, payload: str) -> None:
        if self.queue.full():
            with contextlib.suppress(asyncio.QueueEmpty):
                self.queue.get_nowait()
            self.dropped += 1
        self.queue.put_nowait(payload)


class Hub:
    def __init__(self) -> None:
        self.subs: set[Subscriber] = set()

    def subscribe(self, topics: set[str], size: int = QUEUE_SIZE) -> Subscriber:
        sub = Subscriber(topics, size)
        self.subs.add(sub)
        return sub

    def unsubscribe(self, sub: Subscriber) -> None:
        self.subs.discard(sub)

    def publish(self, topic: str, message: dict[str, Any]) -> int:
        payload = json.dumps({"topic": topic, "data": message}, default=str)
        n = 0
        for sub in list(self.subs):
            if topic in sub.topics:
                sub.offer(payload)
                n += 1
        return n


async def kafka_source() -> AsyncIterator[tuple[str, dict[str, Any]]]:  # pragma: no cover - needs a broker
    from confluent_kafka import Consumer

    s = get_settings()
    c = Consumer({"bootstrap.servers": s.kafka_bootstrap, "group.id": f"{SERVICE}-ws",
                  "auto.offset.reset": "latest", "enable.auto.commit": True,
                  "topic.metadata.refresh.interval.ms": 10000})
    c.subscribe(list(TOPICS))
    loop = asyncio.get_running_loop()
    try:
        while True:
            msg = await loop.run_in_executor(None, c.poll, 0.5)
            if msg is None or msg.error():
                continue
            try:
                yield msg.topic(), json.loads(msg.value())
            except ValueError:
                log.warning("bad json on %s", msg.topic())
    finally:
        c.close()


def create_app(source: Source | None = None, hub: Hub | None = None) -> FastAPI:
    hub = hub or Hub()
    state: dict[str, Any] = {"task": None}

    async def pump(src: Source) -> None:
        async for topic, msg in src():
            hub.publish(topic, msg)   # decisions are counted by the scoring service, not here

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        src = source or kafka_source
        state["task"] = asyncio.create_task(pump(src))
        yield
        state["task"].cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await state["task"]

    app = FastAPI(title="Risk Aura realtime service", version="0.1.0", lifespan=lifespan)
    add_cors(app)
    app.state.hub = hub
    M.mount_metrics(app)

    @app.get("/healthz")
    async def healthz() -> dict:
        return {"status": "ok", "service": SERVICE, "clients": len(hub.subs)}

    @app.post("/internal/alertmanager")
    async def alertmanager_webhook(payload: dict[str, Any], background: BackgroundTasks,
                                   authorization: str | None = Header(None)) -> dict:
        """Alertmanager webhook -> dashboard alerts. Needs `Bearer $ALERT_WEBHOOK_TOKEN` when that is set.

        A firing FeatureDriftPSI also starts the Airflow retrain DAG (no-op unless AIRFLOW_API_URL is set).
        """
        token = os.environ.get("ALERT_WEBHOOK_TOKEN")
        if token and authorization != f"Bearer {token}":
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "bad webhook token")
        alerts = alerts_from_alertmanager(payload)
        for a in alerts:
            hub.publish(TOPIC_ALERTS, a)
        background.add_task(retrain_trigger.trigger_retrain, payload)
        return {"published": len(alerts)}

    @app.websocket("/ws")
    async def ws(websocket: WebSocket, token: str = Query(""), topics: str = Query(",".join(TOPICS))) -> None:
        try:
            principal = decode_token(token)
        except HTTPException:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        if ROLE_RANK[principal.role] < ROLE_RANK["viewer"]:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        wanted = {t.strip() for t in topics.split(",") if t.strip()} & set(TOPICS)
        if not wanted:
            await websocket.close(code=status.WS_1003_UNSUPPORTED_DATA)
            return
        await websocket.accept()
        sub = hub.subscribe(wanted)
        try:
            while True:
                try:
                    msg = await asyncio.wait_for(sub.queue.get(), timeout=HEARTBEAT_S)
                except TimeoutError:
                    msg = json.dumps({"topic": "heartbeat", "data": {"ts": int(time.time() * 1000)}})
                await websocket.send_text(msg)
        except WebSocketDisconnect:
            pass
        finally:
            hub.unsubscribe(sub)

    return app


app = create_app()
