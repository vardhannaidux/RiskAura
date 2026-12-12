"""Small picklable wrappers for artifacts the scoring service loads (see services/scoring/main.py)."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


class PercentileAnomaly:
    """Anomaly layer whose ``score`` is in [0, 1]: the percentile of the raw anomaly score in a
    reference sample of legitimate validation traffic (same mapping as ``ml.evaluate.to_unit``)."""

    def __init__(self, layer: Any, reference: np.ndarray):
        self.layer = layer
        self.features: list[str] = list(layer.features)
        self.reference = np.sort(np.asarray(reference, dtype=float))
        self._single_threaded()

    def _single_threaded(self) -> None:
        # n_jobs > 1 starts a thread pool on every call: ~35 ms for one row. Serving scores one row at a time.
        model = getattr(self.layer, "model", None)
        if model is not None and hasattr(model, "n_jobs"):
            model.n_jobs = 1

    def __setstate__(self, state: dict) -> None:
        self.__dict__.update(state)
        self._single_threaded()

    def score(self, X: pd.DataFrame) -> np.ndarray:
        raw = self._fast_iforest(X)
        if raw is None:
            raw = self.layer.score(X)
        return np.searchsorted(self.reference, raw, side="right") / max(1, len(self.reference))

    def _fast_iforest(self, X: pd.DataFrame) -> np.ndarray | None:
        """Same numbers as ``IsolationForest.score_samples`` (negated), ~20x faster for a single row.

        sklearn walks its trees in a Python loop with validation per tree; here each tree is one Cython
        ``apply`` call plus two array lookups, using the per-leaf path lengths sklearn precomputes at fit.
        """
        m = getattr(self.layer, "model", None)
        scaler = getattr(self.layer, "scaler", None)
        needed = ("estimators_", "estimators_features_", "_decision_path_lengths",
                  "_average_path_length_per_tree", "max_samples_")
        if m is None or scaler is None or not all(hasattr(m, a) for a in needed):
            return None
        from sklearn.ensemble._iforest import _average_path_length

        Xs = scaler.transform(X[self.features].to_numpy(float)).astype(np.float32)
        depths = np.zeros(len(Xs))
        full = Xs.shape[1]
        for tree, feats, dl, apl in zip(m.estimators_, m.estimators_features_, m._decision_path_lengths,
                                        m._average_path_length_per_tree, strict=True):
            sub = Xs if len(feats) == full else Xs[:, feats]
            leaves = tree.tree_.apply(np.ascontiguousarray(sub))
            depths += dl[leaves] + apl[leaves] - 1.0
        denom = len(m.estimators_) * _average_path_length([m.max_samples_])[0]
        return 2.0 ** (-depths / denom)
