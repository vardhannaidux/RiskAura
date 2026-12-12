"""Postgres feature store: the fallback used when Redis is unreachable (T57).

Every processed transaction is recorded in ``feature_history`` (a narrow projection of ``transactions``
keyed by ``txn_id``), so features can be rebuilt from history without Redis. ``compute_features`` is the
same pure function the Redis path uses, so both give the same features on the same history.

Known differences from the Redis path (accepted for a degraded mode):
  * Redis TTLs are approximated by event-time windows (velocity and fan-in 24 h, device/payee sets 30 days);
    the profile (EWMA) is replayed over the payer's full history instead of expiring after 30 days.
  * Redis is not back-filled with transactions processed while it was down; after recovery its
    velocity and profile state covers only the period since recovery.
  * History is ordered by event time, Redis by arrival order; identical for in-order traffic.
"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import (
    BigInteger,
    Column,
    Double,
    Engine,
    Index,
    MetaData,
    String,
    Table,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.engine import Connection

from services.feature.features import (
    DAY_MS,
    PAYEES_TTL,
    WINDOWS,
    Profile,
    Snapshot,
    compute_features,
    next_profile,
    txn_hour,
)

log = logging.getLogger(__name__)

metadata = MetaData()
PAYEES_TTL_MS = PAYEES_TTL * 1000

feature_history = Table(
    "feature_history", metadata,
    Column("txn_id", String, primary_key=True),
    Column("payer_id", String, nullable=False),
    Column("payee_id", String, nullable=False),
    Column("device_id", String, nullable=False),
    Column("amount", Double, nullable=False),
    Column("event_ms", BigInteger, nullable=False),
    Column("lat", Double, nullable=False),
    Column("lon", Double, nullable=False),
)
Index("ix_fh_payer_time", feature_history.c.payer_id, feature_history.c.event_ms)
Index("ix_fh_payee_time", feature_history.c.payee_id, feature_history.c.event_ms)
Index("ix_fh_device_time", feature_history.c.device_id, feature_history.c.event_ms)

accounts = Table(
    "accounts", metadata,
    Column("account_id", String, primary_key=True),
    Column("created_ms", BigInteger, nullable=False),
)


def snapshot(conn: Connection, txn: dict[str, Any]) -> Snapshot:
    """Build the history snapshot for ``txn`` from ``feature_history``. Excludes ``txn`` itself."""
    ts = int(txn["event_time"])
    payer, payee, device, cur = txn["payer_id"], txn["payee_id"], txn["device_id"], txn["txn_id"]
    fh = feature_history
    not_self = fh.c.txn_id != cur

    vel = conn.execute(
        select(fh.c.event_ms, fh.c.amount).where(
            not_self, fh.c.payer_id == payer,
            fh.c.event_ms > ts - WINDOWS["24h"], fh.c.event_ms <= ts)).all()

    hist = conn.execute(
        select(fh.c.amount, fh.c.event_ms).where(
            not_self, fh.c.payer_id == payer, fh.c.event_ms <= ts).order_by(fh.c.event_ms)).all()
    prof: Profile | None = None
    for amount, event_ms in hist:
        prof = next_profile(prof, float(amount), txn_hour(int(event_ms)))

    device_rows = conn.execute(
        select(fh.c.payer_id).distinct().where(
            not_self, fh.c.device_id == device,
            fh.c.event_ms > ts - PAYEES_TTL_MS, fh.c.event_ms <= ts)).all()
    devacc = {r[0] for r in device_rows}

    last = conn.execute(
        select(fh.c.lat, fh.c.lon, fh.c.event_ms).where(
            not_self, fh.c.payer_id == payer, fh.c.event_ms <= ts)
        .order_by(fh.c.event_ms.desc()).limit(1)).first()

    known_payee = conn.execute(
        select(fh.c.txn_id).where(
            not_self, fh.c.payer_id == payer, fh.c.payee_id == payee,
            fh.c.event_ms > ts - PAYEES_TTL_MS, fh.c.event_ms <= ts).limit(1)).first()

    fanin = conn.execute(
        select(fh.c.payer_id).distinct().where(
            not_self, fh.c.payee_id == payee,
            fh.c.event_ms > ts - DAY_MS, fh.c.event_ms <= ts)).all()

    payee_c = _created(conn, payee)
    payer_c = _created(conn, payer)
    return Snapshot(
        vel=[(int(e), float(a)) for e, a in vel],
        prof=prof,
        known_dev=payer in devacc,
        dev_n=len(devacc),
        dev_has_payer=payer in devacc,
        last=(float(last[0]), float(last[1]), int(last[2])) if last else None,
        known_payee=known_payee is not None,
        payee_created=payee_c,
        payer_created=payer_c,
        fanin={r[0] for r in fanin},
    )


def _created(conn: Connection, account_id: str) -> int | None:
    row = conn.execute(select(accounts.c.created_ms).where(accounts.c.account_id == account_id)).first()
    return int(row[0]) if row else None


def record(conn: Connection, txn: dict[str, Any]) -> None:
    """Insert ``txn`` into the history once (re-delivered records are ignored)."""
    fh = feature_history
    if conn.execute(select(fh.c.txn_id).where(fh.c.txn_id == txn["txn_id"])).first() is not None:
        return
    conn.execute(insert(fh).values(
        txn_id=txn["txn_id"], payer_id=txn["payer_id"], payee_id=txn["payee_id"],
        device_id=txn["device_id"], amount=float(txn["amount"]), event_ms=int(txn["event_time"]),
        lat=float(txn["lat"]), lon=float(txn["lon"])))


class PgFeatureStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def create_schema(self) -> None:  # used by tests and by a fresh database without the Alembic migration
        metadata.create_all(self.engine)

    def register_accounts(self, rows: list[tuple[str, int]]) -> None:
        """rows: (account_id, created_at epoch ms). Upserts."""
        with self.engine.begin() as conn:
            for acc, created in rows:
                if conn.execute(select(accounts.c.account_id).where(accounts.c.account_id == acc)).first():
                    conn.execute(update(accounts).where(accounts.c.account_id == acc)
                                 .values(created_ms=int(created)))
                else:
                    conn.execute(insert(accounts).values(account_id=acc, created_ms=int(created)))

    def compute_and_record(self, txn: dict[str, Any]) -> dict[str, float]:
        """Features from history, then record the transaction, in one database transaction."""
        with self.engine.begin() as conn:
            feats = compute_features(txn, snapshot(conn, txn))
            record(conn, txn)
        return feats

    def record_history(self, txn: dict[str, Any]) -> None:
        with self.engine.begin() as conn:
            record(conn, txn)

    def count_history(self) -> int:
        with self.engine.connect() as conn:
            return int(conn.execute(select(func.count()).select_from(feature_history)).scalar_one())
