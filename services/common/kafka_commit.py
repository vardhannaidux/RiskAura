"""Offset commits that survive a broker restart.

A synchronous commit fails with NOT_COORDINATOR / transport errors while the broker or the group
coordinator moves. That must not kill the consumer loop: retry a few times, then carry on. The next
successful commit covers the skipped offsets; the worst case after a crash in between is redelivery
(at-least-once), never loss.
"""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

log = logging.getLogger(__name__)


def commit_with_retry(commit: Callable[[], object], stop: threading.Event | None = None,
                      attempts: int = 5, backoff_s: float = 0.5) -> bool:
    """Call ``commit`` until it succeeds; returns False (and logs) if every attempt failed."""
    delay = backoff_s
    for i in range(1, attempts + 1):
        try:
            commit()
            return True
        except Exception as e:  # noqa: BLE001 - KafkaException and friends
            log.warning("offset commit failed (attempt %d/%d): %s", i, attempts, e)
            if i == attempts:
                break
            if stop is not None:
                if stop.wait(delay):
                    return False
            else:
                time.sleep(delay)
            delay = min(delay * 2, 5.0)
    log.error("offset commit still failing; continuing, a later commit will cover this offset")
    return False
