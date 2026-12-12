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

    def score(self, X: pd.DataFrame) -> np.ndarray:
        raw = self.layer.score(X)
        return np.searchsorted(self.reference, raw, side="right") / max(1, len(self.reference))
