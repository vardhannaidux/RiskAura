"""Drift-triggered retraining: a firing ``FeatureDriftPSI`` alert starts the Airflow retrain DAG.

Uses the Airflow stable REST API (``POST /api/v1/dags/{dag_id}/dagRuns``, basic auth). Nothing is sent
unless ``AIRFLOW_API_URL`` is set; failures are logged and never fail the Alertmanager webhook.
"""
from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from services.common.settings import Settings, get_settings

DRIFT_ALERT = "FeatureDriftPSI"
TIMEOUT_S = 5.0
log = logging.getLogger("riskaura.retrain_trigger")


def drift_firings(payload: dict[str, Any]) -> list[dict[str, Any]]:
    return [a for a in payload.get("alerts", [])
            if a.get("status") == "firing" and a.get("labels", {}).get("alertname") == DRIFT_ALERT]


def dag_runs_url(base_url: str, dag_id: str) -> str:
    return f"{base_url.rstrip('/')}/api/v1/dags/{dag_id}/dagRuns"


async def trigger_retrain(payload: dict[str, Any], settings: Settings | None = None,
                          transport: httpx.AsyncBaseTransport | None = None,
                          now_ms: int | None = None) -> dict[str, Any]:
    """Start one retrain DAG run for the firing drift alerts in ``payload``. Returns a small status dict."""
    firing = drift_firings(payload)
    if not firing:
        return {"triggered": False, "reason": "no firing FeatureDriftPSI"}
    s = settings or get_settings()
    if not s.airflow_api_url:
        return {"triggered": False, "reason": "airflow not configured"}

    run_id = f"drift-{now_ms or int(time.time() * 1000)}"
    body = {
        "dag_run_id": run_id,
        "conf": {"trigger": DRIFT_ALERT, "fingerprints": [str(a.get("fingerprint", "")) for a in firing]},
    }
    auth = (s.airflow_api_user, s.airflow_api_password or "") if s.airflow_api_user else None
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S, transport=transport, auth=auth) as client:
            resp = await client.post(dag_runs_url(s.airflow_api_url, s.airflow_retrain_dag), json=body)
            resp.raise_for_status()
    except httpx.HTTPError as exc:
        log.warning("retrain trigger failed: %s", type(exc).__name__)
        return {"triggered": False, "reason": f"airflow request failed: {type(exc).__name__}"}
    return {"triggered": True, "dag_id": s.airflow_retrain_dag, "dag_run_id": run_id}
