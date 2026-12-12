import ast
from pathlib import Path

import pandas as pd
import pytest

from ml.retrain import FileRegistry, build_features_step, promote_if_better, run_pipeline, train_step
from ml.train_gbm import time_split
from simulator import SimConfig, Simulator

RATES = {"velocity_burst": 30.0, "impossible_travel": 30.0, "upi_pin_testing": 30.0}


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("sim")
    Simulator(SimConfig(n_users=1_500, days=10, seed=5, scenario_rates=RATES)).write(d, progress=False)
    return d


def test_dag_file_structure():
    tree = ast.parse(Path("airflow/dags/retrain.py").read_text())
    funcs = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    assert {"retrain_gbm", "build_features", "train_evaluate_register"} <= funcs
    assert "dag_id=\"retrain_gbm\"" in ast.unparse(tree).replace("'", '"')


def test_first_run_promotes_then_equal_model_does_not(data_dir, tmp_path):
    reg = FileRegistry(tmp_path / "reg")
    r1 = run_pipeline(data_dir, tmp_path / "w", reg, train_days=6, valid_days=2, n_estimators=30)
    assert r1.promoted and r1.version == "v1" and r1.reason == "no champion yet"
    r2 = run_pipeline(data_dir, tmp_path / "w", reg, train_days=6, valid_days=2, n_estimators=30)
    assert not r2.promoted and reg.champion() is not None      # identical model: no gain
    assert (tmp_path / "reg" / "CHAMPION").read_text() == "v1"


def test_better_challenger_is_promoted_and_worse_is_not(data_dir, tmp_path):
    fp = build_features_step(data_dir, tmp_path / "f.parquet")
    weak, test = train_step(fp, train_days=6, valid_days=2, n_estimators=1)
    strong, _ = train_step(fp, train_days=6, valid_days=2, n_estimators=80)
    reg = FileRegistry(tmp_path / "reg")
    assert promote_if_better(reg, weak, test).promoted
    up = promote_if_better(reg, strong, test)
    assert up.promoted and up.version == "v2" and up.champion is not None
    down = promote_if_better(reg, weak, test)
    assert not down.promoted
    assert (tmp_path / "reg" / "CHAMPION").read_text() == "v2"


def test_min_gain_blocks_marginal_win(data_dir, tmp_path):
    fp = build_features_step(data_dir, tmp_path / "f.parquet")
    weak, test = train_step(fp, train_days=6, valid_days=2, n_estimators=1)
    strong, _ = train_step(fp, train_days=6, valid_days=2, n_estimators=80)
    reg = FileRegistry(tmp_path / "reg")
    promote_if_better(reg, weak, test)
    assert not promote_if_better(reg, strong, test, min_gain=5.0).promoted


def test_features_roundtrip(data_dir, tmp_path):
    p = build_features_step(data_dir, tmp_path / "f.parquet")
    df = pd.read_parquet(p)
    assert len(time_split(df, 6, 2)[2]) > 0 and "label_is_fraud" in df
