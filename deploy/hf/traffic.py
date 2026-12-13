"""Steady simulated UPI traffic for the hosted demo: TRAFFIC_TPS payments/s straight onto txn.raw.

Normal customer behaviour only (fraud comes from the Attack lab). Ids are unique per process start.
"""
from __future__ import annotations

import json
import os
import time
import uuid

from confluent_kafka import Producer

from simulator.api import records_for_stream
from simulator.config import SimConfig
from simulator.engine import Simulator

TPS = float(os.environ.get("TRAFFIC_TPS", "3"))
BOOTSTRAP = os.environ.get("KAFKA_BOOTSTRAP", "localhost:9092")


def main() -> None:
    producer = Producer({"bootstrap.servers": BOOTSTRAP, "enable.idempotence": True})
    sim = Simulator(SimConfig(n_users=5_000, days=365, seed=int(time.time()) % 100_000))
    run = uuid.uuid4().hex[:6]
    day, sent = 0, 0
    while True:
        df = sim.day(day % 365)
        df = df[~df["label_is_fraud"]]        # background traffic is legitimate; attacks add the fraud
        for rec in records_for_stream(df, int(time.time() * 1000)):
            rec["txn_id"] = f"{rec['txn_id'][:20]}B{run}"
            rec["event_time"] = int(time.time() * 1000)
            producer.produce("txn.raw", key=rec["payer_id"], value=json.dumps(rec).encode())
            producer.poll(0)
            sent += 1
            if sent % 500 == 0:
                print(f"traffic: {sent} payments sent", flush=True)
            time.sleep(1.0 / TPS)
        day += 1


if __name__ == "__main__":
    main()
