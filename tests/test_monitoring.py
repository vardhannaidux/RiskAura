"""Static checks for monitoring/ (no Prometheus binary needed) + the Alertmanager webhook."""
import json
import re
from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from services.common import metrics as M
from services.realtime.main import Hub, alerts_from_alertmanager, create_app

MON = Path("monitoring")
ALERTS = yaml.safe_load((MON / "prometheus/alerts.yml").read_text())
PROM = yaml.safe_load((MON / "prometheus/prometheus.yml").read_text())
DASH = json.loads((MON / "grafana/provisioning/dashboards/json/riskaura-overview.json").read_text())
RUNBOOK = Path("docs/runbook.md").read_text(encoding="utf-8")

# metric families exported by services/common/metrics.py (+ Prometheus' own `up`)
KNOWN = {"up"}
for obj in vars(M).values():
    name = getattr(obj, "_name", None)
    if isinstance(name, str) and name.startswith("riskaura_"):
        KNOWN.add(name)
        if obj._type == "counter":
            KNOWN.add(name + "_total")
        if obj._type == "histogram":
            KNOWN.update({name + "_bucket", name + "_sum", name + "_count"})


def rules():
    return [r for g in ALERTS["groups"] for r in g["rules"]]


def metric_names(expr: str) -> set[str]:
    return set(re.findall(r"\b(riskaura_[a-z_]+|up)\b(?=\s*[{\[)])", expr)) | set(
        re.findall(r"\b(riskaura_[a-z_]+)\b", expr))


def test_every_alert_has_summary_severity_and_existing_runbook_section():
    anchors = {re.sub(r"[^a-z0-9]", "", h.lower()) for h in re.findall(r"^## (.+)$", RUNBOOK, flags=re.MULTILINE)}
    for r in rules():
        assert r["labels"]["severity"] in {"page", "ticket"}, r["alert"]
        assert r["annotations"]["summary"]
        rb = r["annotations"]["runbook"]
        assert rb.startswith("docs/runbook.md#") and rb.split("#")[1] == r["alert"].lower()
        assert r["alert"].lower() in anchors, f"runbook section missing for {r['alert']}"


def test_alerts_cover_latency_errors_drift_and_lag():
    names = {r["alert"] for r in rules()}
    assert {"ScoringLatencyP99High", "HighErrorRate", "FeatureDriftPSI", "ConsumerLagHigh", "ServiceDown"} <= names


def test_alert_and_dashboard_queries_only_use_exported_metrics():
    exprs = [r["expr"] for r in rules()] + [t["expr"] for p in DASH["panels"] for t in p["targets"]]
    for e in exprs:
        unknown = metric_names(e) - KNOWN
        assert not unknown, f"{unknown} not exported by services/common/metrics.py: {e}"


def test_decision_label_values_match_scoring_service():
    text = "\n".join(r["expr"] for r in rules())
    assert 'decision="REVIEW"' in text and 'decision="review"' not in text
    assert 'degraded="true"' in text


def test_scrape_config_covers_every_service_with_component_label():
    job = next(j for j in PROM["scrape_configs"] if j["job_name"] == "riskaura-services")
    comps = {sc["labels"]["component"]: sc["targets"][0] for sc in job["static_configs"]}
    assert comps == {s: f"{s}:8000" for s in ("gateway", "feature", "scoring", "case", "realtime")}
    compose = yaml.safe_load(Path("docker-compose.yml").read_text())
    assert set(comps) <= set(compose["services"])


def test_dashboard_is_provisioned_and_well_formed():
    prov = yaml.safe_load((MON / "grafana/provisioning/dashboards/riskaura.yml").read_text())
    assert prov["providers"][0]["options"]["path"].endswith("/dashboards/json")
    assert DASH["uid"] == "riskaura-overview" and len(DASH["panels"]) >= 10
    ids = [p["id"] for p in DASH["panels"]]
    assert len(ids) == len(set(ids))
    ds = yaml.safe_load((MON / "grafana/provisioning/datasources/prometheus.yml").read_text())
    assert all(p["datasource"]["uid"] == ds["datasources"][0]["uid"] for p in DASH["panels"])


def test_alertmanager_routes_to_realtime_webhook():
    am = yaml.safe_load((MON / "alertmanager/alertmanager.yml").read_text())
    url = am["receivers"][0]["webhook_configs"][0]["url"]
    assert url == "http://realtime:8000/internal/alertmanager"


AM_PAYLOAD = {"alerts": [
    {"status": "firing", "fingerprint": "abc", "labels": {"alertname": "FeatureDriftPSI", "severity": "ticket"},
     "annotations": {"summary": "PSI above 0.2"}},
    {"status": "resolved", "fingerprint": "def",
     "labels": {"alertname": "ServiceDown", "severity": "page", "component": "case"},
     "annotations": {"summary": "case is not answering"}},
]}


def test_alertmanager_payload_maps_to_alert_schema():
    a, b = alerts_from_alertmanager(AM_PAYLOAD, now_ms=1)
    assert a == {"alert_id": "am-abc-firing", "created_at": 1, "kind": "DRIFT", "severity": "MEDIUM",
                 "subject_ids": [], "summary": "PSI above 0.2", "reason_codes": ["FeatureDriftPSI"]}
    assert b["severity"] == "LOW" and b["summary"].startswith("Resolved:") and b["subject_ids"] == ["case"]
    schema = json.loads(Path("schemas/avro/alert.avsc").read_text())
    assert set(a) == {f["name"] for f in schema["fields"]}


def _never():
    async def src():
        import asyncio
        await asyncio.sleep(3600)
        yield  # pragma: no cover
    return src


def test_webhook_publishes_to_hub_and_checks_token(monkeypatch):
    hub = Hub()
    sub = hub.subscribe({"alerts"})
    with TestClient(create_app(source=_never(), hub=hub)) as c:
        assert c.post("/internal/alertmanager", json=AM_PAYLOAD).json() == {"published": 2}
        assert sub.queue.qsize() == 2
        monkeypatch.setenv("ALERT_WEBHOOK_TOKEN", "s3cret")
        assert c.post("/internal/alertmanager", json=AM_PAYLOAD).status_code == 401
        ok = c.post("/internal/alertmanager", json=AM_PAYLOAD, headers={"Authorization": "Bearer s3cret"})
        assert ok.status_code == 200
