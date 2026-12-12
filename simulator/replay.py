"""Replay mode: stream saved simulator days into Kafka (txn.raw) at 1x-50x real-time speed."""
from __future__ import annotations

import json
import time
from collections.abc import Iterable
from pathlib import Path

import pandas as pd

TOPIC = "txn.raw"


def _records(df: pd.DataFrame, include_labels: bool) -> Iterable[dict]:
    drop = [] if include_labels else ["label_is_fraud", "label_scenario", "incident_id"]
    for rec in df.drop(columns=drop).to_dict(orient="records"):
        rec["event_time"] = int(pd.Timestamp(rec["event_time"]).value // 1_000_000)  # epoch ms
        yield rec


def replay(paths: list[Path], bootstrap: str, speed: float = 10.0, include_labels: bool = False,
           max_events: int | None = None, topic: str = TOPIC) -> int:
    """Send transactions in event-time order, sleeping (gap / speed) between them.

    speed <= 0 sends as fast as possible. Messages are keyed by payer_id so one payer's
    events land on one partition and stay ordered.
    """
    from confluent_kafka import Producer  # imported lazily: optional dependency

    producer = Producer({"bootstrap.servers": bootstrap, "enable.idempotence": True,
                         "linger.ms": 5, "compression.type": "lz4"})
    sent = 0
    for path in sorted(paths):
        df = pd.read_parquet(path).sort_values("event_time", kind="stable")
        prev = None
        wall0 = time.monotonic()
        ev0 = None
        for rec in _records(df, include_labels):
            if speed > 0:
                if ev0 is None:
                    ev0 = rec["event_time"]
                target = (rec["event_time"] - ev0) / 1000.0 / speed
                lag = target - (time.monotonic() - wall0)
                if lag > 0:
                    time.sleep(min(lag, 5.0))
            producer.produce(topic, key=rec["payer_id"], value=json.dumps(rec, default=str))
            producer.poll(0)
            sent += 1
            prev = rec
            if max_events and sent >= max_events:
                producer.flush()
                return sent
        producer.flush()
        print(f"replayed {path.name}: total sent={sent} (last event {prev and prev['txn_id']})", flush=True)
    return sent
