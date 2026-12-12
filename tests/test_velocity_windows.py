import random

import fakeredis
import pytest

from services.feature.features import OnlineFeatureStore
from streaming.velocity import DEFAULT_OUT_OF_ORDERNESS_MS, MINUTE_MS, WINDOWS_MS, Event, VelocityWindows

T0 = 1_767_225_600_000


def test_counts_use_earlier_events_only_and_open_window_start():
    w = VelocityWindows()
    assert w.process(Event("P", T0, 100.0)) == {k: 0.0 for k in
                                               [f"payer_cnt_{n}" for n in WINDOWS_MS] + [f"payer_amt_{n}" for n in WINDOWS_MS]}
    f = w.process(Event("P", T0 + MINUTE_MS, 50.0))
    assert f["payer_cnt_1m"] == 0.0 and f["payer_cnt_10m"] == 1.0  # exactly 1 min back is outside the 1 m window
    f = w.process(Event("P", T0 + MINUTE_MS + 30_000, 25.0))
    assert f["payer_cnt_1m"] == 1.0 and f["payer_amt_1m"] == 50.0 and f["payer_cnt_10m"] == 2.0


def test_windows_expire_by_span():
    w = VelocityWindows()
    w.process(Event("P", T0, 10.0))
    f = w.features("P", T0 + 2 * 60 * MINUTE_MS)   # 2 h later
    assert f["payer_cnt_1h"] == 0.0 and f["payer_cnt_24h"] == 1.0
    assert w.features("P", T0 + 25 * 60 * MINUTE_MS)["payer_cnt_24h"] == 0.0


def test_payers_are_independent():
    w = VelocityWindows()
    w.process(Event("A", T0, 10.0))
    assert w.features("B", T0 + 1000)["payer_cnt_24h"] == 0.0


def test_watermark_drops_late_events_and_counts_them():
    w = VelocityWindows(out_of_orderness_ms=DEFAULT_OUT_OF_ORDERNESS_MS)
    w.process(Event("P", T0 + 10 * MINUTE_MS, 1.0))
    assert w.watermark_ms == T0 + 10 * MINUTE_MS - DEFAULT_OUT_OF_ORDERNESS_MS
    assert w.process(Event("P", T0, 1.0)) is None                  # far behind the watermark
    assert w.late_dropped == 1
    within = w.process(Event("P", T0 + 10 * MINUTE_MS - 5_000, 2.0))  # late but inside the bound: accepted
    assert within is not None


def test_out_of_order_within_bound_is_counted_in_windows():
    w = VelocityWindows()
    w.process(Event("P", T0 + 20_000, 5.0))
    f = w.process(Event("P", T0 + 10_000, 7.0))                  # arrives second, happened earlier
    assert f is not None and f["payer_cnt_1m"] == 0.0           # the 20 s event is after this one
    assert w.features("P", T0 + 30_000)["payer_cnt_1m"] == 2.0


def test_state_is_evicted_past_retention():
    w = VelocityWindows()
    for i in range(50):
        w.process(Event(f"P{i}", T0 + i, 1.0))
    w.process(Event("LATE_CLOCK", T0 + 3 * 24 * 60 * MINUTE_MS, 1.0))  # moves the watermark two days ahead
    assert w.state_size() == 1


def test_matches_the_online_redis_store_on_an_in_order_stream():
    rng = random.Random(7)
    t, events = T0, []
    for _ in range(300):
        t += rng.randint(1_000, 90_000)
        events.append({"txn_id": f"T{len(events)}", "payer_id": f"P{rng.randint(0, 3)}",
                       "payee_id": "M", "payee_type": "MERCHANT", "device_id": "D", "event_time": t,
                       "amount": float(rng.randint(10, 500)), "lat": 12.0, "lon": 77.0, "txn_type": "P2P"})
    store = OnlineFeatureStore(fakeredis.FakeRedis(decode_responses=True))
    windows = VelocityWindows()
    for e in events:
        online = store.compute_and_update(dict(e))
        mine = windows.process(Event(e["payer_id"], e["event_time"], e["amount"]))
        for key in [f"payer_cnt_{n}" for n in WINDOWS_MS] + [f"payer_amt_{n}" for n in WINDOWS_MS]:
            assert mine[key] == pytest.approx(online[key]), (e["txn_id"], key)


def test_flink_wrapper_maps_records_without_pyflink():
    from streaming.flink_velocity import to_event

    e = to_event({"payer_id": "P9", "event_time": T0, "amount": "12.5", "txn_id": "X"})
    assert e == Event("P9", T0, 12.5)
