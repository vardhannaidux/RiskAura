"""Transactions read API (T59): a paginated, sortable, filterable view over the case service's live history.

Each row joins a raw transaction (``txn.raw``) with its decision (``txn.decision``) by txn_id. A transaction
whose decision has not arrived yet keeps the decision fields as null. Everything here is pure: the route in
``main.py`` passes in the live ``transactions`` list and ``decisions`` dict and the caller's role.

Sort: ``sort`` is one of event_time | amount | risk_score; ``order`` is asc | desc (default desc). Rows with
a null sort value (no decision yet, for risk_score) always come last.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from services.common.pii import mask_vpa

SORT_FIELDS = ("event_time", "amount", "risk_score")
DECISIONS = ("APPROVE", "REVIEW", "DECLINE")
MAX_PAGE_SIZE = 200
ADMIN_ROLES = {"admin"}


@dataclass(frozen=True)
class TxnQuery:
    page: int = 1
    page_size: int = 50
    sort: str = "event_time"
    order: str = "desc"
    decision: str | None = None
    min_score: float | None = None
    max_score: float | None = None
    payer_id: str | None = None
    payee_id: str | None = None
    q: str | None = None
    since: int | None = None
    until: int | None = None


def _num(v: Any) -> float | None:
    return None if v is None else float(v)


def _mask_if(row: dict[str, Any], masked: bool) -> dict[str, Any]:
    if masked:
        row["payer_vpa"] = mask_vpa(row["payer_vpa"])
        row["payee_vpa"] = mask_vpa(row["payee_vpa"])
    return row


def join_row(txn: Mapping[str, Any], decision: Mapping[str, Any] | None, masked: bool) -> dict[str, Any]:
    """One list row: the raw transaction with its decision (null decision fields when undecided)."""
    d: Mapping[str, Any] = decision or {}
    row: dict[str, Any] = {
        "txn_id": txn["txn_id"],
        "payer_id": txn["payer_id"],
        "payee_id": txn["payee_id"],
        "payer_vpa": txn.get("payer_vpa"),
        "payee_vpa": txn.get("payee_vpa"),
        "amount": float(txn["amount"]),
        "event_time": int(txn["event_time"]),
        "risk_score": _num(d.get("risk_score")),
        "decision": d.get("decision"),
        "reason_codes": list(d.get("reason_codes") or []),
        "latency_ms": _num(d.get("latency_ms")),
        "model_version": d.get("model_version"),
        "city": txn.get("city"),
        "lat": _num(txn.get("lat")),
        "lon": _num(txn.get("lon")),
        "channel": txn.get("channel"),
        "txn_type": txn.get("txn_type"),
        "degraded": bool(d.get("degraded", False)) if decision else None,
    }
    return _mask_if(row, masked)


def _matches(txn: Mapping[str, Any], d: Mapping[str, Any] | None, q: TxnQuery) -> bool:
    if q.since is not None and int(txn["event_time"]) < q.since:
        return False
    if q.until is not None and int(txn["event_time"]) > q.until:
        return False
    if q.payer_id is not None and txn["payer_id"] != q.payer_id:
        return False
    if q.payee_id is not None and txn["payee_id"] != q.payee_id:
        return False
    if q.q is not None:
        needle = q.q.lower()
        if not any(needle in str(txn[k]).lower() for k in ("txn_id", "payer_id", "payee_id")):
            return False
    if q.decision is not None and (d is None or d.get("decision") != q.decision):
        return False
    if q.min_score is not None or q.max_score is not None:
        if d is None or d.get("risk_score") is None:
            return False
        score = float(d["risk_score"])
        if q.min_score is not None and score < q.min_score:
            return False
        if q.max_score is not None and score > q.max_score:
            return False
    return True


def _sort_value(txn: Mapping[str, Any], d: Mapping[str, Any] | None, sort: str) -> float | None:
    if sort == "event_time":
        return float(txn["event_time"])
    if sort == "amount":
        return float(txn["amount"])
    return None if d is None or d.get("risk_score") is None else float(d["risk_score"])


def query_transactions(txns: Sequence[Mapping[str, Any]], decisions: Mapping[str, Mapping[str, Any]],
                       q: TxnQuery, role: str) -> dict[str, Any]:
    """Filter, sort and paginate. Returns ``{items, total, page, page_size}``."""
    if q.sort not in SORT_FIELDS:
        raise ValueError(f"unknown sort {q.sort!r}")
    masked = role not in ADMIN_ROLES
    matched = [(t, decisions.get(t["txn_id"])) for t in txns]
    matched = [(t, d) for t, d in matched if _matches(t, d, q)]

    reverse = q.order != "asc"
    with_value = [(t, d) for t, d in matched if _sort_value(t, d, q.sort) is not None]
    without = [(t, d) for t, d in matched if _sort_value(t, d, q.sort) is None]
    with_value.sort(key=lambda td: (_sort_value(td[0], td[1], q.sort), td[0]["txn_id"]), reverse=reverse)
    ordered = with_value + sorted(without, key=lambda td: td[0]["txn_id"])

    start = (q.page - 1) * q.page_size
    page_rows = ordered[start:start + q.page_size]
    return {"items": [join_row(t, d, masked) for t, d in page_rows], "total": len(ordered),
            "page": q.page, "page_size": q.page_size}


def find_transaction(txns: Sequence[Mapping[str, Any]], decisions: Mapping[str, Mapping[str, Any]],
                     txn_id: str, role: str) -> dict[str, Any] | None:
    """Detail row: the list row plus layer_scores and rules_fired of its decision."""
    for t in reversed(txns):
        if t["txn_id"] == txn_id:
            d = decisions.get(txn_id)
            row = join_row(t, d, role not in ADMIN_ROLES)
            row["layer_scores"] = {str(k): float(v) for k, v in ((d or {}).get("layer_scores") or {}).items()
                                   if isinstance(v, (int, float))}
            row["rules_fired"] = list((d or {}).get("rules_fired") or [])
            return row
    return None
