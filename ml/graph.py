"""Graph features for mule detection (networkx; Louvain from networkx.community).

Graph = directed money-flow edges payer -> payee (weight = total amount, count) over a time window,
plus device nodes ``dev:<id>`` linked to the payers that used them (kind="device").
"""
from __future__ import annotations

from collections import deque

import networkx as nx
import numpy as np
import pandas as pd

UNREACHABLE = 99.0
GRAPH_FEATURES = ["pagerank", "in_degree", "out_degree", "in_amount", "out_amount", "flow_through",
                  "dist_to_known_mule", "community_size", "community_mule_frac", "shared_device_accounts"]


def build_graph(txns: pd.DataFrame, start: pd.Timestamp | None = None, end: pd.Timestamp | None = None,
                ) -> nx.DiGraph:
    """Money-flow graph for ``start <= event_time < end`` (either bound optional)."""
    t = pd.to_datetime(txns["event_time"])
    mask = np.ones(len(txns), dtype=bool)
    if start is not None:
        mask &= (t >= start).to_numpy()
    if end is not None:
        mask &= (t < end).to_numpy()
    df = txns[mask]
    g = nx.DiGraph()
    flows = df.groupby(["payer_id", "payee_id"]).agg(amount=("amount", "sum"), n=("amount", "size"))
    for (a, b), r in flows.iterrows():
        g.add_edge(a, b, weight=float(r["amount"]), count=int(r["n"]), kind="money")
    for dev, payer in df[["device_id", "payer_id"]].drop_duplicates().itertuples(index=False):
        g.add_node(f"dev:{dev}", kind="device")
        g.add_edge(payer, f"dev:{dev}", weight=0.0, count=1, kind="device")
    return g


def _money_nodes(g: nx.DiGraph) -> list:
    return [n for n, d in g.nodes(data=True) if d.get("kind") != "device"]


def distance_to_known(g: nx.DiGraph, seeds: set[str], cap: int = 10) -> dict[str, float]:
    """Multi-source BFS hop distance over money edges (direction ignored)."""
    dist: dict[str, float] = {s: 0.0 for s in seeds if s in g}
    q = deque(dist)
    while q:
        u = q.popleft()
        if dist[u] >= cap:
            continue
        for v in set(g.successors(u)) | set(g.predecessors(u)):
            if g.nodes[v].get("kind") == "device" or v in dist:
                continue
            dist[v] = dist[u] + 1
            q.append(v)
    return dist


def louvain(g: nx.DiGraph, seed: int = 0) -> list[set]:
    ug = nx.Graph()
    for u, v, d in g.edges(data=True):
        if d.get("kind") == "money":
            w = d["weight"]
            ug.add_edge(u, v, weight=ug[u][v]["weight"] + w if ug.has_edge(u, v) else w)
    return [set(c) for c in nx.community.louvain_communities(ug, weight="weight", seed=seed)]


def account_features(g: nx.DiGraph, known_mules: set[str] | None = None, seed: int = 0) -> pd.DataFrame:
    """One row per account (non-device node), indexed by account id. ``known_mules`` seed the
    distance and community-mule-fraction features; a seed's own features exclude itself."""
    known = set(known_mules or ())
    money = g.subgraph(_money_nodes(g))
    pr = nx.pagerank(money, weight="weight") if money.number_of_nodes() else {}
    comms = louvain(g, seed)
    comm_of = {n: i for i, c in enumerate(comms) for n in c}
    dist_all = distance_to_known(g, known)
    rows = []
    for n in money.nodes:
        ins, outs = list(money.in_edges(n, data="weight")), list(money.out_edges(n, data="weight"))
        in_amt, out_amt = sum(w for *_, w in ins), sum(w for *_, w in outs)
        c = comms[comm_of[n]] if n in comm_of else {n}
        others = known - {n}
        d = dist_all.get(n, UNREACHABLE)   # seeds are distance 0 (they are excluded when evaluating)
        devs = [v for v in g.successors(n) if g.nodes[v].get("kind") == "device"]
        shared = max((sum(1 for _ in g.predecessors(v)) for v in devs), default=0)
        rows.append({
            "account_id": n, "pagerank": pr.get(n, 0.0), "in_degree": money.in_degree(n),
            "out_degree": money.out_degree(n), "in_amount": in_amt, "out_amount": out_amt,
            "flow_through": out_amt / max(in_amt, 1.0), "dist_to_known_mule": d,
            "community_size": len(c), "community_mule_frac": len(c & others) / max(len(c) - (n in c), 1),
            "shared_device_accounts": shared,
        })
    return pd.DataFrame(rows).set_index("account_id")


def mule_score(feats: pd.DataFrame) -> pd.Series:
    """Unsupervised-ish heuristic: high fan-in, money passed through, near known mules."""
    # mules pass on roughly what they receive, and receive from several sources
    ft = (1.0 - (1.0 - feats["flow_through"]).abs()).clip(lower=0) * (feats["in_degree"] >= 2)
    fan = feats["in_degree"].rank(pct=True)
    prox = 1.0 / (1.0 + feats["dist_to_known_mule"].clip(upper=10))
    return 0.35 * fan + 0.25 * ft + 0.25 * prox + 0.15 * feats["community_mule_frac"]


def precision_at_k(score: pd.Series, is_mule: pd.Series, k: int = 100, exclude: set[str] | None = None) -> float:
    """Fraction of the top-k scored accounts (excluding ``exclude``) that are true mules."""
    s = score.drop(index=list(exclude & set(score.index)), errors="ignore") if exclude else score
    top = s.sort_values(ascending=False, kind="stable").head(k).index
    if len(top) == 0:
        return 0.0
    return float(is_mule.reindex(top).fillna(False).astype(bool).mean())


def evaluate_mule_precision(txns: pd.DataFrame, accounts: pd.DataFrame, k: int = 100, seed_frac: float = 0.2,
                            seed: int = 0) -> dict[str, float]:
    """Reveal ``seed_frac`` of true mules as known; precision@k over the remaining accounts."""
    rng = np.random.default_rng(seed)
    mules = accounts.loc[accounts["is_mule"], "account_id"].to_numpy()
    revealed = set(rng.choice(mules, size=max(1, int(len(mules) * seed_frac)), replace=False)) if len(mules) else set()
    g = build_graph(txns)
    feats = account_features(g, revealed, seed)
    is_mule = accounts.set_index("account_id")["is_mule"]
    base = is_mule.reindex(feats.index).fillna(False).astype(bool)
    return {
        "precision_at_k": precision_at_k(mule_score(feats), is_mule, k, revealed),
        "base_rate": float(base.drop(index=list(revealed & set(base.index))).mean()),
        "k": float(k), "n_seeds": float(len(revealed)),
    }
