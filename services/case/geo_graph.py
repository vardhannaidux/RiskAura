"""Geo and mule-ring read APIs (T60), pure over the case service's live history.

* ``geo_feature_collection``: recent transactions as a GeoJSON FeatureCollection (Point = [lon, lat]).
* ``impossible_travel``: consecutive transactions of one payer whose implied speed exceeds 900 km/h.
* ``mule_rings``: communities of accounts linked by flagged money flows (REVIEW/DECLINE) and by shared devices,
  found with deterministic label propagation (no randomness: same history gives the same rings).

Everything is plain Python so the case service needs no graph library.
"""
from __future__ import annotations

import itertools
import math
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

EARTH_RADIUS_KM = 6371.0088
MAX_KMH = 900.0
MIN_HOURS = 1.0 / 3600.0          # a 1 s floor on the time gap: same-timestamp moves give a finite speed
FLAGGED = ("REVIEW", "DECLINE")
MAX_DEVICE_FANOUT = 25            # a device shared by more accounts than this links no pairs (noise, cost)
LP_ROUNDS = 30
PAGERANK_ITERS = 30
PAGERANK_DAMPING = 0.85
TOP_CENTRAL = 5


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def _has_geo(t: Mapping[str, Any]) -> bool:
    return t.get("lat") is not None and t.get("lon") is not None


def geo_feature_collection(txns: Sequence[Mapping[str, Any]], decisions: Mapping[str, Mapping[str, Any]],
                           since: int | None, decision: str | None, limit: int) -> dict[str, Any]:
    """Newest first. Undecided transactions keep null decision and risk_score."""
    rows = []
    for t in reversed(txns):
        if not _has_geo(t) or (since is not None and int(t["event_time"]) < since):
            continue
        d = decisions.get(t["txn_id"])
        dec = d.get("decision") if d else None
        if decision is not None and dec != decision:
            continue
        rows.append({"type": "Feature",
                     "geometry": {"type": "Point", "coordinates": [float(t["lon"]), float(t["lat"])]},
                     "properties": {"txn_id": t["txn_id"], "decision": dec,
                                    "risk_score": None if not d or d.get("risk_score") is None
                                    else float(d["risk_score"]),
                                    "amount": float(t["amount"]), "city": t.get("city")}})
        if len(rows) >= limit:
            break
    return {"type": "FeatureCollection", "features": rows}


def _point(t: Mapping[str, Any]) -> dict[str, Any]:
    return {"txn_id": t["txn_id"], "city": t.get("city"), "lat": float(t["lat"]), "lon": float(t["lon"]),
            "event_time": int(t["event_time"])}


def impossible_travel(txns: Sequence[Mapping[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Consecutive transactions of the same payer (by event time) faster than 900 km/h, fastest first."""
    by_payer: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for t in txns:
        if _has_geo(t):
            by_payer[t["payer_id"]].append(t)
    hits: list[dict[str, Any]] = []
    for payer in sorted(by_payer):
        seq = sorted(by_payer[payer], key=lambda t: (int(t["event_time"]), t["txn_id"]))
        for a, b in itertools.pairwise(seq):
            km = haversine_km(float(a["lat"]), float(a["lon"]), float(b["lat"]), float(b["lon"]))
            hours = max((int(b["event_time"]) - int(a["event_time"])) / 3_600_000.0, MIN_HOURS)
            kmh = km / hours
            if kmh > MAX_KMH:
                hits.append({"payer_id": payer, "from": _point(a), "to": _point(b),
                             "km": round(km, 1), "kmh": round(kmh, 1)})
    hits.sort(key=lambda h: (-h["kmh"], h["payer_id"], h["from"]["txn_id"]))
    return hits[:limit]


def _label_propagation(nodes: list[str], weights: Mapping[tuple[str, str], float]) -> dict[str, str]:
    """Deterministic asynchronous label propagation: nodes in sorted order, ties go to the smallest label."""
    adj: dict[str, dict[str, float]] = defaultdict(dict)
    for (a, b), w in weights.items():
        adj[a][b] = adj[a].get(b, 0.0) + w
        adj[b][a] = adj[b].get(a, 0.0) + w
    label = {n: n for n in nodes}
    for _ in range(LP_ROUNDS):
        changed = False
        for n in nodes:
            if not adj[n]:
                continue
            votes: Counter[str] = Counter()
            for m, w in adj[n].items():
                votes[label[m]] += w
            best_w = max(votes.values())
            best = min(lbl for lbl, w in votes.items() if w == best_w)
            if best != label[n]:
                label[n] = best
                changed = True
        if not changed:
            break
    return label


def _pagerank(members: list[str], edges: list[tuple[str, str, float]]) -> dict[str, float]:
    out_w: dict[str, float] = defaultdict(float)
    nbrs: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for a, b, w in edges:
        nbrs[a].append((b, w))
        nbrs[b].append((a, w))
        out_w[a] += w
        out_w[b] += w
    n = len(members)
    rank = {m: 1.0 / n for m in members}
    for _ in range(PAGERANK_ITERS):
        nxt = {m: (1.0 - PAGERANK_DAMPING) / n for m in members}
        for m in members:
            if out_w[m] == 0:
                continue
            share = PAGERANK_DAMPING * rank[m] / out_w[m]
            for other, w in nbrs[m]:
                nxt[other] += share * w
        rank = nxt
    total = sum(rank.values()) or 1.0
    return {m: rank[m] / total for m in members}


def mule_rings(txns: Sequence[Mapping[str, Any]], decisions: Mapping[str, Mapping[str, Any]],
               min_size: int, limit: int) -> dict[str, Any]:
    """Rings: communities of accounts joined by flagged money flows and shared devices.

    Flagged = REVIEW or DECLINE. Money edges come from flagged transactions only and keep their direction
    (payer -> payee); shared-device edges link accounts that used the same device on a flagged transaction.
    Rings are sorted by total INR moved. Linear in the history: edges are grouped by community in one pass,
    and the per-ring extras (PageRank, flagged share) are computed only for the rings returned.
    """
    flagged = [t for t in txns if (decisions.get(t["txn_id"]) or {}).get("decision") in FLAGGED]
    money: dict[tuple[str, str], dict[str, float]] = {}
    devices: dict[str, set[str]] = defaultdict(set)
    for t in flagged:
        a, b = t["payer_id"], t["payee_id"]
        if a == b:
            continue
        e = money.setdefault((a, b), {"amount": 0.0, "count": 0})
        e["amount"] += float(t["amount"])
        e["count"] += 1
        if t.get("device_id"):
            devices[t["device_id"]].update((a, b))
    shared: dict[tuple[str, str], int] = defaultdict(int)
    for accounts in devices.values():
        if 2 <= len(accounts) <= MAX_DEVICE_FANOUT:
            members = sorted(accounts)
            for i, a in enumerate(members):
                for b in members[i + 1:]:
                    shared[(a, b)] += 1

    nodes = sorted({n for pair in list(money) + list(shared) for n in pair})
    weights: dict[tuple[str, str], float] = {}
    for (a, b), v in money.items():          # community detection treats links as undirected
        k = (min(a, b), max(a, b))
        weights[k] = weights.get(k, 0.0) + float(v["count"])
    for k, c in shared.items():
        weights[k] = weights.get(k, 0.0) + float(c)
    label = _label_propagation(nodes, weights)

    groups: dict[str, list[str]] = defaultdict(list)
    for n in nodes:
        groups[label[n]].append(n)
    big = {lbl for lbl, m in groups.items() if len(m) >= min_size}

    # one pass: every edge goes to its community (both ends share a label, else it links two rings)
    edges_by: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for (a, b), e in sorted(money.items()):
        if label[a] == label[b] and label[a] in big:
            edges_by[label[a]].append({"source": a, "target": b, "kind": "money", "amount": round(e["amount"], 2),
                                       "count": int(e["count"])})
    for (a, b), c in sorted(shared.items()):
        if label[a] == label[b] and label[a] in big:
            edges_by[label[a]].append({"source": a, "target": b, "kind": "shared_device", "amount": 0.0, "count": int(c)})

    ranked = sorted(big, key=lambda lbl: (-sum(e["amount"] for e in edges_by[lbl] if e["kind"] == "money"),
                                           -len(groups[lbl]), min(groups[lbl])))
    chosen = ranked[:limit]
    wanted = {m for lbl in chosen for m in groups[lbl]}
    touching: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for t in txns:                                 # only the accounts of the returned rings
        if t["payer_id"] in wanted:
            touching[t["payer_id"]].append(t)
        if t["payee_id"] in wanted and t["payee_id"] != t["payer_id"]:
            touching[t["payee_id"]].append(t)

    rings: list[dict[str, Any]] = []
    for lbl in chosen:
        members = sorted(groups[lbl])
        ring_edges = edges_by[lbl]
        seen_txn = {t["txn_id"] for m in members for t in touching.get(m, [])}
        flagged_here = sum(1 for tid in seen_txn if (decisions.get(tid) or {}).get("decision") in FLAGGED)
        pr_edges = [(e["source"], e["target"], float(e["count"])) for e in ring_edges]
        pr = _pagerank(members, pr_edges)
        degree: Counter[str] = Counter()
        for a, b, _ in pr_edges:
            degree[a] += 1
            degree[b] += 1
        central = sorted(members, key=lambda m: (-pr[m], m))[:TOP_CENTRAL]
        rings.append({
            "id": f"ring-{members[0]}",
            "size": len(members),
            "members": members,
            "edges": ring_edges,
            "total_inr": round(sum(e["amount"] for e in ring_edges if e["kind"] == "money"), 2),
            "flagged_share": round(flagged_here / len(seen_txn), 4) if seen_txn else 0.0,
            "central": [{"account_id": m, "degree": int(degree[m]), "pagerank": round(pr[m], 6)} for m in central],
        })
    return {"rings": rings, "count": len(big), "flagged_transactions": len(flagged)}
