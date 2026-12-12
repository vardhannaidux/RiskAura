import json

import pytest

pytest.importorskip("lightgbm")
pytest.importorskip("xgboost")

from ml.export_models import export
from services.scoring.main import build_engine
from simulator.config import SimConfig
from tests.test_common import good_txn


def test_exported_models_load_into_the_scoring_engine(tmp_path):
    base = SimConfig().scenario_rates
    cfg = SimConfig(n_users=800, days=21, seed=5, scenario_rates={k: v * 10 for k, v in base.items()})
    meta = export(cfg, tmp_path, n_estimators=20, log=lambda _m: None)
    assert {p.name for p in tmp_path.iterdir()} >= {"gbm.joblib", "anomaly.joblib", "rules.json", "meta.json"}
    assert meta["gbm"] in {"lightgbm", "xgboost"}
    assert json.loads((tmp_path / "rules.json").read_text())[0]["rule_id"] == "R002"

    engine = build_engine(str(tmp_path))
    assert engine.layers.gbm is not None and engine.layers.anomaly is not None and engine.layers.rules
    feats = {f: 0.0 for f in engine.layers.gbm_features} | {"amount": 250.0, "pin_attempts": 5.0}
    d = engine.score(good_txn(), feats)
    assert set(d["layer_scores"]) == {"rules", "gbm", "anomaly"} and not d["degraded"]
    assert 0.0 <= d["layer_scores"]["anomaly"] <= 1.0
    assert "R005" in d["rules_fired"]
    if d["decision"] != "APPROVE":     # reason codes come from SHAP on the unwrapped tree model
        assert d["reason_codes"]


def test_serving_fast_paths_match_the_libraries(tmp_path):
    """Fast single-row paths (booster inplace predict, tree-walk Isolation Forest) give identical scores."""
    import joblib
    import numpy as np
    import pandas as pd

    base = SimConfig().scenario_rates
    cfg = SimConfig(n_users=600, days=21, seed=9, scenario_rates={k: v * 10 for k, v in base.items()})
    export(cfg, tmp_path, n_estimators=15, log=lambda _m: None)
    gbm, anomaly = joblib.load(tmp_path / "gbm.joblib"), joblib.load(tmp_path / "anomaly.joblib")
    rng = np.random.default_rng(0)
    X = pd.DataFrame(rng.random((30, len(gbm.features))) * 20, columns=gbm.features)
    np.testing.assert_allclose(gbm.raw(X), gbm.model.predict_proba(X)[:, 1], rtol=1e-6)
    Xa = pd.DataFrame(rng.random((30, len(anomaly.features))) * 20, columns=anomaly.features)
    np.testing.assert_allclose(anomaly._fast_iforest(Xa), anomaly.layer.score(Xa), rtol=1e-9)
    assert anomaly.layer.model.n_jobs == 1
