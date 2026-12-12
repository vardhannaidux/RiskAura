import asyncio

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from services.case.investigation import (
    InMemoryInvestigationSource,
    SqlInvestigationSource,
    build_investigation,
)
from services.case.main import InMemoryCaseRepository, create_app
from services.common.auth import InMemoryUserStore
from services.common.events import InMemoryProducer

T0 = 1_767_225_600_000
HOUR = 3_600_000


def _tx(i, payer, payee, device, amount=100.0, when=0, payer_vpa=None):
    return {"txn_id": f"T{i}", "event_time": T0 + when * HOUR, "payer_id": payer, "payee_id": payee,
            "payee_type": "PERSON", "amount": amount, "txn_type": "P2P", "channel": "APP",
            "device_id": device, "city": "Pune", "payer_vpa": payer_vpa or f"{payer.lower()}@okaxis",
            "payee_vpa": f"{payee.lower()}@ybl", "ip_address": "49.10.20.30"}


@pytest.fixture
def graph():
    """A -> B money (A and B share device DA); B -> C money; C -> D money (D is 3 hops away);
    E shares device DB with C (so E is two hops: A -> B -> C -> E via a device is 3, but C is 2 hops)."""
    txns = [
        _tx(1, "A", "B", "DA", 500.0, when=1),
        _tx(2, "B", "C", "DB", 900.0, when=2),
        _tx(3, "C", "D", "DC", 1200.0, when=3),
        _tx(4, "X", "A", "DA", 50.0, when=4),        # X shares A's device: one hop via device
        _tx(5, "E", "Z", "DB", 10.0, when=5),        # E shares C's device DB but is not linked to A
        _tx(6, "A", "B", "DA", 700.0, when=6),
    ]
    decisions = {"T6": {"txn_id": "T6", "decision": "REVIEW", "risk_score": 0.61, "decided_at": T0 + 6 * HOUR,
                        "reason_codes": ["amount 7x the usual", "new payee"]},
                 "T1": {"txn_id": "T1", "decision": "APPROVE", "risk_score": 0.05, "decided_at": T0 + HOUR,
                        "reason_codes": []}}
    return InMemoryInvestigationSource(txns, decisions)


def _run(coro):
    return asyncio.run(coro)


def test_timeline_is_newest_first_with_decisions(graph):
    r = _run(build_investigation("A", graph, "analyst"))
    assert [t["txn_id"] for t in r["timeline"]] == ["T6", "T4", "T1"]
    assert r["timeline"][0]["direction"] == "out" and r["timeline"][1]["direction"] == "in"
    assert r["timeline"][0]["decision"] == "REVIEW" and r["timeline"][0]["risk_score"] == 0.61
    assert "decision" not in r["timeline"][1]


def test_linked_accounts_within_two_hops(graph):
    r = _run(build_investigation("A", graph, "admin"))
    hops = {n["account_id"]: n["hops"] for n in r["linked_accounts"]["nodes"]}
    assert hops["A"] == 0 and hops["B"] == 1 and hops["X"] == 1      # money and shared device
    assert hops["C"] == 2                                              # B -> C is the second hop
    assert hops["E"] == 2                                              # shares device DB with B (hop 1)
    assert "D" not in hops and "Z" not in hops                         # three hops away
    kinds = {(e["source"], e["target"], e["kind"]) for e in r["linked_accounts"]["edges"]}
    assert ("A", "B", "money") in kinds and ("A", "X", "shared_device") in kinds


def test_edges_carry_counts_and_amounts(graph):
    r = _run(build_investigation("A", graph, "admin"))
    ab = next(e for e in r["linked_accounts"]["edges"] if (e["source"], e["target"]) == ("A", "B"))
    assert ab["kind"] == "money" and ab["count"] == 2 and ab["amount"] == 1200.0


def test_devices_show_other_accounts(graph):
    r = _run(build_investigation("A", graph, "admin"))
    assert [d["device_id"] for d in r["devices"]] == ["DA"]
    assert r["devices"][0]["other_accounts"] == ["X"]


def test_ip_addresses_are_not_part_of_the_timeline_by_default(graph):
    r = _run(build_investigation("A", graph, "viewer"))
    assert all("ip_address" not in t for t in r["timeline"])


def test_latest_reason_codes_come_from_the_newest_decided_transaction(graph):
    r = _run(build_investigation("A", graph, "admin"))
    assert r["reason_codes"]["txn_id"] == "T6"
    assert r["reason_codes"]["codes"] == ["amount 7x the usual", "new payee"]
    assert r["reason_codes"]["risk_score"] == pytest.approx(0.61)
    assert r["reason_codes"]["layer_scores"] == {}  # fixture decisions carry no layer scores
    assert _run(build_investigation("D", graph, "admin"))["reason_codes"] is None


def test_non_admin_roles_get_masked_pii(graph):
    viewer = _run(build_investigation("A", graph, "viewer"))
    assert viewer["masked"] is True
    assert viewer["devices"][0]["device_id"] == "**"               # two-character ids are fully masked
    assert viewer["timeline"][0]["device_id"] == "**"
    admin = _run(build_investigation("A", graph, "admin"))
    assert admin["masked"] is False and admin["devices"][0]["device_id"] == "DA"


def test_truncation_flag(graph):
    r = _run(build_investigation("A", graph, "admin", timeline_limit=2))
    assert len(r["timeline"]) == 2 and r["truncated"] is True


def test_unknown_account_is_empty_not_an_error(graph):
    r = _run(build_investigation("NOPE", graph, "admin"))
    assert r["timeline"] == [] and r["devices"] == [] and r["linked_accounts"]["nodes"][0]["account_id"] == "NOPE"


def test_sql_source_matches_the_in_memory_source(tmp_path):
    eng = sa.create_engine(f"sqlite:///{tmp_path / 'inv.db'}")
    md = sa.MetaData()
    tx = sa.Table("transactions", md, sa.Column("txn_id", sa.Text, primary_key=True),
                  sa.Column("event_time", sa.DateTime(timezone=True)), sa.Column("payer_id", sa.Text),
                  sa.Column("payee_id", sa.Text), sa.Column("payee_type", sa.Text),
                  sa.Column("amount", sa.Numeric(14, 2)), sa.Column("txn_type", sa.Text),
                  sa.Column("channel", sa.Text), sa.Column("device_id", sa.Text), sa.Column("city", sa.Text))
    dec = sa.Table("decisions", md, sa.Column("txn_id", sa.Text, primary_key=True),
                   sa.Column("payer_id", sa.Text), sa.Column("decided_at", sa.DateTime(timezone=True)),
                   sa.Column("decision", sa.Text), sa.Column("risk_score", sa.Float),
                   sa.Column("reason_codes", sa.JSON))
    md.create_all(eng)
    mem = InMemoryInvestigationSource()
    from datetime import UTC, datetime

    for i, t in enumerate([_tx(1, "A", "B", "DA", 500.0, when=1), _tx(2, "B", "C", "DB", 900.0, when=2),
                           _tx(4, "X", "A", "DA", 50.0, when=4)]):
        mem.transactions.append(t)
        row = {k: v for k, v in t.items() if k in {c.name for c in tx.columns}}
        row["event_time"] = datetime.fromtimestamp(t["event_time"] / 1000, tz=UTC)
        with eng.begin() as c:
            c.execute(tx.insert().values(**row))
    mem.decisions["T1"] = {"txn_id": "T1", "decision": "APPROVE", "risk_score": 0.1, "decided_at": T0,
                           "reason_codes": []}
    with eng.begin() as c:
        c.execute(dec.insert().values(txn_id="T1", payer_id="A", decided_at=datetime.fromtimestamp(T0 / 1000, tz=UTC),
                                      decision="APPROVE", risk_score=0.1, reason_codes=[]))
    sql = SqlInvestigationSource(eng)
    a = _run(build_investigation("A", mem, "admin"))
    b = _run(build_investigation("A", sql, "admin"))
    assert [t["txn_id"] for t in a["timeline"]] == [t["txn_id"] for t in b["timeline"]]
    assert {(n["account_id"], n["hops"]) for n in a["linked_accounts"]["nodes"]} == \
           {(n["account_id"], n["hops"]) for n in b["linked_accounts"]["nodes"]}
    assert b["timeline"][-1]["decision"] == "APPROVE"


@pytest.fixture
def client(graph):
    users = InMemoryUserStore()
    for n, r in (("adm", "admin"), ("ana", "analyst"), ("vic", "viewer")):
        users.add(n, f"pw-{n}-12345", r)
    c = TestClient(create_app(repo=InMemoryCaseRepository(), producer=InMemoryProducer(), users=users,
                              investigation=graph))

    def hdr(n):
        t = c.post("/v1/auth/login", json={"username": n, "password": f"pw-{n}-12345"}).json()["access_token"]
        return {"Authorization": f"Bearer {t}"}

    return c, hdr


def test_endpoint_masks_for_viewers_and_not_for_admins(client):
    c, hdr = client
    v = c.get("/v1/accounts/A", headers=hdr("vic")).json()
    assert v["masked"] is True and v["devices"][0]["device_id"] == "**"
    a = c.get("/v1/accounts/A", headers=hdr("adm")).json()
    assert a["masked"] is False and a["devices"][0]["device_id"] == "DA"
    assert c.get("/v1/accounts/A").status_code in (401, 403)


def test_endpoint_bounds_the_timeline_limit(client):
    c, hdr = client
    body = c.get("/v1/accounts/A?timeline_limit=1", headers=hdr("ana")).json()
    assert len(body["timeline"]) == 1 and body["truncated"] is True
    assert c.get("/v1/accounts/A?timeline_limit=0", headers=hdr("ana")).json()["timeline"]  # clamped to 1
