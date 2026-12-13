"""T62: ``GET /v1/models/registry`` on the scoring service (viewer role or above).

``versions``: the MLflow registry (name, version, stage, run_id, metrics, created_at) via
``ml.registry_mlflow.list_model_versions`` when the tracking server answers; otherwise
``available: false`` with a reason. ``local``: the artifact the service loaded, from ``models/meta.json``
(chosen GBM, candidates, data size, exported_at). Never a 500 for a missing server or file.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
from fastapi import Depends, FastAPI

from services.common.auth import Principal, require_role
from services.common.settings import get_settings

MODEL_NAME = "riskaura-gbm"
REACHABLE_TIMEOUT_S = 1.0


def local_artifact_info(meta_path: str | Path) -> dict[str, Any]:
    p = Path(meta_path)
    if not p.is_file():
        return {"available": False, "reason": f"{p.name} not found"}
    try:
        meta = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"available": False, "reason": f"{p.name} is unreadable"}
    if not isinstance(meta, dict):
        return {"available": False, "reason": f"{p.name} has an unexpected shape"}

    def numbers(d: Any) -> dict[str, float]:
        if not isinstance(d, dict):
            return {}
        return {str(k): float(v) for k, v in d.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}

    candidates = {str(name): {split: numbers(m) for split, m in splits.items() if isinstance(m, dict)}
                  for name, splits in (meta.get("candidates") or {}).items() if isinstance(splits, dict)}
    return {"available": True, "chosen_gbm": meta.get("gbm"), "candidates": candidates,
            "data": numbers(meta.get("data")), "exported_at": meta.get("exported_at")}


def registry_status(tracking_uri: str, meta_path: str | Path) -> dict[str, Any]:
    local = local_artifact_info(meta_path)
    if tracking_uri.startswith(("http://", "https://")):
        try:
            httpx.get(f"{tracking_uri.rstrip('/')}/health", timeout=REACHABLE_TIMEOUT_S).raise_for_status()
        except (httpx.HTTPError, OSError) as e:
            return {"available": False, "reason": f"MLflow tracking server unreachable ({type(e).__name__})",
                    "model_name": MODEL_NAME, "versions": [], "local": local}
    try:
        from ml.registry_mlflow import list_model_versions
    except ImportError:
        return {"available": False, "reason": "mlflow is not installed in this image",
                "model_name": MODEL_NAME, "versions": [], "local": local}
    try:
        versions = list_model_versions(tracking_uri, MODEL_NAME)
    except Exception as e:  # noqa: BLE001 - MLflow raises many types; the dashboard just needs the reason
        return {"available": False, "reason": f"MLflow registry query failed ({type(e).__name__})",
                "model_name": MODEL_NAME, "versions": [], "local": local}
    return {"available": True, "model_name": MODEL_NAME, "versions": versions, "local": local}


def mount_registry(app: FastAPI, tracking_uri: str | None = None, meta_path: str | None = None) -> None:
    s = get_settings()
    uri = tracking_uri or s.mlflow_tracking_uri
    meta = meta_path or f"{s.model_dir}/meta.json"

    @app.get("/v1/models/registry")
    def models_registry(_: Principal = Depends(require_role("viewer"))) -> dict[str, Any]:
        return registry_status(uri, meta)
