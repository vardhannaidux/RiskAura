"""Event-time payer velocity windows with watermarks (T48). Pure Python, no Flink needed.

Features per transaction, for the payer, over the last 1 min, 10 min, 1 h and 24 h of *event* time:
count and amount, computed from events that arrived before it (so nothing about the current event
leaks in). This is the same definition as the Redis online store (services/feature/features.py):
the window is ``(t - span, t)``, open at the start.

Watermarks: the watermark is ``max event time seen - allowed out-of-orderness``. An event older than
the watermark is late: it is counted in ``late_dropped`` and gets no features, which is what a Flink
job does with its side output for late data.
"""
from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field

MINUTE_MS = 60_000
WINDOWS_MS = {"1m": MINUTE_MS, "10m": 10 * MINUTE_MS, "1h": 60 * MINUTE_MS, "24h": 24 * 60 * MINUTE_MS}
RETENTION_MS = WINDOWS_MS["24h"]
DEFAULT_OUT_OF_ORDERNESS_MS = 30_000


@dataclass(frozen=True)
class Event:
    payer_id: str
    event_time_ms: int
    amount: float


@dataclass
class VelocityWindows:
    out_of_orderness_ms: int = DEFAULT_OUT_OF_ORDERNESS_MS
    late_dropped: int = 0
    _max_seen: int | None = None
    _times: dict[str, list[int]] = field(default_factory=lambda: defaultdict(list))
    _amounts: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))

    @property
    def watermark_ms(self) -> int | None:
        return None if self._max_seen is None else self._max_seen - self.out_of_orderness_ms

    def process(self, event: Event) -> dict[str, float] | None:
        """Features for ``event`` from earlier events, then the event joins the state.

        Returns None (and counts the event as late) when it is behind the watermark.
        """
        wm = self.watermark_ms
        if wm is not None and event.event_time_ms < wm:
            self.late_dropped += 1
            return None
        feats = self.features(event.payer_id, event.event_time_ms)
        self._add(event)
        return feats

    def features(self, payer_id: str, t_ms: int) -> dict[str, float]:
        times = self._times.get(payer_id, [])
        amounts = self._amounts.get(payer_id, [])
        out: dict[str, float] = {}
        for name, span in WINDOWS_MS.items():
            lo = bisect_right(times, t_ms - span)          # strictly after t - span
            hi = bisect_right(times, t_ms - 1)             # strictly before t (events at t are not yet seen)
            out[f"payer_cnt_{name}"] = float(max(0, hi - lo))
            out[f"payer_amt_{name}"] = float(sum(amounts[lo:hi])) if hi > lo else 0.0
        return out

    def _add(self, event: Event) -> None:
        times = self._times[event.payer_id]
        amounts = self._amounts[event.payer_id]
        idx = bisect_right(times, event.event_time_ms)
        times.insert(idx, event.event_time_ms)
        amounts.insert(idx, event.amount)
        self._max_seen = event.event_time_ms if self._max_seen is None else max(self._max_seen, event.event_time_ms)
        self._evict()

    def _evict(self) -> None:
        """Drop state that no window can see any more (older than the watermark minus 24 h)."""
        wm = self.watermark_ms
        if wm is None:
            return
        cutoff = wm - RETENTION_MS
        for payer in list(self._times):
            times = self._times[payer]
            k = bisect_right(times, cutoff)
            if k:
                del times[:k]
                del self._amounts[payer][:k]
            if not times:
                del self._times[payer]
                del self._amounts[payer]

    def state_size(self) -> int:
        return sum(len(v) for v in self._times.values())
