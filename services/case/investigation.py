"""Investigation view for one account (feature 31, T49).

``GET /v1/accounts/{id}`` returns, for one account:
  * ``timeline``       its transactions, newest first (direction, counterparty, amount, decision);
  * ``devices``        the devices it used, and the other accounts seen on each;
  * ``linked_accounts`` the account subgraph within two hops, where an edge is either money moved
                        between two accounts or a shared device;
  * ``reason_codes``   the reason codes (SHAP-driven and rule-driven) of its latest decision.
Non-admin roles get PII masked: VPAs, IP addresses and device ids.

The builder is pure over rows from an ``InvestigationSource``; the in-memory source is for tests and
the SQL source reads the ``transactions`` and ``decisions`` tables (db/init/001_schema.sql).
"""
from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, Protocol

import sqlalchemy as sa
from sqlalchemy.engine import Engine

from services.common.pii import mask_identifier, mask_ip, mask_vpa

MAX_HOPS = 2
HOP_ACCOUNT_LIMIT = 50          # accounts expanded per hop: keeps the query bounded
ROW_LIMIT = 2000                # transactions read per query
TIMELINE_LIMIT = 100
ADMIN_ROLES = {"admin"}


class InvestigationSource(Protocol):
    async def transactions_touching(self, accounts: set[str], devices: set[str],
                                    limit: int) -> list[dict[str, Any]]: ...
    async def decisions_for(self, txn_ids: Iterable[str]) -> dict[str, dict[str, Any]]: ...


@dataclass
class InMemoryInvestigationSource:
    transactions: list[dict[str, Any]] = field(default_factory=list)
    decisions: dict[str, dict[str, Any]] = field(default_factory=dict)

    async def transactions_touching(self, accounts: set[str], devices: set[str], limit: int) -> list[dict[str, Any]]:
        rows = [t for t in self.transactions
                if t["payer_id"] in accounts or t["payee_id"] in accounts or t.get("device_id") in devices]
        return sorted(rows, key=lambda t: t["event_time"], reverse=True)[:limit]

    async def decisions_for(self, txn_ids: Iterable[str]) -> dict[str, dict[str, Any]]:
        wanted = set(txn_ids)
        return {k: v for k, v in self.decisions.items() if k in wanted}


class SqlInvestigationSource:
    """Reads ``transactions`` and ``decisions``. The sync engine runs in a worker thread."""

    def __init__(self, engine: Engine):
        self.engine = engine
        md = sa.MetaData()
        self.tx = sa.Table("transactions", md,
                           sa.Column("txn_id", sa.Text), sa.Column("event_time", sa.DateTime(timezone=True)),
                           sa.Column("payer_id", sa.Text), sa.Column("payee_id", sa.Text),
                           sa.Column("payee_type", sa.Text), sa.Column("amount", sa.Numeric(14, 2)),
                           sa.Column("txn_type", sa.Text), sa.Column("channel", sa.Text),
                           sa.Column("device_id", sa.Text), sa.Column("city", sa.Text))
        self.dec = sa.Table("decisions", md,
                            sa.Column("txn_id", sa.Text), sa.Column("decided_at", sa.DateTime(timezone=True)),
                            sa.Column("decision", sa.Text), sa.Column("risk_score", sa.Float),
                            sa.Column("reason_codes", sa.JSON), sa.Column("payer_id", sa.Text))

    def _touching(self, accounts: set[str], devices: set[str], limit: int) -> list[dict[str, Any]]:
        conds = []
        if accounts:
            conds += [self.tx.c.payer_id.in_(accounts), self.tx.c.payee_id.in_(accounts)]
        if devices:
            conds.append(self.tx.c.device_id.in_(devices))
        if not conds:
            return []
        stmt = sa.select(self.tx).where(sa.or_(*conds)).order_by(self.tx.c.event_time.desc()).limit(limit)
        with self.engine.connect() as conn:
            return [{**dict(r._mapping), "event_time": int(r._mapping["event_time"].timestamp() * 1000),
                     "amount": float(r._mapping["amount"])} for r in conn.execute(stmt)]

    def _decisions(self, ids: list[str]) -> dict[str, dict[str, Any]]:
        if not ids:
            return {}
        stmt = sa.select(self.dec).where(self.dec.c.txn_id.in_(ids))
        with self.engine.connect() as conn:
            return {r._mapping["txn_id"]: {**dict(r._mapping),
                                           "decided_at": int(r._mapping["decided_at"].timestamp() * 1000)}
                    for r in conn.execute(stmt)}

    async def transactions_touching(self, accounts: set[str], devices: set[str], limit: int) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._touching, set(accounts), set(devices), limit)

    async def decisions_for(self, txn_ids: Iterable[str]) -> dict[str, dict[str, Any]]:
        return await asyncio.to_thread(self._decisions, list(txn_ids))


def _mask_row(t: dict[str, Any]) -> dict[str, Any]:
    out = dict(t)
    for k in ("payer_vpa", "payee_vpa", "counterparty"):
        if out.get(k) and "@" in str(out[k]):
            out[k] = mask_vpa(out[k])
    if out.get("ip_address"):
        out["ip_address"] = mask_ip(out["ip_address"])
    if out.get("device_id"):
        out["device_id"] = mask_identifier(out["device_id"])
    return out


async def build_investigation(account_id: str, source: InvestigationSource, role: str,
                              timeline_limit: int = TIMELINE_LIMIT) -> dict[str, Any]:
    """Expand the account neighbourhood breadth-first, one hop at a time (money links, then shared devices)."""
    masked = role not in ADMIN_ROLES
    rows: dict[str, dict[str, Any]] = {}          # every transaction seen, by txn_id
    hops: dict[str, int] = {account_id: 0}        # visited accounts and the hop they were reached on
    frontier = {account_id}
    for depth in range(1, MAX_HOPS + 1):
        # money neighbours of the frontier, and the devices the frontier used
        money = await source.transactions_touching(frontier, set(), ROW_LIMIT)
        device_users: dict[str, set[str]] = defaultdict(set)
        for t in money:
            rows[t["txn_id"]] = t
            if t["payer_id"] in frontier and t.get("device_id"):
                device_users[t["device_id"]].add(t["payer_id"])
        # accounts sharing those devices (one hop through a device node)
        shared = await source.transactions_touching(set(), set(device_users), ROW_LIMIT) if device_users else []
        for t in shared:
            rows[t["txn_id"]] = t
        found: set[str] = set()
        for t in money:
            for end in (t["payer_id"], t["payee_id"]):
                if end not in hops:
                    found.add(end)
        for t in shared:
            if t["payer_id"] not in hops:
                found.add(t["payer_id"])
        for acc in found:
            hops[acc] = depth
        if depth == MAX_HOPS or not found:
            break
        frontier = set(sorted(found)[:HOP_ACCOUNT_LIMIT])

    visited = set(hops)
    edges = _edges(rows.values(), visited)
    timeline_rows = sorted((t for t in rows.values() if account_id in (t["payer_id"], t["payee_id"])),
                           key=lambda t: t["event_time"], reverse=True)
    decisions = await source.decisions_for([t["txn_id"] for t in timeline_rows[:timeline_limit]])
    timeline = []
    for t in timeline_rows[:timeline_limit]:
        out_going = t["payer_id"] == account_id
        item: dict[str, Any] = {
            "txn_id": t["txn_id"], "at": t["event_time"], "direction": "out" if out_going else "in",
            "counterparty": t["payee_id"] if out_going else t["payer_id"], "amount": float(t["amount"]),
            "channel": t.get("channel"), "txn_type": t.get("txn_type"), "device_id": t.get("device_id"),
        }
        d = decisions.get(t["txn_id"])
        if d:
            item.update(decision=d["decision"], risk_score=float(d["risk_score"]))
        timeline.append(_mask_row(item) if masked else item)

    reason = None
    for t in timeline_rows[:timeline_limit]:
        d = decisions.get(t["txn_id"])
        if d:
            layers = d.get("layer_scores") or {}
            reason = {"txn_id": d["txn_id"], "decided_at": d["decided_at"], "decision": d["decision"],
                      "risk_score": float(d["risk_score"]), "codes": list(d.get("reason_codes") or []),
                      # per-layer scores of that decision (for the breakdown bars); no per-feature SHAP is stored
                      "layer_scores": {str(k): float(v) for k, v in layers.items() if isinstance(v, (int, float))}}
            break

    return {
        "account_id": account_id, "role": role, "masked": masked,
        "timeline": timeline,
        "devices": _devices(rows.values(), account_id, masked),
        "linked_accounts": {
            "max_hops": MAX_HOPS,
            "nodes": [{"account_id": a, "hops": h} for a, h in sorted(hops.items(), key=lambda x: (x[1], x[0]))],
            "edges": edges,
        },
        "reason_codes": reason,
        "truncated": len(timeline_rows) > timeline_limit,
    }


def _edges(rows: Iterable[dict[str, Any]], visited: set[str]) -> list[dict[str, Any]]:
    """Money edges and shared-device edges, restricted to the visited accounts."""
    money: dict[tuple[str, str], dict[str, Any]] = {}
    by_device: dict[str, set[str]] = defaultdict(set)
    for t in rows:
        a, b = t["payer_id"], t["payee_id"]
        if a in visited and b in visited and a != b:
            key = (min(a, b), max(a, b))
            e = money.setdefault(key, {"source": key[0], "target": key[1], "kind": "money", "count": 0,
                                       "amount": 0.0})
            e["count"] += 1
            e["amount"] = round(e["amount"] + float(t["amount"]), 2)
        if t.get("device_id") and a in visited:
            by_device[t["device_id"]].add(a)
    shared: dict[tuple[str, str], dict[str, Any]] = {}
    for device, accounts in sorted(by_device.items()):
        members = sorted(accounts)
        for i, a in enumerate(members):
            for b in members[i + 1:]:
                e = shared.setdefault((a, b), {"source": a, "target": b, "kind": "shared_device", "count": 0,
                                               "amount": 0.0, "devices": []})
                e["devices"].append(device)
                e["count"] = len(e["devices"])
    return [money[k] for k in sorted(money)] + [shared[k] for k in sorted(shared)]


def _devices(rows: Iterable[dict[str, Any]], account_id: str, masked: bool) -> list[dict[str, Any]]:
    seen_on: dict[str, set[str]] = defaultdict(set)
    for t in rows:
        if t.get("device_id"):
            seen_on[t["device_id"]].add(t["payer_id"])
    out = []
    for device in sorted(seen_on):
        accounts = seen_on[device]
        if account_id not in accounts:
            continue
        item = {"device_id": device, "accounts_seen": len(accounts),
                "other_accounts": sorted(a for a in accounts if a != account_id)}
        if masked:
            item["device_id"] = mask_identifier(device)
        out.append(item)
    return out
