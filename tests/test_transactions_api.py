"""T59: GET /v1/transactions (+ detail) over the case service's live history."""
import pytest
from fastapi.testclient import TestClient

from services.case.investigation import InMemoryInvestigationSource
from services.case.main import InMemoryCaseRepository, create_app
from services.case.transactions_api import TxnQuery, join_row, query_transactions
from services.common.auth import InMemoryUserStore
from services.common.events import InMemoryProducer

T0 = 1_767_225_600_000


def _tx(i, payer="PAYER1", payee="PAYEE1", amount=100.0, when=0):
    return {"txn_id": f"T{i}", "event_time": T0 + when, "payer_id": payer, "payee_id": payee,
            "payer_vpa": f"{payer.lower()}@okaxis", "payee_vpa": f"{payee.lower()}@ybl", "amount": amount,
            "txn_type": "P2P", "channel": "APP", "device_id": "D1", "city": "Pune", "lat": 18.5, "lon": 73.8}


def _dec(i, decision, score, reasons=(), degraded=False):
    return {"txn_id": f"T{i}", "payer_id": "PAYER1", "decision": decision, "risk_score": score,
            "reason_codes": list(reasons), "latency_ms": 12.5, "model_version": "gbm-v3",
            "degraded": degraded, "layer_scores": {"rules": 0.1, "gbm": score}, "rules_fired": ["R1"]}


@pytest.fixture
def data():
    txns = [_tx(1, amount=50.0, when=1), _tx(2, payer="PAYER2", amount=900.0, when=2),
            _tx(3, payee="PAYEE9", amount=300.0, when=3), _tx(4, amount=10.0, when=4),
            _tx(5, payer="PAYER2", payee="PAYEE7", amount=700.0, when=5)]
    decisions = {"T1": _dec(1, "APPROVE", 0.05), "T2": _dec(2, "DECLINE", 0.92, ["velocity"]),
                 "T3": _dec(3, "REVIEW", 0.41, ["new payee"], degraded=True), "T5": _dec(5, "REVIEW", 0.33)}
    return txns, decisions


@pytest.fixture
def client(data):
    txns, decisions = data
    users = InMemoryUserStore()
    for n, r in (("adm", "admin"), ("ana", "analyst"), ("vic", "viewer")):
        users.add(n, f"pw-{n}-12345", r)
    src = InMemoryInvestigationSource(list(txns), dict(decisions))
    c = TestClient(create_app(repo=InMemoryCaseRepository(), producer=InMemoryProducer(), users=users,
                              investigation=src))

    def hdr(n):
        t = c.post("/v1/auth/login", json={"username": n, "password": f"pw-{n}-12345"}).json()["access_token"]
        return {"Authorization": f"Bearer {t}"}

    return c, hdr


def _q(txns, decisions, **kw):
    return query_transactions(txns, decisions, TxnQuery(**kw), "admin")


def test_default_is_newest_first_with_envelope(data):
    txns, decisions = data
    r = _q(txns, decisions)
    assert r["total"] == 5 and r["page"] == 1 and r["page_size"] == 50
    assert [i["txn_id"] for i in r["items"]] == ["T5", "T4", "T3", "T2", "T1"]


def test_row_fields_and_undecided_rows_are_null_not_fake(data):
    txns, decisions = data
    row = _q(txns, decisions, order="asc")["items"][3]          # T4 has no decision yet
    assert row["txn_id"] == "T4" and row["decision"] is None and row["risk_score"] is None
    assert row["reason_codes"] == [] and row["degraded"] is None and row["latency_ms"] is None
    t3 = _q(txns, decisions, order="asc")["items"][2]
    assert t3["decision"] == "REVIEW" and t3["risk_score"] == 0.41 and t3["reason_codes"] == ["new payee"]
    assert t3["latency_ms"] == 12.5 and t3["model_version"] == "gbm-v3" and t3["degraded"] is True
    assert t3["amount"] == 300.0 and t3["city"] == "Pune" and t3["lat"] == 18.5 and t3["lon"] == 73.8
    assert t3["channel"] == "APP" and t3["txn_type"] == "P2P" and t3["event_time"] == T0 + 3
    assert isinstance(t3["amount"], float) and isinstance(t3["event_time"], int)


def test_pagination_and_total(data):
    txns, decisions = data
    r = _q(txns, decisions, page=2, page_size=2)
    assert r["total"] == 5 and r["page"] == 2 and r["page_size"] == 2
    assert [i["txn_id"] for i in r["items"]] == ["T3", "T2"]
    assert _q(txns, decisions, page=9, page_size=2)["items"] == []


def test_sort_by_amount_and_risk_score_nulls_last(data):
    txns, decisions = data
    by_amount = _q(txns, decisions, sort="amount", order="asc")["items"]
    assert [i["txn_id"] for i in by_amount] == ["T4", "T1", "T3", "T5", "T2"]
    by_risk = _q(txns, decisions, sort="risk_score", order="desc")["items"]
    assert [i["txn_id"] for i in by_risk] == ["T2", "T3", "T5", "T1", "T4"]
    by_risk_asc = _q(txns, decisions, sort="risk_score", order="asc")["items"]
    assert [i["txn_id"] for i in by_risk_asc] == ["T1", "T5", "T3", "T2", "T4"]


def test_filters_decision_score_payer_payee_q_and_time(data):
    txns, decisions = data
    assert [i["txn_id"] for i in _q(txns, decisions, decision="REVIEW")["items"]] == ["T5", "T3"]
    assert [i["txn_id"] for i in _q(txns, decisions, min_score=0.4)["items"]] == ["T3", "T2"]
    assert [i["txn_id"] for i in _q(txns, decisions, max_score=0.1)["items"]] == ["T1"]
    # score filters drop undecided rows
    assert "T4" not in [i["txn_id"] for i in _q(txns, decisions, min_score=0.0)["items"]]
    assert [i["txn_id"] for i in _q(txns, decisions, payer_id="PAYER2")["items"]] == ["T5", "T2"]
    assert [i["txn_id"] for i in _q(txns, decisions, payee_id="PAYEE9")["items"]] == ["T3"]
    assert [i["txn_id"] for i in _q(txns, decisions, q="payee7")["items"]] == ["T5"]
    assert [i["txn_id"] for i in _q(txns, decisions, q="t4")["items"]] == ["T4"]
    assert [i["txn_id"] for i in _q(txns, decisions, since=T0 + 2, until=T0 + 3)["items"]] == ["T3", "T2"]


def test_unknown_sort_is_rejected(data):
    txns, decisions = data
    with pytest.raises(ValueError):
        _q(txns, decisions, sort="payer_id")


def test_vpas_masked_for_non_admin_only(data):
    txns, decisions = data
    masked = join_row(txns[0], decisions["T1"], masked=True)
    assert masked["payer_vpa"] == "pa****@okaxis" and masked["payee_vpa"].endswith("@ybl")
    assert join_row(txns[0], decisions["T1"], masked=False)["payer_vpa"] == "payer1@okaxis"


def test_endpoint_roles_and_validation(client):
    c, hdr = client
    assert c.get("/v1/transactions").status_code == 401
    assert c.get("/v1/transactions", headers=hdr("vic")).status_code == 200
    assert c.get("/v1/transactions?page_size=201", headers=hdr("vic")).status_code == 422
    assert c.get("/v1/transactions?page=0", headers=hdr("vic")).status_code == 422
    assert c.get("/v1/transactions?decision=MAYBE", headers=hdr("vic")).status_code == 422
    assert c.get("/v1/transactions?sort=payer_id", headers=hdr("vic")).status_code == 422
    assert c.get("/v1/transactions?min_score=1.5", headers=hdr("vic")).status_code == 422


def test_endpoint_masks_vpas_by_role(client):
    c, hdr = client
    v = c.get("/v1/transactions?q=T1", headers=hdr("vic")).json()
    assert v["items"][0]["payer_vpa"] == "pa****@okaxis"
    a = c.get("/v1/transactions?q=T1", headers=hdr("adm")).json()
    assert a["items"][0]["payer_vpa"] == "payer1@okaxis"


def test_endpoint_envelope_and_filters(client):
    c, hdr = client
    r = c.get("/v1/transactions?decision=REVIEW&sort=risk_score&order=desc&page_size=1", headers=hdr("ana")).json()
    assert set(r) == {"items", "total", "page", "page_size"}
    assert r["total"] == 2 and r["items"][0]["txn_id"] == "T3" and r["page_size"] == 1


def test_detail_has_layer_scores_and_rules(client):
    c, hdr = client
    d = c.get("/v1/transactions/T3", headers=hdr("ana")).json()
    assert d["txn_id"] == "T3" and d["decision"] == "REVIEW"
    assert d["layer_scores"] == {"rules": 0.1, "gbm": 0.41} and d["rules_fired"] == ["R1"]
    assert c.get("/v1/transactions/NOPE", headers=hdr("ana")).status_code == 404
    assert c.get("/v1/transactions/T3").status_code == 401


def test_empty_history_returns_empty_page():
    users = InMemoryUserStore()
    users.add("vic", "pw-vic-12345", "viewer")
    c = TestClient(create_app(repo=InMemoryCaseRepository(), producer=InMemoryProducer(), users=users,
                              investigation=InMemoryInvestigationSource()))
    t = c.post("/v1/auth/login", json={"username": "vic", "password": "pw-vic-12345"}).json()["access_token"]
    r = c.get("/v1/transactions", headers={"Authorization": f"Bearer {t}"}).json()
    assert r == {"items": [], "total": 0, "page": 1, "page_size": 50}
