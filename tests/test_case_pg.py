"""T25: Postgres case repository + txn.decision consumer, tested on aiosqlite (no Postgres needed)."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine

from services.case.consumer import handle_decision, run_decision_consumer
from services.case.main import Case, DecisionIn, InMemoryCaseRepository, create_app, open_case
from services.case.repo_pg import PgCaseRepository
from services.common.auth import InMemoryUserStore
from services.common.events import InMemoryProducer

pytest.importorskip("aiosqlite")


def run(coro):
    return asyncio.run(coro)


def decision_msg(i: int, score: float, kind: str = "REVIEW") -> dict:
    return {"txn_id": f"T{i}", "payer_id": "U1", "decided_at": 1_788_000_000_000 + i, "decision": kind,
            "risk_score": score, "layer_scores": {"rules": 0.0, "gbm": score}, "reason_codes": ["RULE_BIG"],
            "rules_fired": [], "model_version": "test", "degraded": False, "latency_ms": 3.0}


@pytest.fixture
def repo(tmp_path: Path) -> PgCaseRepository:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'case.db'}")
    r = PgCaseRepository(engine)
    run(r.create_schema())
    return r


def test_open_case_round_trip(repo: PgCaseRepository):
    async def go():
        await repo.record_decision(decision_msg(1, 0.45))
        case = await open_case(repo, DecisionIn(txn_id="T1", payer_id="U1", decision="REVIEW",
                                                risk_score=0.45, reason_codes=["RULE_BIG"]))
        assert case is not None and case.case_id == "C-T1"
        got = await repo.get("C-T1")
        assert got is not None
        assert (got.payer_id, got.risk_score, got.decision, got.reason_codes) == ("U1", 0.45, "REVIEW", ["RULE_BIG"])
        assert got.status == "OPEN"
        assert got.created_at > 0
    run(go())


def test_open_case_is_idempotent(repo: PgCaseRepository):
    async def go():
        await repo.record_decision(decision_msg(2, 0.5))
        d = DecisionIn(txn_id="T2", payer_id="U1", decision="REVIEW", risk_score=0.5)
        await open_case(repo, d)
        await open_case(repo, d)
        await repo.record_decision(decision_msg(2, 0.5))  # duplicate delivery
        assert len(await repo.list(None, 10)) == 1
        entries = await repo.audit_entries(10)
        assert [e["action"] for e in entries].count("CASE_OPENED") == 1
    run(go())


def test_queue_order_status_filter_and_save(repo: PgCaseRepository):
    async def go():
        for i, s in enumerate([0.55, 0.31, 0.75]):
            await repo.record_decision(decision_msg(i, s))
            await open_case(repo, DecisionIn(txn_id=f"T{i}", payer_id="U1", decision="REVIEW", risk_score=s))
        ordered = [c.txn_id for c in await repo.list("OPEN", 10)]
        assert ordered == ["T1", "T2", "T0"]  # by priority: 0.31 and 0.75 sit near thresholds, 0.55 is far
        c = await repo.get("C-T2")
        assert c is not None
        c.status, c.assigned_to, c.notes, c.resolved_at = "CONFIRMED_FRAUD", "ana", "mule", 1_788_000_009_000
        await repo.save(c)
        assert (await repo.get("C-T2")).status == "CONFIRMED_FRAUD"
        assert "C-T2" not in [x.case_id for x in await repo.list("OPEN", 10)]
        assert (await repo.get("C-T2")).resolved_at == 1_788_000_009_000
    run(go())


def test_audit_is_insert_only_in_api(repo: PgCaseRepository):
    async def go():
        await repo.audit("ana", "CASE_ASSIGNED", "case", "C-X", {"k": 1})
        rows = await repo.audit_entries(5)
        assert rows[0]["details"] == {"k": 1} and rows[0]["actor"] == "ana"
        assert not hasattr(repo, "update_audit") and not hasattr(repo, "delete_audit")
    run(go())


def test_handle_decision_only_opens_cases_for_review(repo: PgCaseRepository):
    async def go():
        assert await handle_decision(json.dumps(decision_msg(7, 0.95, "DECLINE")), repo) is None
        assert await handle_decision(decision_msg(8, 0.5), repo) is not None
        assert await handle_decision(b"{broken", repo) is None
        assert await handle_decision({"txn_id": "x"}, repo) is None
        assert [c.txn_id for c in await repo.list(None, 10)] == ["T8"]
    run(go())


class FakeSource:
    def __init__(self, items: list[bytes]):
        self.items = list(items)
        self.commits = 0
        self.closed = False

    def poll(self, timeout: float) -> bytes | None:
        return self.items.pop(0) if self.items else None

    def commit(self) -> None:
        self.commits += 1

    def close(self) -> None:
        self.closed = True


def test_consumer_loop_persists_and_stops(repo: PgCaseRepository):
    async def go():
        stop = asyncio.Event()
        msgs = [json.dumps(decision_msg(1, 0.45)).encode(), b"junk", json.dumps(decision_msg(2, 0.6)).encode()]
        src = FakeSource(msgs)
        orig_poll = src.poll

        def poll_then_stop(timeout: float):
            out = orig_poll(timeout)
            if out is None:
                stop.set()
            return out
        src.poll = poll_then_stop  # type: ignore[method-assign]
        handled = await run_decision_consumer(src, repo, stop, poll_timeout=0.01)
        assert handled == 3 and src.commits == 3 and src.closed
        assert {c.txn_id for c in await repo.list(None, 10)} == {"T1", "T2"}
    run(go())


def test_http_api_runs_on_pg_repository(repo: PgCaseRepository):
    users = InMemoryUserStore()
    users.add("adm", "pw-adm-123", "admin")
    users.add("vic", "pw-vic-123", "viewer")
    prod = InMemoryProducer()
    client = TestClient(create_app(repo=repo, producer=prod, users=users))

    def hdr(name: str, pw: str) -> dict:
        tok = client.post("/v1/auth/login", json={"username": name, "password": pw}).json()["access_token"]
        return {"Authorization": f"Bearer {tok}"}

    assert run(handle_decision(decision_msg(3, 0.4), repo)) is not None
    r = client.get("/v1/cases", headers=hdr("vic", "pw-vic-123"))
    assert r.status_code == 200 and [c["txn_id"] for c in r.json()] == ["T3"]
    assert client.get("/v1/cases/C-T3", headers=hdr("vic", "pw-vic-123")).json()["payer_id"] == "U1"
    assert client.get("/v1/cases/C-nope", headers=hdr("vic", "pw-vic-123")).status_code == 404


def test_in_memory_repo_still_satisfies_protocol():
    repo = InMemoryCaseRepository()
    case = Case(case_id="C-Z", txn_id="Z", payer_id="U", risk_score=0.4, decision="REVIEW",
                reason_codes=[], priority=0.5)
    assert run(repo.add(case)) is True and run(repo.add(case)) is False
