import time

import pytest
from fastapi.testclient import TestClient

from services.common.auth import InMemoryUserStore
from services.common.events import TOPIC_RAW, InMemoryProducer
from services.common.models import Transaction
from simulator import SCENARIOS, SimConfig, Simulator
from simulator.api import create_app


@pytest.fixture(scope="module")
def sim():
    return Simulator(SimConfig(n_users=2_000, days=1, seed=3))


def make(sim):
    users = InMemoryUserStore()
    users.add("ana", "pw-ana-12345", "analyst")
    users.add("vic", "pw-vic-12345", "viewer")
    prod = InMemoryProducer()
    c = TestClient(create_app(producer=prod, simulator=sim, users=users))

    def hdr(n):
        t = c.post("/v1/auth/login", json={"username": n, "password": f"pw-{n}-12345"}).json()["access_token"]
        return {"Authorization": f"Bearer {t}"}
    return c, prod, hdr


@pytest.mark.parametrize("scenario", sorted(SCENARIOS))
def test_every_scenario_streams_valid_unlabelled_events(sim, scenario):
    c, prod, hdr = make(sim)
    t0 = int(time.time() * 1000)
    r = c.post(f"/v1/attacks/{scenario}?count=1", headers=hdr("ana"))
    assert r.status_code == 200, r.text
    assert r.json()["transactions"] == len(prod.messages) > 0
    for topic, key, value in prod.messages:
        assert topic == TOPIC_RAW and key == value["payer_id"]
        assert "label_is_fraud" not in value and "label_scenario" not in value
        Transaction.model_validate(value)
        assert t0 - 1000 <= value["event_time"] < t0 + 24 * 3600 * 1000


def test_errors_and_rbac(sim):
    c, prod, hdr = make(sim)
    assert c.post("/v1/attacks/nope", headers=hdr("ana")).status_code == 404
    assert c.post("/v1/attacks/velocity_burst", headers=hdr("vic")).status_code == 403
    assert c.post("/v1/attacks/velocity_burst").status_code == 401
    assert c.post("/v1/attacks/velocity_burst?count=999", headers=hdr("ana")).status_code == 422
    assert prod.messages == []
    assert set(c.get("/v1/attacks", headers=hdr("vic")).json()) == set(SCENARIOS)


def test_txn_ids_are_unique_across_launches():
    """The simulator restarts its numbering per injection; two launches must never reuse an id."""
    from fastapi.testclient import TestClient

    from services.common.auth import InMemoryUserStore
    from services.common.events import InMemoryProducer
    from simulator.api import create_app

    users = InMemoryUserStore()
    users.add("ana", "pw-ana-123", "analyst")
    prod = InMemoryProducer()
    c = TestClient(create_app(producer=prod, users=users))
    tok = c.post("/v1/auth/login", json={"username": "ana", "password": "pw-ana-123"}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    a = c.post("/v1/attacks/velocity_burst", headers=h).json()["txn_ids"]
    b = c.post("/v1/attacks/velocity_burst", headers=h).json()["txn_ids"]
    assert a and b and not set(a) & set(b)
    assert len(a) == len(set(a))
