"""Case service (feature 29-30): analyst review queue, labels -> Kafka `labels`, append-only audit log.

Storage is behind ``CaseRepository`` (in-memory here; a Postgres implementation maps to the `cases`,
`labels` and `audit_log` tables in db/init/001_schema.sql).
"""
from __future__ import annotations

import asyncio
import os
import threading
import time
import uuid
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, field
from typing import Any, Literal, Protocol

from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel

from services.case.geo_graph import geo_feature_collection, impossible_travel, mule_rings
from services.case.investigation import (
    InMemoryInvestigationSource,
    InvestigationSource,
    build_investigation,
)
from services.case.transactions_api import MAX_PAGE_SIZE, TxnQuery, find_transaction, query_transactions
from services.common import metrics as M
from services.common.auth import Principal, UserStore, login, require_role
from services.common.cors import add_cors
from services.common.events import TOPIC_LABELS, EventProducer, KafkaEventProducer
from services.common.logging import setup_logging
from services.common.models import AnalystLabel
from services.common.settings import get_settings
from services.common.users import default_user_store

SERVICE = "case"
log = setup_logging(SERVICE)

REVIEW_THRESHOLD = 0.3
DECLINE_THRESHOLD = 0.8
OPEN_STATUSES = ("OPEN", "IN_REVIEW")


def priority(risk_score: float, review: float = REVIEW_THRESHOLD, decline: float = DECLINE_THRESHOLD) -> float:
    """Active-learning priority in [0, 1]: 1 when the score sits exactly on a decision threshold
    (the model is least sure there), falling linearly to 0 at a distance of 0.25."""
    d = min(abs(risk_score - review), abs(risk_score - decline))
    return max(0.0, 1.0 - d / 0.25)


@dataclass
class Case:
    case_id: str
    txn_id: str
    payer_id: str
    risk_score: float
    decision: str
    reason_codes: list[str]
    priority: float
    status: str = "OPEN"
    assigned_to: str | None = None
    created_at: int = field(default_factory=lambda: int(time.time() * 1000))
    resolved_at: int | None = None
    notes: str | None = None


class CaseRepository(Protocol):
    """Async storage: in-memory for tests, ``repo_pg.PgCaseRepository`` for Postgres."""

    async def record_decision(self, decision: dict[str, Any]) -> None: ...
    async def add(self, case: Case) -> bool: ...
    async def get(self, case_id: str) -> Case | None: ...
    async def list(self, status: str | None, limit: int) -> list[Case]: ...
    async def save(self, case: Case) -> None: ...
    async def audit(self, actor: str, action: str, entity_type: str, entity_id: str,
                    details: dict[str, Any]) -> None: ...
    async def audit_entries(self, limit: int, entity_id: str | None = None) -> list[dict[str, Any]]: ...


class InMemoryCaseRepository:
    def __init__(self) -> None:
        self._cases: dict[str, Case] = {}
        self._audit: list[dict[str, Any]] = []
        self._decisions: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    async def record_decision(self, decision: dict[str, Any]) -> None:
        self._decisions.setdefault(decision["txn_id"], dict(decision))

    async def add(self, case: Case) -> bool:
        with self._lock:
            if case.case_id in self._cases:
                return False
            self._cases[case.case_id] = case
            return True

    async def get(self, case_id: str) -> Case | None:
        return self._cases.get(case_id)

    async def list(self, status: str | None, limit: int) -> list[Case]:
        rows = [c for c in self._cases.values() if status is None or c.status == status]
        return sorted(rows, key=lambda c: (-c.priority, c.created_at))[:limit]

    async def save(self, case: Case) -> None:
        self._cases[case.case_id] = case

    async def audit(self, actor: str, action: str, entity_type: str, entity_id: str,
                    details: dict[str, Any]) -> None:
        with self._lock:   # append-only: there is deliberately no update/delete method
            self._audit.append({"id": len(self._audit) + 1, "at": int(time.time() * 1000), "actor": actor,
                                "action": action, "entity_type": entity_type, "entity_id": entity_id,
                                "details": details})

    async def audit_entries(self, limit: int, entity_id: str | None = None) -> list[dict[str, Any]]:
        rows = [a for a in reversed(self._audit) if entity_id is None or a["entity_id"] == entity_id]
        return rows[:limit]


class LabelRequest(BaseModel):
    is_fraud: bool
    fraud_type: str | None = None
    notes: str | None = None


class LoginRequest(BaseModel):
    username: str
    password: str


class DecisionIn(BaseModel):
    txn_id: str
    payer_id: str
    decision: str
    risk_score: float
    reason_codes: list[str] = []


async def open_case(repo: CaseRepository, d: DecisionIn, actor: str = "system") -> Case | None:
    """Create a case for a REVIEW decision. Idempotent per txn (case_id = 'C-<txn_id>')."""
    if d.decision != "REVIEW":
        return None
    case = Case(case_id=f"C-{d.txn_id}", txn_id=d.txn_id, payer_id=d.payer_id, risk_score=d.risk_score,
                decision=d.decision, reason_codes=d.reason_codes, priority=priority(d.risk_score))
    if not await repo.add(case):
        return await repo.get(case.case_id)
    await repo.audit(actor, "CASE_OPENED", "case", case.case_id, {"txn_id": d.txn_id, "priority": case.priority})
    return case


class _NoHistory:
    """Investigation sink that ignores everything (the case writer only opens cases)."""


def create_app(repo: CaseRepository | None = None, producer: EventProducer | None = None,
               users: UserStore | None = None, investigation: InvestigationSource | None = None,
               consumer_enabled: bool = False) -> FastAPI:
    s = get_settings()
    repo = repo or InMemoryCaseRepository()
    investigation = investigation or InMemoryInvestigationSource()
    state: dict[str, Any] = {"producer": producer, "users": users}
    live: dict[str, Any] = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        tasks: list[asyncio.Task] = []
        stop = asyncio.Event()
        if consumer_enabled:
            from services.case.consumer import KafkaTopicSource, run_live_consumer
            from services.common.events import TOPIC_DECISION as DEC
            # 1) case writer: stable group, resumes from its committed offset (no replay) and opens cases.
            writer = asyncio.create_task(run_live_consumer(
                KafkaTopicSource(s.kafka_bootstrap, "case-writer", (DEC,)), repo, _NoHistory(), stop))
            # 2) history loader: a fresh group per start replays raw txns + decisions (7-day retention) into
            #    the in-memory investigation store only. No database writes, so it catches up in seconds.
            group = f"case-live-{uuid.uuid4().hex[:8]}"
            loader = asyncio.create_task(run_live_consumer(KafkaTopicSource(s.kafka_bootstrap, group), None, investigation, stop))
            tasks = [writer, loader]
            live["task"] = loader
            live["writer"] = writer
            task = loader
            task.add_done_callback(lambda t: live.__setitem__(
                "error", None if t.cancelled() or t.exception() is None else repr(t.exception())[:300]))
        try:
            yield
        finally:
            stop.set()
            if tasks:
                await asyncio.wait(set(tasks), timeout=5)

    app = FastAPI(title="Risk Aura case service", version="0.1.0", lifespan=lifespan)
    add_cors(app)
    M.mount_metrics(app)

    def prod() -> EventProducer:
        if state["producer"] is None:
            state["producer"] = KafkaEventProducer(s.kafka_bootstrap, client_id=SERVICE)
        return state["producer"]

    @app.get("/healthz")
    def healthz() -> dict:
        task = live.get("task")
        return {"status": "ok", "service": SERVICE,
                "consumer": None if task is None else ("running" if not task.done() else "stopped"),
                "case_writer": None if live.get("writer") is None else ("running" if not live["writer"].done() else "stopped"),
                "consumer_error": live.get("error"),
                "investigation_txns": len(getattr(investigation, "transactions", []) or []),
                "investigation_decisions": len(getattr(investigation, "decisions", {}) or {})}

    @app.post("/v1/auth/login")
    def do_login(req: LoginRequest) -> dict:
        if state["users"] is None:
            state["users"] = default_user_store()
        return {"access_token": login(state["users"], req.username, req.password), "token_type": "bearer"}

    @app.post("/v1/cases", status_code=201)
    async def create_case(d: DecisionIn, p: Principal = Depends(require_role("admin"))) -> dict:
        case = await open_case(repo, d, p.username)
        if case is None:
            raise HTTPException(422, "only REVIEW decisions open cases")
        return asdict(case)

    @app.get("/v1/cases")
    async def list_cases(status: str | None = "OPEN", limit: int = 50,
                   _: Principal = Depends(require_role("viewer"))) -> list[dict]:
        if status is not None and status not in ("OPEN", "IN_REVIEW", "CONFIRMED_FRAUD", "FALSE_POSITIVE"):
            raise HTTPException(422, "unknown status")
        return [asdict(c) for c in await repo.list(status, max(1, min(limit, 500)))]

    @app.get("/v1/cases/{case_id}")
    async def get_case(case_id: str, _: Principal = Depends(require_role("viewer"))) -> dict:
        c = await repo.get(case_id)
        if c is None:
            raise HTTPException(404, "case not found")
        return asdict(c)

    @app.get("/v1/accounts/{account_id}")
    async def investigate_account(account_id: str, timeline_limit: int = 100,
                                  p: Principal = Depends(require_role("viewer"))) -> dict:
        """Timeline, devices, linked accounts (<= 2 hops) and latest reason codes. PII masked unless admin."""
        limit = max(1, min(timeline_limit, 500))
        return await build_investigation(account_id, investigation, p.role, timeline_limit=limit)

    @app.get("/v1/transactions")
    def list_transactions(
            page: int = Query(1, ge=1),
            page_size: int = Query(50, ge=1, le=MAX_PAGE_SIZE),
            sort: Literal["event_time", "amount", "risk_score"] = "event_time",
            order: Literal["asc", "desc"] = "desc",
            decision: Literal["APPROVE", "REVIEW", "DECLINE"] | None = None,
            min_score: float | None = Query(None, ge=0, le=1),
            max_score: float | None = Query(None, ge=0, le=1),
            payer_id: str | None = Query(None, min_length=1, max_length=64),
            payee_id: str | None = Query(None, min_length=1, max_length=64),
            q: str | None = Query(None, min_length=1, max_length=64),
            since: int | None = Query(None, ge=0, description="epoch ms, inclusive"),
            until: int | None = Query(None, ge=0, description="epoch ms, inclusive"),
            p: Principal = Depends(require_role("viewer"))) -> dict:
        """Live transactions joined with their decisions. VPAs masked unless admin."""
        query = TxnQuery(page=page, page_size=page_size, sort=sort, order=order, decision=decision,
                         min_score=min_score, max_score=max_score, payer_id=payer_id, payee_id=payee_id,
                         q=q, since=since, until=until)
        txns = list(getattr(investigation, "transactions", None) or [])
        decisions = dict(getattr(investigation, "decisions", None) or {})
        return query_transactions(txns, decisions, query, p.role)

    @app.get("/v1/transactions/{txn_id}")
    def get_transaction(txn_id: str, p: Principal = Depends(require_role("viewer"))) -> dict:
        txns = list(getattr(investigation, "transactions", None) or [])
        decisions = dict(getattr(investigation, "decisions", None) or {})
        row = find_transaction(txns, decisions, txn_id, p.role)
        if row is None:
            raise HTTPException(404, "transaction not found")
        return row

    @app.get("/v1/geo/transactions")
    def geo_transactions(since: int | None = Query(None, ge=0, description="epoch ms"),
                               decision: Literal["APPROVE", "REVIEW", "DECLINE"] | None = None,
                               limit: int = Query(1000, ge=1, le=5000),
                               _: Principal = Depends(require_role("viewer"))) -> dict:
        txns = list(getattr(investigation, "transactions", None) or [])
        decisions = dict(getattr(investigation, "decisions", None) or {})
        return geo_feature_collection(txns, decisions, since, decision, limit)

    @app.get("/v1/geo/impossible-travel")
    def geo_impossible_travel(limit: int = Query(50, ge=1, le=500),
                                    _: Principal = Depends(require_role("viewer"))) -> list[dict]:
        return impossible_travel(list(getattr(investigation, "transactions", None) or []), limit)

    @app.get("/v1/graph/rings")
    # CPU work: a plain def runs in FastAPI's thread pool instead of blocking the event loop
    def graph_rings(min_size: int = Query(3, ge=2, le=100), limit: int = Query(20, ge=1, le=100),
                          _: Principal = Depends(require_role("viewer"))) -> dict:
        txns = list(getattr(investigation, "transactions", None) or [])
        decisions = dict(getattr(investigation, "decisions", None) or {})
        return mule_rings(txns, decisions, min_size, limit)

    @app.post("/v1/cases/{case_id}/assign")
    async def assign(case_id: str, p: Principal = Depends(require_role("analyst"))) -> dict:
        c = await repo.get(case_id)
        if c is None:
            raise HTTPException(404, "case not found")
        if c.status not in OPEN_STATUSES:
            raise HTTPException(409, "case already resolved")
        c.assigned_to, c.status = p.username, "IN_REVIEW"
        await repo.save(c)
        await repo.audit(p.username, "CASE_ASSIGNED", "case", case_id, {})
        return asdict(c)

    @app.post("/v1/cases/{case_id}/label")
    async def label(case_id: str, req: LabelRequest, p: Principal = Depends(require_role("analyst"))) -> dict:
        c = await repo.get(case_id)
        if c is None:
            raise HTTPException(404, "case not found")
        if c.status not in OPEN_STATUSES:
            raise HTTPException(409, "case already resolved")
        now = int(time.time() * 1000)
        lab = AnalystLabel(txn_id=c.txn_id, case_id=c.case_id, analyst_id=p.username, labelled_at=now,
                           is_fraud=req.is_fraud, fraud_type=req.fraud_type, notes=req.notes)
        prod().produce(TOPIC_LABELS, c.txn_id, lab.model_dump(mode="json"))
        c.status = "CONFIRMED_FRAUD" if req.is_fraud else "FALSE_POSITIVE"
        c.resolved_at, c.notes = now, req.notes
        await repo.save(c)
        await repo.audit(p.username, "CASE_LABELLED", "case", case_id, {"is_fraud": req.is_fraud,
                                                                   "fraud_type": req.fraud_type})
        return asdict(c)

    @app.get("/v1/audit")
    async def audit(limit: int = 100, entity_id: str | None = Query(None, min_length=1, max_length=128),
                    _: Principal = Depends(require_role("admin"))) -> list[dict]:
        """Newest first. ``entity_id`` (e.g. a case id 'C-<txn_id>') keeps only that entity's entries."""
        return await repo.audit_entries(max(1, min(limit, 1000)), entity_id)

    return app



def _default_repo() -> CaseRepository | None:
    """CASE_BACKEND=db keeps cases in Postgres (they survive restarts); anything else = in memory."""
    if os.environ.get("CASE_BACKEND", "memory") != "db":
        return None
    from sqlalchemy.ext.asyncio import create_async_engine

    from services.case.repo_pg import PgCaseRepository
    return PgCaseRepository(create_async_engine(get_settings().postgres_dsn, pool_pre_ping=True))


app = create_app(repo=_default_repo(), consumer_enabled=os.environ.get("CASE_CONSUMER", "0") == "1")
