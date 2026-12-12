import json

import numpy as np
import pandas as pd

from ml.drift_report import build_report, main, render_html, write_report
from services.feature.features import FEATURE_NAMES


def _frames(shift: float = 0.0, n: int = 2000, seed: int = 0):
    rng = np.random.default_rng(seed)
    cols = {f: rng.normal(size=n) for f in FEATURE_NAMES}
    ref = pd.DataFrame(cols)
    cur = pd.DataFrame({f: rng.normal(size=n) + (shift if f == "amount" else 0.0) for f in FEATURE_NAMES})
    return ref, cur


def test_stable_window_has_no_breaches():
    ref, cur = _frames()
    scores_ref = np.random.default_rng(1).beta(1, 20, 2000)
    scores_cur = np.random.default_rng(2).beta(1, 20, 2000)
    r = build_report(ref, cur, reference_scores=scores_ref, current_scores=scores_cur, generated_at=5)
    assert r["drifted"] is False and r["breaches"] == []
    assert r["generated_at"] == 5 and r["n_reference"] == 2000
    amount = next(f for f in r["features"] if f["name"] == "amount")
    assert amount["psi"] < 0.05 and amount["ks"] < 0.1


def test_shifted_feature_and_scores_are_flagged():
    ref, cur = _frames(shift=2.0)
    scores_ref = np.random.default_rng(1).beta(1, 20, 2000)
    scores_cur = np.random.default_rng(2).beta(20, 2, 2000)
    r = build_report(ref, cur, reference_scores=scores_ref, current_scores=scores_cur)
    assert "amount" in r["breaches"] and "score" in r["breaches"]
    assert r["drifted"] and r["max_feature_psi"] > 0.2
    assert r["prediction"]["breach"] and r["prediction"]["ks"] > 0.5


def test_missing_scores_and_columns_are_skipped():
    ref, cur = _frames()
    r = build_report(ref[["amount"]], cur[["amount"]], features=["amount", "not_a_feature"])
    assert [f["name"] for f in r["features"]] == ["amount"]
    assert r["prediction"] is None


def test_small_samples_give_null_not_nan(tmp_path):
    ref = pd.DataFrame({"amount": [1.0, 2.0]})
    r = build_report(ref, ref)
    assert r["features"][0]["psi"] is None and r["features"][0]["ks"] is None
    paths = write_report(r, tmp_path)
    assert json.loads(paths["json"].read_text())["features"][0]["psi"] is None  # strict JSON, no NaN


def test_write_report_emits_json_and_escaped_html(tmp_path):
    ref, cur = _frames(shift=2.0)
    r = build_report(ref, cur)
    paths = write_report(r, tmp_path / "out")
    data = json.loads(paths["json"].read_text())
    assert data["breaches"] == r["breaches"]
    page = paths["html"].read_text()
    assert page.startswith("<!doctype html>") and "DRIFT DETECTED" in page and "amount" in page
    evil = render_html({**r, "breaches": ["<script>x</script>"]})
    assert "<script>x</script>" not in evil


def test_cli_reads_parquet_and_uses_score_column(tmp_path, capsys):
    ref, cur = _frames(shift=2.0, n=300)
    ref["score"] = np.random.default_rng(3).beta(1, 20, 300)
    cur["score"] = np.random.default_rng(4).beta(20, 2, 300)
    ref.to_parquet(tmp_path / "ref.parquet")
    cur.to_parquet(tmp_path / "cur.parquet")
    main(["--reference", str(tmp_path / "ref.parquet"), "--current", str(tmp_path / "cur.parquet"),
          "--out", str(tmp_path / "rep")])
    data = json.loads((tmp_path / "rep" / "drift.json").read_text())
    assert data["prediction"] is not None and "score" in data["breaches"]
    assert "drifted=True" in capsys.readouterr().out
