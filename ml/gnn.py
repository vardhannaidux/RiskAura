"""GraphSAGE mule classifier (PyTorch Geometric), trained and evaluated time-respectingly.

Train graph = transactions before ``cutoff``; evaluation graph = transactions at/after ``cutoff``
(a different, later graph; GraphSAGE is inductive). Node features come from ``ml.graph`` without any
label-derived columns (no known-mule distance / community mule fraction).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import torch
from torch import nn

from ml.graph import account_features, build_graph, precision_at_k

NODE_FEATURES = ["pagerank", "in_degree", "out_degree", "in_amount", "out_amount", "flow_through",
                 "community_size", "shared_device_accounts"]


def node_table(txns: pd.DataFrame) -> tuple[pd.DataFrame, np.ndarray]:
    """(features indexed by account, edge_index over row positions, undirected money edges)."""
    g = build_graph(txns)
    feats = account_features(g, None)[NODE_FEATURES]
    pos = {a: i for i, a in enumerate(feats.index)}
    src, dst = [], []
    for u, v, d in g.edges(data=True):
        if d.get("kind") == "money" and u in pos and v in pos:
            src += [pos[u], pos[v]]
            dst += [pos[v], pos[u]]
    return feats, np.array([src, dst], dtype=np.int64).reshape(2, -1)


def _transform(x: pd.DataFrame, mu: np.ndarray | None = None, sd: np.ndarray | None = None):
    a = np.log1p(x.clip(lower=0).to_numpy(float))
    if mu is None:
        mu, sd = a.mean(0), a.std(0) + 1e-6
    return ((a - mu) / sd).astype(np.float32), mu, sd


class SageNet(nn.Module):
    def __init__(self, in_dim: int, hidden: int = 32):
        super().__init__()
        from torch_geometric.nn import SAGEConv
        self.c1, self.c2 = SAGEConv(in_dim, hidden), SAGEConv(hidden, hidden)
        self.out = nn.Linear(hidden, 1)

    def forward(self, x, edge_index):
        h = torch.relu(self.c1(x, edge_index))
        h = torch.relu(self.c2(h, edge_index))
        return self.out(h).squeeze(-1)


class GraphSageMuleModel:
    def __init__(self, hidden: int = 32, epochs: int = 100, lr: float = 0.01, seed: int = 0):
        self.hidden, self.epochs, self.lr, self.seed = hidden, epochs, lr, seed

    def fit(self, txns: pd.DataFrame, is_mule: pd.Series) -> GraphSageMuleModel:
        torch.manual_seed(self.seed)
        feats, ei = node_table(txns)
        x, self.mu, self.sd = _transform(feats)
        y = torch.tensor(is_mule.reindex(feats.index).fillna(False).to_numpy(float), dtype=torch.float32)
        self.net = SageNet(x.shape[1], self.hidden)
        opt = torch.optim.Adam(self.net.parameters(), lr=self.lr, weight_decay=1e-4)
        pos_w = torch.tensor((len(y) - y.sum()).item() / max(y.sum().item(), 1.0))
        xt, eit = torch.from_numpy(x), torch.from_numpy(ei)
        for _ in range(self.epochs):
            self.net.train()
            loss = nn.functional.binary_cross_entropy_with_logits(self.net(xt, eit), y, pos_weight=pos_w)
            opt.zero_grad()
            loss.backward()
            opt.step()
        return self

    def predict(self, txns: pd.DataFrame) -> pd.Series:
        feats, ei = node_table(txns)
        x, _, _ = _transform(feats, self.mu, self.sd)
        self.net.eval()
        with torch.no_grad():
            p = torch.sigmoid(self.net(torch.from_numpy(x), torch.from_numpy(ei))).numpy()
        return pd.Series(p, index=feats.index)


def time_respecting_eval(txns: pd.DataFrame, accounts: pd.DataFrame, cutoff: pd.Timestamp | None = None,
                         k: int = 100, **kw) -> dict[str, float]:
    """Train on txns before the cutoff (default: midpoint); precision@k on the later window's graph."""
    t = pd.to_datetime(txns["event_time"])
    cutoff = cutoff or (t.min() + (t.max() - t.min()) / 2)
    is_mule = accounts.set_index("account_id")["is_mule"]
    model = GraphSageMuleModel(**kw).fit(txns[t < cutoff], is_mule)
    score = model.predict(txns[t >= cutoff])
    base = float(is_mule.reindex(score.index).fillna(False).mean())
    return {"precision_at_k": precision_at_k(score, is_mule, k), "base_rate": base, "k": float(k)}
