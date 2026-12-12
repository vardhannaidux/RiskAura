"""Traffic spike for the autoscaling demo (T58): steady load, then 5x for 2 min, then back to steady.

Run against the gateway (default http://localhost:8000; a JWT with the analyst role is required):
    LOAD_TOKEN=$(python -c "from services.common.auth import create_token; print(create_token('loadtest', 'analyst'))") \\
        locust -f load/spike.py --headless --host http://localhost:8000
Tune with SPIKE_BASE_USERS, SPIKE_MULTIPLIER, SPIKE_STEADY_S, SPIKE_SPIKE_S, SPIKE_COOLDOWN_S.
"""
from __future__ import annotations

import os
import random
import time
import uuid
from typing import Any

from locust import HttpUser, LoadTestShape, between, task

from load.shapes import SPAWN_RATE, users_at


class SpikeShape(LoadTestShape):
    """Steady at ``BASE_USERS``, then ``MULTIPLIER`` times that for ``SPIKE_S`` seconds, then steady again."""

    def tick(self) -> tuple[int, float] | None:
        users = users_at(self.get_run_time())
        if users is None:
            return None
        return users, SPAWN_RATE


def make_txn(rng: random.Random) -> dict[str, Any]:
    payer = f"U{rng.randint(1, 5000)}"
    payee = f"U{rng.randint(1, 5000)}"
    if payee == payer:
        payee = f"U{5001}"
    return {
        "txn_id": uuid.uuid4().hex, "event_time": _now_ms(),
        "payer_id": payer, "payer_vpa": f"{payer.lower()}@okaxis",
        "payee_id": payee, "payee_vpa": f"{payee.lower()}@okicici",
        "payee_type": rng.choice(["PERSON", "MERCHANT"]), "amount": round(rng.uniform(10, 5000), 2),
        "txn_type": rng.choice(["P2P", "P2M", "QR"]), "channel": "APP",
        "device_id": f"D{rng.randint(1, 20000)}", "lat": 19.07 + rng.uniform(-0.2, 0.2),
        "lon": 72.88 + rng.uniform(-0.2, 0.2), "pin_attempts": 1, "sim_changed_recently": False,
    }


def _now_ms() -> int:
    return int(time.time() * 1000)


class GatewayUser(HttpUser):
    wait_time = between(0.5, 1.5)

    def on_start(self) -> None:
        self.rng = random.Random()
        self.client.headers["Authorization"] = f"Bearer {os.getenv('LOAD_TOKEN', '')}"

    @task
    def post_transaction(self) -> None:
        self.client.post("/v1/transactions", json=make_txn(self.rng), name="/v1/transactions")
