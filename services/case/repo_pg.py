"""Postgres case repository (SQLAlchemy 2.x async Core) over db/init/001_schema.sql.

Tables used: ``decisions`` (written by ``record_decision``), ``cases``, ``audit_log`` (insert-only).
``cases`` has no payer/score columns, so reads join ``decisions``. ``labels`` is written by the
label consumer, not here. The same code runs on aiosqlite in tests (types degrade via ``with_variant``).
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Double,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    insert,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from services.case.main import Case

metadata = MetaData()
_JSON = JSON().with_variant(JSONB(), "postgresql")
_TEXT_ARRAY = JSON().with_variant(ARRAY(String), "postgresql")

decisions = Table(
    "decisions", metadata,
    Column("txn_id", String, primary_key=True),
    Column("payer_id", String, nullable=False),
    Column("decided_at", DateTime(timezone=True), nullable=False),
    Column("decision", String, nullable=False),
    Column("risk_score", Double, nullable=False),
    Column("layer_scores", _JSON, nullable=False),
    Column("reason_codes", _TEXT_ARRAY, nullable=False),
    Column("rules_fired", _TEXT_ARRAY, nullable=False),
    Column("model_version", String, nullable=False),
    Column("challenger_score", Double),
    Column("degraded", Boolean, nullable=False),
    Column("latency_ms", Double, nullable=False),
)

cases = Table(
    "cases", metadata,
    Column("case_id", String, primary_key=True),
    Column("txn_id", String, ForeignKey("decisions.txn_id"), nullable=False),
    Column("status", String, nullable=False),
    Column("priority", Double, nullable=False),
    Column("assigned_to", String),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("resolved_at", DateTime(timezone=True)),
    Column("notes", Text),
)

audit_log = Table(
    "audit_log", metadata,
    Column("id", BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True),
    Column("at", DateTime(timezone=True), nullable=False),
    Column("actor", String, nullable=False),
    Column("action", String, nullable=False),
    Column("entity_type", String, nullable=False),
    Column("entity_id", String, nullable=False),
    Column("details", _JSON, nullable=False),
)


def _dt(ms: int | None) -> datetime | None:
    return None if ms is None else datetime.fromtimestamp(ms / 1000, tz=UTC)


def _ms(dt: datetime | None) -> int | None:
    if dt is None:
        return None
    if dt.tzinfo is None:  # SQLite returns naive datetimes; they were written as UTC
        dt = dt.replace(tzinfo=UTC)
    return int(dt.timestamp() * 1000)


class PgCaseRepository:
    def __init__(self, engine: AsyncEngine):
        self._engine = engine

    async def create_schema(self) -> None:
        """For tests and local bootstrap only; production schema comes from db/init."""
        async with self._engine.begin() as conn:
            await conn.run_sync(metadata.create_all)

    async def record_decision(self, decision: dict[str, Any]) -> None:
        row = {
            "txn_id": decision["txn_id"], "payer_id": decision["payer_id"],
            "decided_at": _dt(int(decision["decided_at"])), "decision": decision["decision"],
            "risk_score": float(decision["risk_score"]), "layer_scores": decision.get("layer_scores", {}),
            "reason_codes": list(decision.get("reason_codes", [])),
            "rules_fired": list(decision.get("rules_fired", [])),
            "model_version": decision["model_version"], "challenger_score": decision.get("challenger_score"),
            "degraded": bool(decision.get("degraded", False)), "latency_ms": float(decision["latency_ms"]),
        }
        async with self._engine.begin() as conn:
            try:
                await conn.execute(insert(decisions).values(**row))
            except IntegrityError:
                pass  # already recorded (at-least-once delivery)

    async def add(self, case: Case) -> bool:
        async with self._engine.begin() as conn:
            try:
                await conn.execute(insert(cases).values(**_case_row(case)))
            except IntegrityError:
                return False
        return True

    async def get(self, case_id: str) -> Case | None:
        stmt = _joined().where(cases.c.case_id == case_id)
        async with self._engine.connect() as conn:
            row = (await conn.execute(stmt)).first()
        return _to_case(row) if row is not None else None

    async def list(self, status: str | None, limit: int) -> list[Case]:
        stmt = _joined().order_by(cases.c.priority.desc(), cases.c.created_at.asc()).limit(limit)
        if status is not None:
            stmt = stmt.where(cases.c.status == status)
        async with self._engine.connect() as conn:
            rows = (await conn.execute(stmt)).all()
        return [_to_case(r) for r in rows]

    async def save(self, case: Case) -> None:
        values = {k: v for k, v in _case_row(case).items() if k != "case_id"}
        async with self._engine.begin() as conn:
            await conn.execute(update(cases).where(cases.c.case_id == case.case_id).values(**values))

    async def audit(self, actor: str, action: str, entity_type: str, entity_id: str,
                    details: dict[str, Any]) -> None:
        # Insert only. The database trigger in db/init rejects UPDATE and DELETE.
        async with self._engine.begin() as conn:
            await conn.execute(insert(audit_log).values(
                at=datetime.now(UTC), actor=actor, action=action, entity_type=entity_type,
                entity_id=entity_id, details=details))

    async def audit_entries(self, limit: int, entity_id: str | None = None) -> list[dict[str, Any]]:
        stmt = select(audit_log).order_by(audit_log.c.id.desc()).limit(limit)
        if entity_id is not None:
            stmt = stmt.where(audit_log.c.entity_id == entity_id)
        async with self._engine.connect() as conn:
            rows = (await conn.execute(stmt)).mappings().all()
        return [{"id": r["id"], "at": _ms(r["at"]), "actor": r["actor"], "action": r["action"],
                 "entity_type": r["entity_type"], "entity_id": r["entity_id"], "details": r["details"]}
                for r in rows]


def _case_row(c: Case) -> dict[str, Any]:
    return {"case_id": c.case_id, "txn_id": c.txn_id, "status": c.status, "priority": c.priority,
            "assigned_to": c.assigned_to, "created_at": _dt(c.created_at), "resolved_at": _dt(c.resolved_at),
            "notes": c.notes}


def _joined():
    return (select(cases, decisions.c.payer_id, decisions.c.risk_score, decisions.c.decision,
                   decisions.c.reason_codes)
            .join(decisions, decisions.c.txn_id == cases.c.txn_id))


def _to_case(r: Any) -> Case:
    m = r._mapping
    return Case(case_id=m["case_id"], txn_id=m["txn_id"], payer_id=m["payer_id"], risk_score=m["risk_score"],
                decision=m["decision"], reason_codes=list(m["reason_codes"] or []), priority=m["priority"],
                status=m["status"], assigned_to=m["assigned_to"], created_at=_ms(m["created_at"]) or 0,
                resolved_at=_ms(m["resolved_at"]), notes=m["notes"])
