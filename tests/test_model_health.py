"""T50: model-health payloads, the curve/champion blocks, and GET /v1/models/health."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from ml.model_health import (
    build_payload,
    calibration_curve,
    champion_challenger,
    confusion_at,
    curves_block,
    load_health,
    pr_curve,
)
from services.common.auth import create_token
from services.scoring.main import create_app


def _labels_scores(n: int = 2000, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    y = (rng.random(n) < 0.05).astype(int)
    s = np.clip(0.6 * y + rng.normal(0.2, 0.15, n), 0, 1)
    return y, s


def test_pr_curve_is_thinned_and_in_unit_range():
    y, s = _labels_scores()
    c = pr_curve(y, s, max_points=50)
    assert 0 < len(c["precision"]) <= 50
    assert len(c["precision"]) == len(c["recall"]) == len(c["threshold"])
    assert all(0.0 <= v <= 1.0 for v in c["precision"] + c["recall"])


def test_pr_curve_perfect_separation_reaches_full_recall_at_precision_one():
    y = np.array([0, 0, 0, 1, 1])
    s = np.array([0.1, 0.2, 0.3, 0.8, 0.9])
    c = pr_curve(y, s)
    assert any(r == 1.0 and p == 1.0 for p, r in zip(c["precision"], c["recall"], strict=True))


def test_confusion_counts_and_rates():
    y = np.array([1, 1, 0, 0, 1, 0])
    s = np.array([0.9, 0.2, 0.7, 0.1, 0.5, 0.0])
    m = confusion_at(y, s, 0.5)
    assert (m["tp"], m["fp"], m["fn"], m["tn"]) == (2, 1, 1, 2)
    assert m["precision"] == pytest.approx(2 / 3)
    assert m["recall"] == pytest.approx(2 / 3)


def test_confusion_without_positives_has_null_recall():
    m = confusion_at(np.zeros(4), np.array([0.1, 0.2, 0.3, 0.4]), 0.5)
    assert m["recall"] is None and m["precision"] is None and m["fp"] == 0


def test_calibration_curve_counts_sum_to_n_and_bins_are_ordered():
    y, p = _labels_scores()
    cal = calibration_curve(y, p, bins=10)
    assert sum(b["count"] for b in cal) == len(y)
    assert [b["bin"] for b in cal] == sorted(b["bin"] for b in cal)
    assert all(0 <= b["observed"] <= 1 for b in cal)


def test_calibration_of_calibrated_probabilities_is_close_to_diagonal():
    rng = np.random.default_rng(1)
    p = rng.random(200_000)
    y = (rng.random(200_000) < p).astype(int)
    for b in calibration_curve(y, p):
        assert abs(b["predicted"] - b["observed"]) < 0.03


def test_champion_challenger_uses_selected_champion_and_best_other_challenger():
    layers = {
        "gbm_lightgbm": {"pr_auc": 0.35, "valid_pr_auc": 0.30},
        "gbm_xgboost": {"pr_auc": 0.99, "valid_pr_auc": 0.97},
        "gbm_catboost": {"pr_auc": 0.98, "valid_pr_auc": 0.95},
        "rules": {"pr_auc": 0.02},   # not a GBM, ignored
    }
    cc = champion_challenger(layers, "xgboost")
    assert cc["champion"]["model"] == "xgboost"
    assert cc["challenger"]["model"] == "catboost"
    assert cc["champion"]["test_pr_auc"] == pytest.approx(0.99)


def test_champion_unknown_without_validation_record_is_not_guessed():
    assert champion_challenger({"gbm_xgboost": {"pr_auc": 0.99}}, None) is None


def test_curves_block_shape():
    y, s = _labels_scores()
    b = curves_block(y, s, s, review=0.3)
    assert set(b) == {"pr_curve", "confusion_matrix", "calibration_curve"}
    assert b["confusion_matrix"]["threshold"] == 0.3


def _write(path: Path, obj: object) -> str:
    path.write_text(json.dumps(obj), encoding="utf-8")
    return str(path)


def _results() -> dict:
    return {
        "combined": {"pr_auc": 0.67, "thresholds": {"review": 0.27, "decline": 0.56},
                     "test": {"cost_inr": 1.0, "bad": float("nan")}},
        "layers": {"rules": {"pr_auc": 0.02}, "gbm_xgboost": {"pr_auc": 0.99, "valid_pr_auc": 0.97}},
        "gbm_selected": "xgboost",
        "curves": {"pr_curve": {"precision": [1.0], "recall": [0.5], "threshold": [0.4]},
                   "confusion_matrix": {"tp": 1}, "calibration_curve": []},
    }


DRIFT = {"generated_at": 5, "features": [{"name": "amount", "psi": 0.4, "ks": 0.2, "breach": True}],
         "max_feature_psi": 0.4, "drifted": True, "breaches": ["amount"]}


def test_load_health_full_and_strict_json(tmp_path):
    r = _write(tmp_path / "results.json", _results())
    d = _write(tmp_path / "drift.json", DRIFT)
    out = load_health(r, d)
    assert out["available"] and out["drift_available"]
    assert out["combined"]["test"]["bad"] is None        # NaN made strict
    assert out["psi"]["breaches"] == ["amount"]
    assert out["champion_challenger"]["champion"]["model"] == "xgboost"
    json.dumps(out, allow_nan=False)                    # must serialise strictly


def test_missing_inputs_give_null_sections_not_errors(tmp_path):
    out = load_health(tmp_path / "nope.json", tmp_path / "nope2.json")
    assert out["available"] is False and out["drift_available"] is False
    assert out["psi"] is None and out["pr_curve"] is None and out["champion_challenger"] is None


def test_old_results_without_curves_still_serves(tmp_path):
    old = _results()
    del old["curves"]
    out = build_payload(old, None)
    assert out["confusion_matrix"] is None and out["layers"]["rules"]["pr_auc"] == 0.02


def test_unreadable_json_is_treated_as_missing(tmp_path):
    bad = tmp_path / "results.json"
    bad.write_text("{not json", encoding="utf-8")
    assert load_health(bad, None)["available"] is False


def test_endpoint_requires_viewer_and_serves_payload(tmp_path, monkeypatch):
    r = _write(tmp_path / "results.json", _results())
    d = _write(tmp_path / "drift.json", DRIFT)
    monkeypatch.setenv("EVAL_RESULTS_PATH", r)
    monkeypatch.setenv("DRIFT_REPORT_PATH", d)
    client = TestClient(create_app(engine=None, producer=None))
    assert client.get("/v1/models/health").status_code == 401
    tok = create_token("v", "viewer")
    res = client.get("/v1/models/health", headers={"Authorization": f"Bearer {tok}"})
    assert res.status_code == 200
    body = res.json()
    assert body["psi"]["max_feature_psi"] == pytest.approx(0.4)
    assert math.isclose(body["combined"]["pr_auc"], 0.67)
