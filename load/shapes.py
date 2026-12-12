"""Pure traffic-shape arithmetic for the spike test (T58). No Locust import, so tests can use it directly."""
from __future__ import annotations

import os

BASE_USERS = int(os.getenv("SPIKE_BASE_USERS", "20"))
MULTIPLIER = float(os.getenv("SPIKE_MULTIPLIER", "5"))
STEADY_S = int(os.getenv("SPIKE_STEADY_S", "240"))
SPIKE_S = int(os.getenv("SPIKE_SPIKE_S", "120"))
COOLDOWN_S = int(os.getenv("SPIKE_COOLDOWN_S", "240"))
SPAWN_RATE = float(os.getenv("SPIKE_SPAWN_RATE", "20"))   # users started per second while ramping


def users_at(elapsed: float, base: int = BASE_USERS, multiplier: float = MULTIPLIER,
             steady: int = STEADY_S, spike: int = SPIKE_S, cooldown: int = COOLDOWN_S) -> int | None:
    """Target user count at ``elapsed`` seconds, or None when the run should stop."""
    if elapsed < steady:
        return base
    if elapsed < steady + spike:
        return round(base * multiplier)
    if elapsed < steady + spike + cooldown:
        return base
    return None
