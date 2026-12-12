import argparse
import importlib.util
import json
import re
from pathlib import Path

import pytest
import yaml

from ml import pipeline as P
from simulator import SimConfig, Simulator

DVC = yaml.safe_load(Path("dvc.yaml").read_text())
PARAMS = yaml.safe_load(Path("params.yaml").read_text())
STAGES = DVC["stages"]


def _param(path: str):
    node = PARAMS
    for part in path.split("."):
        node = node[part]
    return node


def test_stages_run_in_order_and_are_complete():
    assert list(STAGES) == ["simulate", "features", "train", "evaluate"]
    for name, stage in STAGES.items():
        assert stage["cmd"].startswith("python -m "), name
        assert stage.get("outs") or stage.get("metrics"), name


def test_interpolated_parameters_exist_in_params_yaml():
    for stage in STAGES.values():
        for ref in re.findall(r"\$\{([a-z_.]+)\}", stage["cmd"]):
            _param(ref)
        for p in stage.get("params", []):
            if "." in p and not p.startswith("${"):
                _param(p)


def test_commands_reference_real_modules_and_flags():
    for name, stage in STAGES.items():
        module = stage["cmd"].split()[2]          # python -m <module> ...
        assert importlib.util.find_spec(module) is not None, f"{name}: {module}"


def test_stage_flags_are_accepted_by_their_cli(capsys):
    from simulator import cli as sim_cli

    for name, stage in STAGES.items():
        words = re.sub(r"\$\{[^}]+\}", "x", stage["cmd"]).split()
        module = words[2]
        flags = {w for w in words if w.startswith("--")}
        if module == "ml.pipeline":
            sub = words[3]
            help_args = [sub, "--help"]
            entry = P.main
        else:
            help_args = ["generate", "--help"]
            entry = sim_cli.main
        with pytest.raises(SystemExit):
            entry(help_args)
        help_text = capsys.readouterr().out
        missing = [f for f in flags if f not in help_text]
        assert not missing, f"{name}: flags not in {module} CLI: {missing}"


def test_dependencies_exist_or_are_produced_upstream():
    produced = set()
    for name, stage in STAGES.items():
        for dep in stage.get("deps", []):
            if dep not in produced:
                assert Path(dep).exists(), f"{name} depends on missing {dep}"
        for out in stage.get("outs", []):
            produced.add(out)
            assert out.startswith(("data/", "reports/")), f"{name} writes outside data/ and reports/: {out}"


def test_pipeline_stages_run_end_to_end_on_a_tiny_simulation(tmp_path):
    base = SimConfig().scenario_rates
    cfg = SimConfig(n_users=1_500, days=10, seed=4, scenario_rates={k: v * 8 for k, v in base.items()})
    sim = Simulator(cfg)
    data = tmp_path / "simulated"
    sim.write(data, progress=False)

    feats = tmp_path / "processed" / "features.parquet"
    model = tmp_path / "models" / "lightgbm.joblib"
    train_metrics = tmp_path / "reports" / "train" / "metrics.json"
    eval_metrics = tmp_path / "reports" / "eval" / "metrics.json"
    assert P.main(["features", "--data", str(data), "--out", str(feats), "--graph", "false"]) == 0
    assert P.main(["train", "--features", str(feats), "--model-out", str(model),
                   "--metrics-out", str(train_metrics), "--train-days", "6", "--valid-days", "2",
                   "--trees", "20"]) == 0
    assert P.main(["evaluate", "--features", str(feats), "--model", str(model),
                   "--metrics-out", str(eval_metrics), "--train-days", "6", "--valid-days", "2"]) == 0
    tm = json.loads(train_metrics.read_text())
    assert tm["rows"]["test"] > 0 and 0.0 <= tm["test"]["pr_auc"] <= 1.0
    em = json.loads(eval_metrics.read_text())
    assert em["test_rows"] == tm["rows"]["test"] and em["expected_cost_inr"] >= 0


def test_graph_flag_parses_booleans():
    assert P._bool("True") is True and P._bool("false") is False
    with pytest.raises(argparse.ArgumentTypeError):
        P._bool("maybe")
