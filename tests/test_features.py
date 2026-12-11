import fakeredis
import pytest

from services.feature.features import FEATURE_NAMES, OnlineFeatureStore, haversine_km

T0 = 1_788_000_000_000  # epoch ms
MIN = 60_000


def txn(i, t, **kw):
    base = {"txn_id": f"T{i}", "event_time": t, "payer_id": "U1", "payee_id": f"P{i}", "payee_type": "PERSON",
            "amount": 500.0, "txn_type": "P2P", "device_id": "D1", "lat": 19.07, "lon": 72.88,
            "pin_attempts": 1, "sim_changed_recently": False}
    base.update(kw)
    return base


@pytest.fixture
def store():
    return OnlineFeatureStore(fakeredis.FakeRedis(decode_responses=True))


def test_all_features_present(store):
    f = store.compute_and_update(txn(0, T0))
    assert set(f) == set(FEATURE_NAMES)


def test_velocity_windows_exclude_current_and_old(store):
    store.compute_and_update(txn(0, T0 - 2 * 86_400_000))          # outside 24 h
    for i in range(1, 6):
        store.compute_and_update(txn(i, T0 + i * 5_000, amount=100))  # 5 in 25 s
    f = store.compute(txn(9, T0 + 30_000, amount=999))
    assert f["payer_cnt_1m"] == 5 and f["payer_amt_1m"] == 500
    assert f["payer_cnt_24h"] == 5          # old one excluded, current not counted


def test_no_leakage_from_future_events(store):
    a = OnlineFeatureStore(fakeredis.FakeRedis(decode_responses=True))
    b = OnlineFeatureStore(fakeredis.FakeRedis(decode_responses=True))
    history = [txn(i, T0 + i * MIN) for i in range(5)]
    for t in history:
        a.compute_and_update(t)
        b.compute_and_update(t)
    target = txn(99, T0 + 10 * MIN, amount=7000)
    fa = a.compute(target)
    # b additionally sees events *after* the target was scored; they must not matter for the target
    fb = b.compute(target)
    b.update(target)
    for i in range(5):
        b.compute_and_update(txn(200 + i, T0 + 20 * MIN + i))
    assert fa == fb


def test_new_device_and_shared_device(store):
    for i in range(3):
        store.compute_and_update(txn(i, T0 + i * MIN))
    store.compute_and_update(txn(10, T0, payer_id="U2", device_id="DX"))
    store.compute_and_update(txn(11, T0, payer_id="U3", device_id="DX"))
    f = store.compute(txn(20, T0 + 10 * MIN, device_id="DX", amount=5000))
    assert f["is_new_device"] == 1 and f["device_accounts"] == 3 and f["new_device_large_amount"] == 1


def test_impossible_travel(store):
    store.compute_and_update(txn(0, T0, lat=19.07, lon=72.88))          # Mumbai
    f = store.compute(txn(1, T0 + 20 * MIN, lat=28.61, lon=77.21))     # Delhi 20 min later
    assert 1100 < f["distance_km"] < 1200
    assert f["travel_speed_kmh"] > 3000


def test_payee_features(store):
    store.register_accounts([("P1", T0 - 2 * 86_400_000)])
    f1 = store.compute_and_update(txn(1, T0, payee_id="P1"))
    assert f1["is_first_time_payee"] == 1 and round(f1["payee_account_age_days"]) == 2
    f2 = store.compute(txn(2, T0 + MIN, payee_id="P1"))
    assert f2["is_first_time_payee"] == 0
    for k in range(4):
        store.compute_and_update(txn(30 + k, T0 + k, payer_id=f"V{k}", payee_id="MULE"))
    assert store.compute(txn(40, T0 + MIN, payee_id="MULE"))["payee_fanin_24h"] == 5


def test_haversine():
    assert haversine_km(0, 0, 0, 0) == 0
    assert 225 < haversine_km(28.61, 77.21, 26.91, 75.79) < 245   # Delhi-Jaipur straight line ~235 km
