"""T50 model-health payloads: PR curve, confusion matrix, calibration curve, PSI per feature and
champion vs challenger, built from ``reports/eval/results.json`` and a drift report (``ml/drift_report.py``).

``evaluate.py`` writes the curve blocks into results.json (``curves``, ``champion_challenger``); older
results files without them still serve everything else, with the missing parts as null.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.metrics import precision_recall_curve

MAX_PR_POINTS = 200
CALIBRATION_BINS = 10


def _finite(x: float) -> float | None:
    return None if x is None or not math.isfinite(float(x)) else float(x)


def pr_curve(y: Any, score: Any, max_points: int = MAX_PR_POINTS) -> dict[str, list[float]]:
    """Precision/recall points, thinned evenly to at most ``max_points`` (JSON-safe floats)."""
    yy = np.asarray(y).astype(int)
    ss = np.asarray(score, dtype=float)
    precision, recall, thresholds = precision_recall_curve(yy, ss)
    # sklearn returns one more (precision, recall) pair than thresholds; the last pair has no threshold
    n = len(thresholds)
    idx = np.unique(np.linspace(0, n - 1, min(max_points, n)).astype(int)) if n else np.array([], int)
    return {
        "precision": [round(float(precision[i]), 6) for i in idx],
        "recall": [round(float(recall[i]), 6) for i in idx],
        "threshold": [round(float(thresholds[i]), 6) for i in idx],
    }


def confusion_at(y: Any, score: Any, threshold: float) -> dict[str, Any]:
    """Confusion matrix when ``score >= threshold`` is flagged."""
    yy = np.asarray(y).astype(bool)
    flag = np.asarray(score, dtype=float) >= threshold
    tp = int((flag & yy).sum())
    fp = int((flag & ~yy).sum())
    fn = int((~flag & yy).sum())
    tn = int((~flag & ~yy).sum())
    return {
        "threshold": float(threshold), "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": _finite(tp / (tp + fp)) if tp + fp else None,
        "recall": _finite(tp / (tp + fn)) if tp + fn else None,
    }


def calibration_curve(y: Any, p: Any, bins: int = CALIBRATION_BINS) -> list[dict[str, Any]]:
    """Reliability diagram: mean predicted probability vs observed fraud rate per equal-width bin."""
    yy = np.asarray(y).astype(float)
    pp = np.clip(np.asarray(p, dtype=float), 0.0, 1.0)
    edges = np.linspace(0.0, 1.0, bins + 1)
    which = np.clip(np.digitize(pp, edges[1:-1], right=False), 0, bins - 1)
    out: list[dict[str, Any]] = []
    for b in range(bins):
        m = which == b
        n = int(m.sum())
        if n == 0:
            continue
        out.append({"bin": b, "predicted": round(float(pp[m].mean()), 6),
                    "observed": round(float(yy[m].mean()), 6), "count": n})
    return out


def curves_block(y: Any, combined: Any, gbm: Any, review: float) -> dict[str, Any]:
    """Block written into results.json by ``ml/evaluate.py``: PR curve + confusion at the review threshold
    for the combined engine, and calibration of the selected GBM."""
    return {
        "pr_curve": pr_curve(y, combined),
        "confusion_matrix": confusion_at(y, combined, review),
        "calibration_curve": calibration_curve(y, gbm),
    }


def champion_challenger(layers: dict[str, Any], selected: str | None) -> dict[str, Any] | None:
    """Champion = the GBM the combiner uses (best validation PR-AUC); challenger = the best other GBM by
    validation PR-AUC. Metrics are the test-week numbers from ``layers``."""
    gbms = {k: v for k, v in layers.items() if k.startswith("gbm_") and isinstance(v, dict)}
    if not gbms:
        return None
    if selected and f"gbm_{selected}" in gbms:
        champ_key = f"gbm_{selected}"
    elif any("valid_pr_auc" in v for v in gbms.values()):
        champ_key = max(gbms, key=lambda k: gbms[k].get("valid_pr_auc", float("-inf")))
    else:   # no validation record: the champion is unknown, so do not guess from test numbers
        return None
    others = {k: v for k, v in gbms.items() if k != champ_key}
    chall_key = max(others, key=lambda k: others[k].get("valid_pr_auc", float("-inf"))) if others else None

    def pick(key: str | None, role: str) -> dict[str, Any] | None:
        if key is None:
            return None
        m = gbms[key]
        return {"role": role, "model": key.removeprefix("gbm_"),
                "valid_pr_auc": _finite(m.get("valid_pr_auc")), "test_pr_auc": _finite(m.get("pr_auc")),
                "recall_at_0.5pct": _finite(m.get("recall_at_0.5pct")),
                "recall_at_1pct": _finite(m.get("recall_at_1pct"))}

    return {"champion": pick(champ_key, "champion"), "challenger": pick(chall_key, "challenger")}


def _strict(x: Any) -> Any:
    """Recursively replace NaN/inf with None so the response is strict JSON."""
    if isinstance(x, float):
        return _finite(x)
    if isinstance(x, dict):
        return {k: _strict(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_strict(v) for v in x]
    return x


def _load_json(path: str | Path | None) -> dict[str, Any] | None:
    if path is None:
        return None
    p = Path(path)
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def psi_block(drift: dict[str, Any] | None) -> dict[str, Any] | None:
    if not drift:
        return None
    features = [{"name": f.get("name"), "psi": _finite(f.get("psi")), "ks": _finite(f.get("ks")),
                 "breach": bool(f.get("breach"))} for f in drift.get("features", [])]
    return {"features": features, "max_feature_psi": _finite(drift.get("max_feature_psi")),
            "drifted": bool(drift.get("drifted")), "breaches": list(drift.get("breaches", [])),
            "generated_at": drift.get("generated_at")}


def build_payload(results: dict[str, Any] | None, drift: dict[str, Any] | None) -> dict[str, Any]:
    """Response body of ``GET /v1/models/health``. Missing inputs give null sections, never an error."""
    results = results or {}
    curves = results.get("curves") or {}
    layers = results.get("layers") or {}
    combined = results.get("combined") or {}
    cc = results.get("champion_challenger") or champion_challenger(layers, results.get("gbm_selected"))
    return {
        "available": bool(results),
        "drift_available": drift is not None,
        "combined": {"pr_auc": _finite(combined.get("pr_auc")),
                     "thresholds": combined.get("thresholds"),
                     "test": combined.get("test")} if combined else None,
        "layers": {k: {"pr_auc": _finite(v.get("pr_auc"))} for k, v in layers.items() if isinstance(v, dict)},
        "pr_curve": curves.get("pr_curve"),
        "confusion_matrix": curves.get("confusion_matrix"),
        "calibration_curve": curves.get("calibration_curve"),
        "psi": psi_block(drift),
        "champion_challenger": cc,
    }


def load_health(results_path: str | Path | None, drift_path: str | Path | None) -> dict[str, Any]:
    return _strict(build_payload(_load_json(results_path), _load_json(drift_path)))
