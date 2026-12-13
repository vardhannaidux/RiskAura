"""T62: scoring ``GET /v1/models/registry``, the case ``/v1/audit?entity_id=`` filter, and the realtime
``labels`` relay."""
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.case.main import InMemoryCaseRepository, create_app
from services.common.auth import InMemoryUserStore, create_token
from services.common.events import TOPIC_LABELS, InMemoryProducer
from services.realtime.main import TOPICS, Hub
from services.scoring.registry_api import local_artifact_info, mount_registry, registry_status

pytest.importorskip("mlflow")
from tests.test_registry_mlflow import FakeGBM

META = {
    "gbm": "xgboost", "candidates": {"xgboost": {"valid": {"pr_auc": 0.91, "roc_auc": 0.99},
                                                 "test": {"pr_auc": 0.9}},
                                     "lightgbm": {"valid": {"pr_auc": 0.4}}, "broken": "x"},
    "data": {"users": 50000, "days": 56, "rows": 4200000, "fraud": 1234, "seed": 7},
    "exported_at": 1_797_000_000, "anomaly_test": {"pr_auc": 0.2},
}


def _meta(tmp_path: Path, body=None) -> Path:
    p = tmp_path / "meta.json"
    p.write_text(json.dumps(META if body is None else body), encoding="utf-8")
    return p


def test_local_info_missing_unreadable_and_parsed(tmp_path):
    assert local_artifact_info(tmp_path / "nope.json") == {"available": False, "reason": "nope.json not found"}
    bad = tmp_path / "meta.json"
    bad.write_text("{not json", encoding="utf-8")
    assert local_artifact_info(bad)["available"] is False
    info = local_artifact_info(_meta(tmp_path))
    assert info["available"] is True and info["chosen_gbm"] == "xgboost"
    assert info["candidates"]["xgboost"]["valid"] == {"pr_auc": 0.91, "roc_auc": 0.99}
    assert "broken" not in info["candidates"]
    assert info["data"]["rows"] == 4200000 and info["exported_at"] == 1_797_000_000
    json.dumps(info)


def test_unreachable_tracking_server_reports_reason_and_keeps_local(tmp_path):
    r = registry_status("http://127.0.0.1:1", _meta(tmp_path))
    assert r["available"] is False and "unreachable" in r["reason"]
    assert r["versions"] == [] and r["local"]["available"] is True and r["local"]["chosen_gbm"] == "xgboost"


def test_mlflow_registry_lists_versions_with_stage_and_metrics(tmp_path):
    from ml.registry_mlflow import MlflowRegistry
    uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    reg = MlflowRegistry(uri, artifact_root=tmp_path / "artifacts")
    reg.register(FakeGBM(0.1), {"pr_auc": 0.2}, {"source": "t"})
    reg.register(FakeGBM(0.9), {"pr_auc": 0.8}, {"source": "t"})
    reg.register_challenger(FakeGBM(0.5), {"pr_auc": 0.6}, {"source": "t"})
    r = registry_status(uri, _meta(tmp_path))
    assert r["available"] is True and r["model_name"] == "riskaura-gbm"
    versions = r["versions"]
    assert [v["version"] for v in versions] == ["3", "2", "1"]           # newest first
    stages = {v["version"]: v["stage"] for v in versions}
    assert stages == {"3": "challenger", "2": "champion", "1": "none"}
    assert versions[1]["metrics"] == {"pr_auc": 0.8}
    assert versions[1]["run_id"] and isinstance(versions[1]["created_at"], int)
    json.dumps(r)


def test_route_is_viewer_only_and_never_500s_when_mlflow_is_down(tmp_path):
    app = FastAPI()
    mount_registry(app, tracking_uri="http://127.0.0.1:1", meta_path=str(_meta(tmp_path)))
    c = TestClient(app)
    assert c.get("/v1/models/registry").status_code == 401
    viewer = {"Authorization": f"Bearer {create_token('vic', 'viewer')}"}
    r = c.get("/v1/models/registry", headers=viewer)
    assert r.status_code == 200 and r.json()["available"] is False
    assert r.json()["local"]["chosen_gbm"] == "xgboost"


def test_audit_filters_by_entity_for_admins():
    repo = InMemoryCaseRepository()

    import asyncio
    async def seed():
        await repo.audit("sys", "CASE_OPENED", "case", "C-T1", {})
        await repo.audit("ana", "CASE_ASSIGNED", "case", "C-T1", {})
        await repo.audit("ana", "CASE_OPENED", "case", "C-T2", {})
    asyncio.run(seed())
    users = InMemoryUserStore()
    users.add("adm", "pw-adm-12345", "admin")
    c = TestClient(create_app(repo=repo, producer=InMemoryProducer(), users=users))
    t = c.post("/v1/auth/login", json={"username": "adm", "password": "pw-adm-12345"}).json()["access_token"]
    h = {"Authorization": f"Bearer {t}"}
    only = c.get("/v1/audit?entity_id=C-T1", headers=h).json()
    assert [e["action"] for e in only] == ["CASE_ASSIGNED", "CASE_OPENED"]    # newest first
    assert all(e["entity_id"] == "C-T1" for e in only)
    assert c.get("/v1/audit?entity_id=C-NONE", headers=h).json() == []
    assert len(c.get("/v1/audit", headers=h).json()) == 3
    assert len(c.get("/v1/audit?entity_id=C-T1&limit=1", headers=h).json()) == 1
    assert c.get("/v1/audit?entity_id=C-T1").status_code == 401


def test_realtime_relays_labels_topic():
    assert TOPIC_LABELS in TOPICS
    hub = Hub()
    sub = hub.subscribe({TOPIC_LABELS})
    assert hub.publish(TOPIC_LABELS, {"txn_id": "T1", "is_fraud": True}) == 1
    assert '"is_fraud": true' in sub.queue.get_nowait()
