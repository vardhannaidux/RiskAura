"""T26: MLflow champion/challenger registry against a local SQLite-backed MLflow in a tmp dir."""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

os.environ.setdefault("MLFLOW_DISABLE_TELEMETRY", "1")
os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
pytest.importorskip("mlflow")

from ml.registry_mlflow import CHAMPION, MlflowRegistry
from ml.retrain import promote_if_better


class FakeGBM:
    """Constant scorer with the CalibratedGBM surface (``features`` + ``predict_proba``)."""

    def __init__(self, p: float):
        self.p = p
        self.features = ["amount"]

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        return np.full(len(X), self.p)


@pytest.fixture
def reg(tmp_path: Path) -> MlflowRegistry:
    return MlflowRegistry(f"sqlite:///{tmp_path / 'mlflow.db'}", artifact_root=tmp_path / "artifacts")


def test_empty_registry_has_no_champion_or_challenger(reg: MlflowRegistry):
    assert reg.champion() is None
    assert reg.challenger() is None


def test_register_sets_champion_with_metrics_and_loadable_model(reg: MlflowRegistry):
    v = reg.register(FakeGBM(0.7), {"pr_auc": 0.61}, {"source": "test"})
    model, metrics = reg.champion()
    assert v == "1"
    assert metrics == {"pr_auc": 0.61}
    assert model.predict_proba(pd.DataFrame({"amount": [1.0]}))[0] == pytest.approx(0.7)


def test_second_register_moves_champion_and_keeps_history(reg: MlflowRegistry):
    reg.register(FakeGBM(0.1), {"pr_auc": 0.2}, {})
    v2 = reg.register(FakeGBM(0.9), {"pr_auc": 0.8}, {})
    assert v2 == "2"
    _, metrics = reg.champion()
    assert metrics["pr_auc"] == pytest.approx(0.8)
    versions = reg.client.search_model_versions(f"name='{reg.name}'")
    assert sorted(int(x.version) for x in versions) == [1, 2]


def test_challenger_does_not_change_champion(reg: MlflowRegistry):
    reg.register(FakeGBM(0.1), {"pr_auc": 0.2}, {})
    vc = reg.register_challenger(FakeGBM(0.5), {"pr_auc": 0.4}, {})
    _, metrics, version = reg.challenger()
    assert version == vc and metrics["pr_auc"] == pytest.approx(0.4)
    assert reg.champion()[1]["pr_auc"] == pytest.approx(0.2)


def test_promoting_the_challenger_clears_challenger_alias(reg: MlflowRegistry):
    reg.register(FakeGBM(0.1), {"pr_auc": 0.2}, {})
    vc = reg.register_challenger(FakeGBM(0.5), {"pr_auc": 0.4}, {})
    assert reg.promote_challenger() == vc
    assert reg.challenger() is None
    assert reg.champion()[1]["pr_auc"] == pytest.approx(0.4)
    assert reg.promote_challenger() is None  # nothing left to promote


def test_promote_if_better_uses_registry(reg: MlflowRegistry):
    test = pd.DataFrame({"amount": [1.0, 2.0, 3.0, 4.0], "label_is_fraud": [0, 0, 1, 0]})
    first = promote_if_better(reg, FakeGBM(0.5), test, meta={"run": "a"})
    assert first.promoted and first.reason == "no champion yet"
    # identical challenger -> zero gain -> not promoted, champion untouched
    second = promote_if_better(reg, FakeGBM(0.5), test, meta={"run": "b"})
    assert not second.promoted
    assert str(reg.client.get_model_version_by_alias(reg.name, CHAMPION).version) == first.version


def test_rollback_restores_previous_champion_and_audits(reg: MlflowRegistry, tmp_path: Path):
    import json

    reg.register(FakeGBM(0.1), {"pr_auc": 0.2}, {})
    reg.register(FakeGBM(0.9), {"pr_auc": 0.8}, {})
    audit = tmp_path / "audit" / "registry.jsonl"
    rec = reg.rollback(audit_path=audit)
    assert (rec["from_version"], rec["to_version"]) == ("2", "1")
    _, metrics = reg.champion()
    assert metrics["pr_auc"] == pytest.approx(0.2)
    lines = [json.loads(x) for x in audit.read_text().splitlines()]
    assert lines == [rec] and lines[0]["action"] == "rollback"


def test_rollback_without_predecessor_raises(reg: MlflowRegistry):
    with pytest.raises(RuntimeError, match="no champion"):
        reg.rollback()
    reg.register(FakeGBM(0.1), {"pr_auc": 0.2}, {})
    with pytest.raises(RuntimeError, match="no previous version"):
        reg.rollback()


def test_cli_rollback_exit_codes(tmp_path: Path, capsys):
    from ml.cli import main

    uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    art = str(tmp_path / "artifacts")
    assert main(["rollback", "--tracking-uri", uri, "--artifact-root", art]) == 1
    reg = MlflowRegistry(uri, artifact_root=art)
    reg.register(FakeGBM(0.1), {"pr_auc": 0.2}, {})
    reg.register(FakeGBM(0.9), {"pr_auc": 0.8}, {})
    assert main(["rollback", "--tracking-uri", uri, "--artifact-root", art]) == 0
    assert "champion v2 -> v1" in capsys.readouterr().out
    assert (tmp_path / "artifacts" / "audit" / "registry.jsonl").exists()
