"""Anomaly layer: Isolation Forest + PyTorch autoencoder, trained on legitimate traffic only.

``unseen_fraud_experiment`` holds scenarios out of GBM training and reports per-layer recall on them.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from ml.train_gbm import fit_calibrated, time_split
from services.feature.features import FEATURE_NAMES

HOLDOUT = ("synthetic_identity", "dormant_account_revival")


class _Scaler:
    """Median/IQR scaling with clipping, robust to the heavy-tailed amount features."""

    def fit(self, X: np.ndarray) -> _Scaler:
        self.med = np.median(X, axis=0)
        q75, q25 = np.percentile(X, [75, 25], axis=0)
        self.scale = np.where(q75 - q25 > 1e-9, q75 - q25, X.std(axis=0) + 1e-9)
        return self

    def transform(self, X: np.ndarray) -> np.ndarray:
        return np.clip((X - self.med) / self.scale, -10, 10).astype(np.float32)


class IForestLayer:
    def __init__(self, features: list[str] | None = None, seed: int = 0, n_estimators: int = 200):
        self.features = features or FEATURE_NAMES
        self.scaler = _Scaler()
        self.model = IsolationForest(n_estimators=n_estimators, random_state=seed, n_jobs=2)

    def fit(self, legit: pd.DataFrame) -> IForestLayer:
        X = legit[self.features].to_numpy(float)
        self.model.fit(self.scaler.fit(X).transform(X))
        return self

    def score(self, df: pd.DataFrame) -> np.ndarray:
        """Higher = more anomalous."""
        return -self.model.score_samples(self.scaler.transform(df[self.features].to_numpy(float)))


class AutoencoderLayer:
    def __init__(self, features: list[str] | None = None, hidden: int = 16, latent: int = 6,
                 epochs: int = 15, batch: int = 512, lr: float = 2e-3, seed: int = 0):
        self.features = features or FEATURE_NAMES
        self.hidden, self.latent, self.epochs, self.batch, self.lr, self.seed = hidden, latent, epochs, batch, lr, seed
        self.scaler = _Scaler()

    def fit(self, legit: pd.DataFrame) -> AutoencoderLayer:
        import torch
        from torch import nn
        torch.manual_seed(self.seed)
        X = torch.from_numpy(self.scaler.fit(legit[self.features].to_numpy(float)).transform(
            legit[self.features].to_numpy(float)))
        d = X.shape[1]
        self.net = nn.Sequential(nn.Linear(d, self.hidden), nn.ReLU(), nn.Linear(self.hidden, self.latent),
                                 nn.ReLU(), nn.Linear(self.latent, self.hidden), nn.ReLU(),
                                 nn.Linear(self.hidden, d))
        opt = torch.optim.Adam(self.net.parameters(), lr=self.lr)
        gen = torch.Generator().manual_seed(self.seed)
        for _ in range(self.epochs):
            perm = torch.randperm(len(X), generator=gen)
            for i in range(0, len(X), self.batch):
                xb = X[perm[i:i + self.batch]]
                loss = ((self.net(xb) - xb) ** 2).mean()
                opt.zero_grad()
                loss.backward()
                opt.step()
        return self

    def score(self, df: pd.DataFrame) -> np.ndarray:
        """Reconstruction error (mean squared); higher = more anomalous."""
        import torch
        X = torch.from_numpy(self.scaler.transform(df[self.features].to_numpy(float)))
        with torch.no_grad():
            return ((self.net(X) - X) ** 2).mean(dim=1).numpy()


def recall_by_scenario(df: pd.DataFrame, score: np.ndarray, scenarios: tuple[str, ...],
                       review_rate: float = 0.01) -> dict[str, float]:
    """Recall per scenario when the top ``review_rate`` of ``df`` by score is flagged."""
    k = max(1, round(review_rate * len(df)))
    flagged = np.zeros(len(df), dtype=bool)
    flagged[np.argsort(-score, kind="stable")[:k]] = True
    out = {}
    for s in scenarios:
        m = (df["label_scenario"] == s).to_numpy() & df["label_is_fraud"].to_numpy(bool)
        out[s] = float(flagged[m].mean()) if m.any() else float("nan")
    return out


def unseen_fraud_experiment(feats: pd.DataFrame, holdout: tuple[str, ...] = HOLDOUT, train_days: int = 42,
                            valid_days: int = 7, review_rate: float = 0.01, n_estimators: int = 100,
                            ae_epochs: int = 15, seed: int = 0) -> dict[str, dict[str, float]]:
    """GBM never sees ``holdout`` fraud; anomaly layers never see any fraud. Recall on holdout scenarios."""
    train, valid, test = time_split(feats, train_days, valid_days)
    eval_df = pd.concat([valid, test], ignore_index=True)
    keep = ~(train["label_scenario"].isin(holdout) & train["label_is_fraud"])
    keep_v = ~(valid["label_scenario"].isin(holdout) & valid["label_is_fraud"])
    gbm = fit_calibrated("lightgbm", train[keep], valid[keep_v], seed=seed, n_estimators=n_estimators)
    legit = train[~train["label_is_fraud"].astype(bool)]
    iforest = IForestLayer(seed=seed).fit(legit)
    ae = AutoencoderLayer(seed=seed, epochs=ae_epochs).fit(legit)
    scores = {"gbm": gbm.raw(eval_df), "isolation_forest": iforest.score(eval_df), "autoencoder": ae.score(eval_df)}
    return {name: recall_by_scenario(eval_df, s, holdout, review_rate) for name, s in scores.items()}
