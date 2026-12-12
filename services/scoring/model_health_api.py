"""T50: ``GET /v1/models/health`` on the scoring service (viewer role or above).

Reads ``reports/eval/results.json`` and the latest drift report; paths come from
``EVAL_RESULTS_PATH`` and ``DRIFT_REPORT_PATH``. Missing files give null sections, never a 500.
"""
from __future__ import annotations

import os
from typing import Any

from fastapi import Depends, FastAPI

from ml.model_health import load_health
from services.common.auth import Principal, require_role

DEFAULT_RESULTS = "reports/eval/results.json"
DEFAULT_DRIFT = "reports/drift/drift.json"


def mount_model_health(app: FastAPI, results_path: str | None = None, drift_path: str | None = None) -> None:
    rp = results_path or os.environ.get("EVAL_RESULTS_PATH", DEFAULT_RESULTS)
    dp = drift_path or os.environ.get("DRIFT_REPORT_PATH", DEFAULT_DRIFT)

    @app.get("/v1/models/health")
    def model_health(_: Principal = Depends(require_role("viewer"))) -> dict[str, Any]:
        return load_health(rp, dp)
