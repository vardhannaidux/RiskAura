"""Append-only audit log shared by the scoring, ML and case services (T44).

One table, ``audit_log`` (same shape as the case service's table in ``db/init/001_schema.sql``):
  * scoring writes ``decision_batch`` in the same transaction as the decisions it describes
    (see ``services/scoring/ledger.py``);
  * scoring records ``rules_loaded`` when the rule set changes at start-up;
  * the registry records ``model_promoted`` and ``model_rollback`` (``ml/registry_mlflow.py``).

Append-only is enforced twice: the database refuses UPDATE, DELETE and TRUNCATE (a trigger on
PostgreSQL, the migration ``0003_audit_log`` for SQLite too), and this module exposes no update or
delete path (``AuditLog.update`` / ``AuditLog.delete`` raise ``AuditImmutableError``).
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection, Engine

_JSON = sa.JSON().with_variant(JSONB(), "postgresql")
metadata = sa.MetaData()
audit_log = sa.Table(
    "audit_log", metadata,
    sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
    sa.Column("at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("actor", sa.Text, nullable=False),
    sa.Column("action", sa.Text, nullable=False),
    sa.Column("entity_type", sa.Text, nullable=False),
    sa.Column("entity_id", sa.Text, nullable=False),
    sa.Column("details", _JSON, nullable=False),
)

SQLITE_TRIGGERS = [
    ("CREATE TRIGGER IF NOT EXISTS trg_audit_no_update BEFORE UPDATE ON audit_log "
     "BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END"),
    ("CREATE TRIGGER IF NOT EXISTS trg_audit_no_delete BEFORE DELETE ON audit_log "
     "BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END"),
]


class AuditImmutableError(RuntimeError):
    """The audit log is append-only."""


def append(conn: Connection, actor: str, action: str, entity_type: str, entity_id: str,
           details: dict[str, Any] | None = None, at: datetime | None = None) -> None:
    """Insert one entry on an open connection, so it joins that connection's transaction."""
    conn.execute(sa.insert(audit_log).values(
        at=at or datetime.now(UTC), actor=actor, action=action, entity_type=entity_type,
        entity_id=str(entity_id), details=details or {}))


class AuditLog:
    def __init__(self, engine: Engine):
        self.engine = engine

    def record(self, actor: str, action: str, entity_type: str, entity_id: str,
               details: dict[str, Any] | None = None) -> None:
        with self.engine.begin() as conn:
            append(conn, actor, action, entity_type, entity_id, details)

    def entries(self, limit: int = 50, action: str | None = None) -> list[dict[str, Any]]:
        stmt = sa.select(audit_log).order_by(audit_log.c.id.desc()).limit(limit)
        if action is not None:
            stmt = stmt.where(audit_log.c.action == action)
        with self.engine.connect() as conn:
            return [dict(r._mapping) for r in conn.execute(stmt)]

    def update(self, *args: Any, **kwargs: Any) -> None:
        raise AuditImmutableError("audit_log is append-only")

    def delete(self, *args: Any, **kwargs: Any) -> None:
        raise AuditImmutableError("audit_log is append-only")

    def create_all(self) -> None:
        """Dev/test bootstrap: table plus SQLite triggers. Production uses Alembic and the init SQL."""
        metadata.create_all(self.engine, tables=[audit_log])
        if self.engine.dialect.name == "sqlite":
            with self.engine.begin() as conn:
                for ddl in SQLITE_TRIGGERS:
                    conn.exec_driver_sql(ddl)

