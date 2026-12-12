import asyncio

import pytest
from fastapi.testclient import TestClient

from services.case.main import InMemoryCaseRepository, create_app, priority
from services.common.auth import InMemoryUserStore
from services.common.events import TOPIC_LABELS, InMemoryProducer


@pytest.fixture
def env():
    users = InMemoryUserStore()
    for n, r in (("adm", "admin"), ("ana", "analyst"), ("vic", "viewer")):
        users.add(n, f"pw-{n}-12345", r)
    prod, repo = InMemoryProducer(), InMemoryCaseRepository()
    c = TestClient(create_app(repo=repo, producer=prod, users=users))

    def hdr(n):
        t = c.post("/v1/auth/login", json={"username": n, "password": f"pw-{n}-12345"}).json()["access_token"]
        return {"Authorization": f"Bearer {t}"}

    return c, prod, repo, hdr


def decision(i, score, kind="REVIEW"):
    return {"txn_id": f"T{i}", "payer_id": "U1", "decision": kind, "risk_score": score,
            "reason_codes": ["9 payments in the last 1 minute"]}


def test_priority_peaks_at_thresholds():
    assert priority(0.3) == 1.0 and priority(0.8) == 1.0
    assert priority(0.3) > priority(0.4) > priority(0.55)
    assert priority(0.55) == 0.0


def test_queue_orders_by_uncertainty(env):
    c, _, _, hdr = env
    for i, s in enumerate([0.55, 0.31, 0.75, 0.45]):
        assert c.post("/v1/cases", json=decision(i, s), headers=hdr("adm")).status_code == 201
    ids = [x["txn_id"] for x in c.get("/v1/cases", headers=hdr("vic")).json()]
    assert ids == ["T1", "T2", "T3", "T0"]


def test_only_review_decisions_open_cases_and_idempotent(env):
    c, _, repo, hdr = env
    assert c.post("/v1/cases", json=decision(1, 0.9, "DECLINE"), headers=hdr("adm")).status_code == 422
    c.post("/v1/cases", json=decision(2, 0.4), headers=hdr("adm"))
    c.post("/v1/cases", json=decision(2, 0.4), headers=hdr("adm"))
    assert len(c.get("/v1/cases", headers=hdr("vic")).json()) == 1
    entries = asyncio.run(repo.audit_entries(10))
    assert len([a for a in entries if a["action"] == "CASE_OPENED"]) == 1


def test_label_produces_event_updates_status_and_audits(env):
    c, prod, _repo, hdr = env
    c.post("/v1/cases", json=decision(1, 0.4), headers=hdr("adm"))
    r = c.post("/v1/cases/C-T1/label", json={"is_fraud": True, "fraud_type": "account_takeover"},
               headers=hdr("ana"))
    assert r.status_code == 200 and r.json()["status"] == "CONFIRMED_FRAUD"
    topic, key, value = prod.messages[-1]
    assert topic == TOPIC_LABELS and key == "T1"
    assert value["is_fraud"] is True and value["analyst_id"] == "ana" and value["case_id"] == "C-T1"
    assert c.post("/v1/cases/C-T1/label", json={"is_fraud": False}, headers=hdr("ana")).status_code == 409
    assert c.get("/v1/cases", headers=hdr("vic")).json() == []
    actions = [a["action"] for a in c.get("/v1/audit", headers=hdr("adm")).json()]
    assert actions[0] == "CASE_LABELLED" and "CASE_OPENED" in actions


def test_rbac(env):
    c, _, _, hdr = env
    c.post("/v1/cases", json=decision(1, 0.4), headers=hdr("adm"))
    assert c.get("/v1/cases").status_code == 401
    assert c.post("/v1/cases/C-T1/label", json={"is_fraud": True}, headers=hdr("vic")).status_code == 403
    assert c.post("/v1/cases", json=decision(5, 0.4), headers=hdr("ana")).status_code == 403
    assert c.get("/v1/audit", headers=hdr("ana")).status_code == 403
    assert c.post("/v1/cases/C-NOPE/label", json={"is_fraud": True}, headers=hdr("ana")).status_code == 404


def test_assign_moves_to_in_review(env):
    c, _, _, hdr = env
    c.post("/v1/cases", json=decision(1, 0.4), headers=hdr("adm"))
    r = c.post("/v1/cases/C-T1/assign", headers=hdr("ana")).json()
    assert r["status"] == "IN_REVIEW" and r["assigned_to"] == "ana"
    assert c.get("/v1/cases?status=IN_REVIEW", headers=hdr("vic")).json()[0]["case_id"] == "C-T1"


def test_live_consumer_opens_cases_and_feeds_investigation():
    import asyncio
    import json

    from services.case.consumer import handle_live
    from services.case.investigation import InMemoryInvestigationSource
    from services.case.main import InMemoryCaseRepository

    repo, inv = InMemoryCaseRepository(), InMemoryInvestigationSource()
    raw = {"txn_id": "T9", "event_time": 1, "payer_id": "U1", "payee_id": "U2", "amount": 10.0, "device_id": "D1"}
    dec = {"txn_id": "T9", "payer_id": "U1", "decided_at": 2, "decision": "REVIEW", "risk_score": 0.5,
           "layer_scores": {}, "reason_codes": ["x"], "rules_fired": [], "model_version": "m",
           "degraded": False, "latency_ms": 1.0}

    async def go():
        await handle_live("txn.raw", json.dumps(raw), repo, inv)
        await handle_live("txn.decision", json.dumps(dec), repo, inv)
        await handle_live("txn.raw", b"not json", repo, inv)
        return await repo.get("C-T9")

    case = asyncio.run(go())
    assert case is not None and case.txn_id == "T9"
    assert inv.transactions == [raw] and inv.decisions["T9"]["decision"] == "REVIEW"
