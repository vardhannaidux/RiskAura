"""T60: geo + mule-ring read APIs on the case service."""
import json

import pytest
from fastapi.testclient import TestClient

from services.case.geo_graph import (
    geo_feature_collection,
    haversine_km,
    impossible_travel,
    mule_rings,
)
from services.case.investigation import InMemoryInvestigationSource
from services.case.main import InMemoryCaseRepository, create_app
from services.common.auth import InMemoryUserStore
from services.common.events import InMemoryProducer

T0 = 1_767_225_600_000
MIN = 60_000
PUNE = (18.52, 73.86)
DELHI = (28.61, 77.21)
MUMBAI = (19.08, 72.88)


def _tx(i, payer, payee, when, at=PUNE, device="D0", amount=100.0, city="Pune"):
    return {"txn_id": f"T{i}", "event_time": T0 + when, "payer_id": payer, "payee_id": payee,
            "payer_vpa": f"{payer.lower()}@okaxis", "payee_vpa": f"{payee.lower()}@ybl", "amount": amount,
            "txn_type": "P2P", "channel": "APP", "device_id": device, "city": city,
            "lat": at[0], "lon": at[1]}


def _dec(i, decision, score=0.5):
    return {"txn_id": f"T{i}", "decision": decision, "risk_score": score, "reason_codes": [],
            "latency_ms": 5.0, "model_version": "v", "degraded": False, "layer_scores": {}, "rules_fired": []}


def test_haversine_known_distance():
    # Pune to Delhi is about 1,160 km great-circle
    assert 1100 < haversine_km(*PUNE, *DELHI) < 1200
    assert haversine_km(*PUNE, *PUNE) == pytest.approx(0.0, abs=1e-9)


def test_geo_feature_collection_shape_and_filters():
    txns = [_tx(1, "A", "B", 1, PUNE), _tx(2, "A", "C", 2, DELHI, city="Delhi"), _tx(3, "A", "B", 3, MUMBAI, city="Mumbai")]
    decisions = {"T1": _dec(1, "APPROVE", 0.05), "T2": _dec(2, "DECLINE", 0.93)}
    fc = geo_feature_collection(txns, decisions, since=None, decision=None, limit=10)
    assert fc["type"] == "FeatureCollection" and len(fc["features"]) == 3
    first = fc["features"][0]                      # newest first
    assert first["geometry"] == {"type": "Point", "coordinates": [72.88, 19.08]}
    assert first["properties"] == {"txn_id": "T3", "decision": None, "risk_score": None, "amount": 100.0,
                                   "city": "Mumbai"}
    declined = geo_feature_collection(txns, decisions, since=None, decision="DECLINE", limit=10)
    assert [f["properties"]["txn_id"] for f in declined["features"]] == ["T2"]
    assert declined["features"][0]["properties"]["risk_score"] == 0.93
    assert len(geo_feature_collection(txns, decisions, since=None, decision=None, limit=2)["features"]) == 2
    assert [f["properties"]["txn_id"] for f in
            geo_feature_collection(txns, decisions, since=T0 + 2, decision=None, limit=9)["features"]] == ["T3", "T2"]


def test_geo_skips_transactions_without_coordinates():
    t = _tx(1, "A", "B", 1)
    t["lat"] = None
    assert geo_feature_collection([t], {}, None, None, 10)["features"] == []


def test_impossible_travel_flags_only_fast_moves():
    txns = [
        _tx(1, "A", "B", 0, PUNE, city="Pune"),
        _tx(2, "A", "B", 10 * MIN, DELHI, city="Delhi"),      # 1160 km in 10 min: impossible
        _tx(3, "A", "B", 3 * 3_600_000, MUMBAI, city="Mumbai"),  # 1,400 km... in 3 h? checked below
        _tx(4, "Z", "B", 0, PUNE),
        _tx(5, "Z", "B", 5 * 3_600_000, DELHI),                # 1160 km in 5 h: 232 km/h, fine
    ]
    hits = impossible_travel(txns, limit=10)
    assert len(hits) == 1
    h = hits[0]
    assert h["payer_id"] == "A" and h["from"]["txn_id"] == "T1" and h["to"]["txn_id"] == "T2"
    assert h["km"] == pytest.approx(1160, rel=0.03) and h["kmh"] > 900
    assert isinstance(h["kmh"], float) and isinstance(h["km"], float)


def test_impossible_travel_same_timestamp_is_finite_and_limited():
    txns = [_tx(1, "A", "B", 0, PUNE), _tx(2, "A", "B", 0, DELHI)]
    hits = impossible_travel(txns, limit=5)
    assert len(hits) == 1 and hits[0]["kmh"] < float("inf")
    json.dumps(hits)                               # JSON-serialisable
    assert impossible_travel(txns + [_tx(3, "A", "B", 0, MUMBAI)], limit=1)[0]["kmh"] > 0


def _ring_history():
    """Mule ring A-B-C moving money on flagged txns through a shared device; D is a clean bystander."""
    txns = [
        _tx(1, "A", "B", 1, device="DA", amount=5000.0),
        _tx(2, "B", "C", 2, device="DB", amount=4800.0),
        _tx(3, "C", "A", 3, device="DC", amount=4700.0),
        _tx(4, "A", "C", 4, device="DA", amount=100.0),
        _tx(5, "D", "E", 5, device="DX", amount=20.0),        # clean, not flagged
        _tx(6, "E", "F", 6, device="DY", amount=30.0),
    ]
    decisions = {"T1": _dec(1, "REVIEW", 0.6), "T2": _dec(2, "DECLINE", 0.9), "T3": _dec(3, "REVIEW", 0.7),
                 "T4": _dec(4, "REVIEW", 0.55), "T5": _dec(5, "APPROVE", 0.02), "T6": _dec(6, "APPROVE", 0.03)}
    return txns, decisions


def test_mule_ring_found_with_totals_and_central_accounts():
    txns, decisions = _ring_history()
    r = mule_rings(txns, decisions, min_size=3, limit=20)
    assert r["count"] == 1 and r["flagged_transactions"] == 4
    ring = r["rings"][0]
    assert ring["members"] == ["A", "B", "C"] and ring["size"] == 3
    assert ring["total_inr"] == pytest.approx(5000 + 4800 + 4700 + 100)
    assert ring["flagged_share"] == 1.0                    # every txn touching A, B or C is flagged
    kinds = {(e["source"], e["target"], e["kind"]) for e in ring["edges"]}
    assert ("A", "B", "money") in kinds and ("B", "C", "money") in kinds
    # A and C share device DA (T1 and T4), so the pair is also linked by a device edge
    assert ("A", "C", "shared_device") in kinds
    # money edges keep their direction: C->A 4700 and A->C 100 are two flows, not one merged pair
    def flow(src, dst):
        return next(e for e in ring["edges"] if e["source"] == src and e["target"] == dst and e["kind"] == "money")
    assert flow("C", "A")["amount"] == 4700.0 and flow("A", "C")["amount"] == 100.0
    assert len(ring["central"]) == 3
    assert all(set(c) == {"account_id", "degree", "pagerank"} for c in ring["central"])
    assert sum(c["pagerank"] for c in ring["central"]) == pytest.approx(1.0, abs=1e-5)
    json.dumps(r)


def test_shared_device_links_accounts_into_ring():
    txns = [_tx(1, "P", "Q", 1, device="SHARED"), _tx(2, "R", "S", 2, device="SHARED")]
    decisions = {"T1": _dec(1, "REVIEW"), "T2": _dec(2, "REVIEW")}
    r = mule_rings(txns, decisions, min_size=4, limit=5)
    assert r["count"] == 1 and r["rings"][0]["members"] == ["P", "Q", "R", "S"]
    assert any(e["kind"] == "shared_device" for e in r["rings"][0]["edges"])


def test_rings_are_deterministic_and_min_size_respected():
    txns, decisions = _ring_history()
    a = mule_rings(txns, decisions, min_size=3, limit=20)
    b = mule_rings(list(reversed(txns)), decisions, min_size=3, limit=20)
    assert a["rings"] == b["rings"]
    assert mule_rings(txns, decisions, min_size=4, limit=20)["rings"] == []


def test_no_flagged_history_gives_no_rings():
    txns, decisions = _ring_history()
    clean = {k: _dec(int(k[1:]), "APPROVE") for k in decisions}
    assert mule_rings(txns, clean, min_size=2, limit=5) == {"rings": [], "count": 0, "flagged_transactions": 0}


@pytest.fixture
def client():
    txns, decisions = _ring_history()
    # T7: 4 ms after A was in Pune, now in Delhi: impossible
    txns = txns + [_tx(7, "A", "B", 5, DELHI, city="Delhi")]
    decisions["T7"] = _dec(7, "REVIEW")
    users = InMemoryUserStore()
    for n, r in (("adm", "admin"), ("vic", "viewer")):
        users.add(n, f"pw-{n}-12345", r)
    c = TestClient(create_app(repo=InMemoryCaseRepository(), producer=InMemoryProducer(), users=users,
                              investigation=InMemoryInvestigationSource(txns, decisions)))

    def hdr(n):
        t = c.post("/v1/auth/login", json={"username": n, "password": f"pw-{n}-12345"}).json()["access_token"]
        return {"Authorization": f"Bearer {t}"}

    return c, hdr


def test_endpoints_require_viewer(client):
    c, hdr = client
    for path in ("/v1/geo/transactions", "/v1/geo/impossible-travel", "/v1/graph/rings"):
        assert c.get(path).status_code == 401
        assert c.get(path, headers=hdr("vic")).status_code == 200


def test_endpoint_validation(client):
    c, hdr = client
    assert c.get("/v1/geo/transactions?limit=5001", headers=hdr("vic")).status_code == 422
    assert c.get("/v1/geo/transactions?decision=MAYBE", headers=hdr("vic")).status_code == 422
    assert c.get("/v1/geo/impossible-travel?limit=0", headers=hdr("vic")).status_code == 422
    assert c.get("/v1/graph/rings?min_size=1", headers=hdr("vic")).status_code == 422


def test_endpoint_responses(client):
    c, hdr = client
    fc = c.get("/v1/geo/transactions?decision=REVIEW", headers=hdr("vic")).json()
    assert fc["type"] == "FeatureCollection" and fc["features"][0]["properties"]["txn_id"] == "T7"
    hits = c.get("/v1/geo/impossible-travel?limit=5", headers=hdr("vic")).json()
    assert len(hits) == 1 and hits[0]["to"]["txn_id"] == "T7" and hits[0]["kmh"] > 900
    rings = c.get("/v1/graph/rings?min_size=3&limit=20", headers=hdr("vic")).json()
    assert rings["count"] == 1 and rings["rings"][0]["members"] == ["A", "B", "C"]


def test_rings_scale_linearly_with_history():
    """Regression: every community rescanned every edge (quadratic); 40k txns took minutes."""
    import random
    import time

    rnd = random.Random(1)
    txns, decisions = [], {}
    for i in range(40_000):
        a, b = f"U{rnd.randrange(8000)}", f"U{rnd.randrange(8000)}"
        if a == b:
            continue
        tid = f"T{i}"
        txns.append({"txn_id": tid, "payer_id": a, "payee_id": b, "amount": 100.0, "event_time": i, "device_id": f"D{rnd.randrange(9000)}"})
        if rnd.random() < 0.25:
            decisions[tid] = {"decision": "DECLINE"}
    t0 = time.perf_counter()
    r = mule_rings(txns, decisions, min_size=3, limit=20)
    assert time.perf_counter() - t0 < 10
    assert len(r["rings"]) <= 20 and r["count"] >= len(r["rings"])
