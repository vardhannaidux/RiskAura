"""Point-in-time graph features for the supervised model (T39).

For each transaction on day d, the money-flow graph is built only from transactions on days before d,
and "known mules" are payees of fraud labelled on earlier days. So nothing from the current day or
later leaks into the features. Per side (payer and payee) the features are:
  pagerank, in_degree, out_degree, flow_through (out / in amount), dist_to_known_mule (hops).
Accounts not seen before day d get pagerank 0, degrees 0, flow 0 and distance UNREACHABLE.

These are offline (batch) features: the Redis online store does not compute them, so the served
scorer keeps ``services.feature.features.FEATURE_NAMES``.
"""
from __future__ import annotations

import networkx as nx
import numpy as np
import pandas as pd

from ml.graph import UNREACHABLE, distance_to_known

SIDE_FEATURES = ["pagerank", "in_degree", "out_degree", "flow_through", "dist_to_known_mule"]
GRAPH_COLUMNS = [f"{side}_{f}" for side in ("payer", "payee") for f in SIDE_FEATURES]


def _history_graph(pairs: pd.DataFrame) -> nx.DiGraph:
    g = nx.DiGraph()
    g.add_weighted_edges_from(zip(pairs["payer_id"], pairs["payee_id"], pairs["amount"].astype(float),
                                  strict=True))
    return g


def graph_feature_frame(df: pd.DataFrame) -> pd.DataFrame:
    """``df`` must be sorted by event time with a 0..n-1 index and carry event_time, payer_id, payee_id,
    amount and label_is_fraud. Returns GRAPH_COLUMNS indexed like ``df``."""
    out = pd.DataFrame(0.0, index=df.index, columns=GRAPH_COLUMNS)
    out[[c for c in GRAPH_COLUMNS if c.endswith("dist_to_known_mule")]] = UNREACHABLE
    if df.empty:
        return out
    day = pd.to_datetime(df["event_time"]).dt.normalize().to_numpy()
    fraud = df["label_is_fraud"].astype(bool).to_numpy()
    # df is time-sorted, so each day is one contiguous block and "history" is a prefix of rows
    lo = 0
    while lo < len(df):
        hi = _day_end(day, lo)
        hist = df.iloc[:lo]
        if hist.empty:
            lo = hi
            continue
        pairs = hist.groupby(["payer_id", "payee_id"], sort=False)["amount"].sum().reset_index()
        g = _history_graph(pairs)
        pr = nx.pagerank(g, weight="weight")
        out_deg = pairs.groupby("payer_id").size()
        in_deg = pairs.groupby("payee_id").size()
        out_amt = hist.groupby("payer_id")["amount"].sum()
        in_amt = hist.groupby("payee_id")["amount"].sum()
        known = set(hist.loc[fraud[:lo], "payee_id"])
        dist = distance_to_known(g, known)
        cur = df.iloc[lo:hi]
        for side, key in (("payer", "payer_id"), ("payee", "payee_id")):
            ids = cur[key]
            flow = (out_amt.reindex(ids, fill_value=0.0) / in_amt.reindex(ids, fill_value=0.0)
                    .clip(lower=1.0)).to_numpy()
            cols = {
                "pagerank": ids.map(pr).fillna(0.0).to_numpy(),
                "in_degree": in_deg.reindex(ids, fill_value=0).to_numpy(),
                "out_degree": out_deg.reindex(ids, fill_value=0).to_numpy(),
                "flow_through": flow,
                "dist_to_known_mule": ids.map(dist).fillna(UNREACHABLE).to_numpy(),
            }
            for f, v in cols.items():
                out.loc[cur.index, f"{side}_{f}"] = np.asarray(v, dtype=float)
        lo = hi
    return out


def _day_end(day: np.ndarray, lo: int) -> int:
    """Exclusive end of the run of rows that share ``day[lo]``."""
    d = day[lo]
    j = lo
    n = len(day)
    while j < n and day[j] == d:
        j += 1
    return j
