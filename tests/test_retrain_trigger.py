import json

import httpx
import pytest
from fastapi.testclient import TestClient

from services.common import retrain_trigger as RT
from services.common.settings import Settings
from services.realtime import main as realtime

FIRING_DRIFT = {"alerts": [{"status": "firing", "fingerprint": "fp1",
                            "labels": {"alertname": "FeatureDriftPSI", "severity": "ticket"},
                            "annotations": {"summary": "PSI above 0.2"}}]}
OTHER = {"alerts": [{"status": "firing", "fingerprint": "x",
                     "labels": {"alertname": "ServiceDown", "severity": "page"}}]}
RESOLVED = {"alerts": [{"status": "resolved", "fingerprint": "fp1",
                        "labels": {"alertname": "FeatureDriftPSI"}}]}


def _settings(**kw) -> Settings:
    base = {"airflow_api_url": "http://airflow:8080/", "airflow_api_user": "svc",
            "airflow_api_password": "pw", "airflow_retrain_dag": "retrain_gbm"}
    return Settings(**{**base, **kw}, _env_file=None)


def _transport(status: int = 200, seen: list | None = None) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, json={"dag_run_id": "ok"})
    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_no_call_without_firing_drift_alert():
    seen: list = []
    for payload in (OTHER, RESOLVED, {"alerts": []}):
        r = await RT.trigger_retrain(payload, _settings(), transport=_transport(seen=seen))
        assert r["triggered"] is False
    assert seen == []


@pytest.mark.asyncio
async def test_noop_when_airflow_not_configured():
    seen: list = []
    r = await RT.trigger_retrain(FIRING_DRIFT, _settings(airflow_api_url=None), transport=_transport(seen=seen))
    assert r == {"triggered": False, "reason": "airflow not configured"} and seen == []


@pytest.mark.asyncio
async def test_posts_dag_run_with_basic_auth():
    seen: list = []
    r = await RT.trigger_retrain(FIRING_DRIFT, _settings(), transport=_transport(seen=seen), now_ms=42)
    assert r == {"triggered": True, "dag_id": "retrain_gbm", "dag_run_id": "drift-42"}
    (req,) = seen
    assert req.method == "POST"
    assert str(req.url) == "http://airflow:8080/api/v1/dags/retrain_gbm/dagRuns"
    assert req.headers["authorization"].startswith("Basic ")
    body = json.loads(req.content)
    assert body["dag_run_id"] == "drift-42" and body["conf"]["fingerprints"] == ["fp1"]


@pytest.mark.asyncio
async def test_airflow_error_is_reported_not_raised():
    r = await RT.trigger_retrain(FIRING_DRIFT, _settings(), transport=_transport(status=500))
    assert r["triggered"] is False and "HTTPStatusError" in r["reason"]


@pytest.mark.asyncio
async def test_connection_error_is_reported_not_raised():
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)
    r = await RT.trigger_retrain(FIRING_DRIFT, _settings(), transport=httpx.MockTransport(boom))
    assert r == {"triggered": False, "reason": "airflow request failed: ConnectError"}


def test_webhook_schedules_retrain_on_drift_alert(monkeypatch):
    calls: list = []

    async def fake(payload, *a, **kw):
        calls.append(payload)
        return {"triggered": True}

    monkeypatch.setattr(RT, "trigger_retrain", fake)

    async def never():
        import asyncio
        await asyncio.sleep(3600)
        yield  # pragma: no cover

    hub = realtime.Hub()
    with TestClient(realtime.create_app(source=never, hub=hub)) as c:
        assert c.post("/internal/alertmanager", json=FIRING_DRIFT).json() == {"published": 1}
        assert c.post("/internal/alertmanager", json=OTHER).status_code == 200
    assert calls == [FIRING_DRIFT, OTHER]  # the trigger decides itself whether the alert qualifies
