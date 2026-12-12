import json
import re
from pathlib import Path

import yaml
from prometheus_client import Counter, Gauge, Histogram

from services.common import metrics as M

SLO = Path("monitoring/prometheus/slo.yml")
DOC = Path("docs/slo.md")
RUNBOOK = Path("docs/runbook.md")
DASH = Path("monitoring/grafana/provisioning/dashboards/json/riskaura-overview.json")
SUFFIXES = ("_total", "_bucket", "_count", "_sum", "_created")


def _rules() -> list[dict]:
    doc = yaml.safe_load(SLO.read_text())
    return [r for g in doc["groups"] for r in g["rules"]]


def _metric_bases() -> set[str]:
    names = set()
    for obj in vars(M).values():
        if isinstance(obj, Counter | Gauge | Histogram):
            names.add(obj._name)
    return names


def test_rule_file_parses_and_has_groups():
    doc = yaml.safe_load(SLO.read_text())
    assert [g["name"] for g in doc["groups"]] == ["riskaura-slo-recording", "riskaura-slo-burn-rate"]
    for r in _rules():
        assert ("record" in r) != ("alert" in r), r
        assert r["expr"].strip()
        expr = r["expr"]
        assert expr.count("(") == expr.count(")") and expr.count("{") == expr.count("}"), r.get("record", r.get("alert"))


def test_every_referenced_metric_exists():
    known = _metric_bases()
    referenced = set()
    for r in _rules():
        referenced |= set(re.findall(r"riskaura_[a-z_]+", r["expr"]))
    assert referenced
    for name in referenced:
        base = next((name[: -len(s)] for s in SUFFIXES if name.endswith(s)), name)
        assert base in known or name in known, f"{name} is not exported by services/common/metrics.py"


def test_recorded_names_follow_the_colon_convention_and_are_used():
    recorded = {r["record"] for r in _rules() if "record" in r}
    assert all(name.count(":") == 2 for name in recorded)
    alerts = [r for r in _rules() if "alert" in r]
    used = set(re.findall(r"riskaura:[a-z_:0-9]+", " ".join(r["expr"] for r in alerts)))
    assert used <= recorded
    assert "riskaura:latency_error_budget_remaining:30d" in recorded


def test_latency_threshold_is_an_exact_histogram_bucket():
    assert 0.15 in M.LATENCY_BUCKETS
    expr = next(r["expr"] for r in _rules() if r.get("record") == "riskaura:decision_latency:bad_ratio_5m")
    assert 'le="0.15"' in expr


def test_burn_rate_thresholds_match_the_document():
    text = DOC.read_text()
    alerts = {r["alert"]: r for r in _rules() if "alert" in r}
    for name in ("DecisionLatencyBudgetBurnFast", "AvailabilityBudgetBurnFast"):
        assert "14.4" in alerts[name]["expr"] and alerts[name]["labels"]["severity"] == "page"
        assert "14.4x" in text
    for name in ("DecisionLatencyBudgetBurnSlow", "AvailabilityBudgetBurnSlow"):
        assert "(6 *" in alerts[name]["expr"] and alerts[name]["labels"]["severity"] == "page"
    for name in ("DecisionLatencyBudgetBurnTrend", "AvailabilityBudgetBurnTrend"):
        assert "(3 *" in alerts[name]["expr"] and alerts[name]["labels"]["severity"] == "ticket"
    assert "6x" in text and "3x" in text


def test_every_alert_has_a_runbook_anchor():
    runbook = RUNBOOK.read_text()
    for r in _rules():
        if "alert" in r:
            anchor = r["annotations"]["runbook"].split("#", 1)[1]
            assert f"## {r['alert']}" in runbook and r["alert"].lower() == anchor


def test_prometheus_loads_the_rule_file():
    cfg = yaml.safe_load(Path("monitoring/prometheus/prometheus.yml").read_text())
    assert "/etc/prometheus/slo.yml" in cfg["rule_files"]


def test_dashboard_budget_panels_query_existing_recording_rules():
    recorded = {r["record"] for r in _rules() if "record" in r}
    panels = json.loads(DASH.read_text())["panels"]
    budget = [p for p in panels if "Error budget" in p["title"]]
    assert len(budget) == 2
    for p in budget:
        assert p["type"] == "gauge" and p["fieldConfig"]["defaults"]["unit"] == "percentunit"
        assert any(t["expr"].split("{")[0] in recorded for t in p["targets"])
    ids = [p["id"] for p in panels]
    assert len(ids) == len(set(ids))
