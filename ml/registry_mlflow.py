"""MLflow implementation of ``ml.retrain.ModelRegistry`` with ``champion`` and ``challenger`` aliases.

Each registered version is a model artifact (joblib of ``CalibratedGBM``) logged on its own MLflow run,
so metrics stay attached to the exact model. Promotion moves the ``champion`` alias; a challenger is
registered with the ``challenger`` alias and never serves decisions (see the shadow deployment, T28).

Backend: a SQLite tracking/registry DB plus a local artifact directory. The filesystem store is
deprecated in MLflow 3 and refuses to start by default.
"""
from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path
from typing import Any

from mlflow.exceptions import MlflowException
from mlflow.tracking import MlflowClient

from ml.train_gbm import CalibratedGBM

MODEL_NAME = "riskaura-gbm"
CHAMPION = "champion"
CHALLENGER = "challenger"
MODEL_FILE = "model.joblib"
EXPERIMENT = "riskaura-retrain"
PREVIOUS_TAG = "previous_champion"   # on each champion version: the version it replaced


def list_model_versions(tracking_uri: str, model_name: str = MODEL_NAME) -> list[dict[str, Any]]:
    """Read-only listing for the dashboard (T62): every version, newest first, with its stage
    (``champion`` / ``challenger`` alias, else ``none``), run metrics and creation time.

    Unlike ``MlflowRegistry`` this creates no experiment and no registered model."""
    client = MlflowClient(tracking_uri=tracking_uri, registry_uri=tracking_uri)
    alias_of: dict[str, set[str]] = {}
    for alias, version in (client.get_registered_model(model_name).aliases or {}).items():
        alias_of.setdefault(str(version), set()).add(alias)
    rows: list[dict[str, Any]] = []
    for mv in client.search_model_versions(f"name='{model_name}'"):
        aliases = sorted(alias_of.get(str(mv.version), set()) | set(getattr(mv, "aliases", None) or []))
        stage = CHAMPION if CHAMPION in aliases else CHALLENGER if CHALLENGER in aliases else "none"
        metrics = ({k: float(v) for k, v in client.get_run(mv.run_id).data.metrics.items()}
                   if mv.run_id else {})
        rows.append({"name": model_name, "version": str(mv.version), "stage": stage, "aliases": aliases,
                     "run_id": mv.run_id, "metrics": metrics, "created_at": int(mv.creation_timestamp)})
    rows.sort(key=lambda r: int(r["version"]), reverse=True)
    return rows


class MlflowRegistry:
    def __init__(self, tracking_uri: str, artifact_root: str | Path, model_name: str = MODEL_NAME,
                 experiment: str = EXPERIMENT, audit: Any | None = None):
        """``audit`` is an ``services.common.audit.AuditLog``: promotions and rollbacks are written there."""
        self.client = MlflowClient(tracking_uri=tracking_uri, registry_uri=tracking_uri)
        self.name = model_name
        self.audit = audit
        exp = self.client.get_experiment_by_name(experiment)
        self.experiment_id = exp.experiment_id if exp else self.client.create_experiment(
            experiment, artifact_location=Path(artifact_root).resolve().as_uri())
        try:
            self.client.create_registered_model(self.name)
        except MlflowException:
            pass  # already exists

    # ---------- reads ----------
    def champion(self) -> tuple[CalibratedGBM, dict[str, float]] | None:
        mv = self._alias(CHAMPION)
        if mv is None:
            return None
        return self._load(mv.run_id), self._metrics(mv.run_id)

    def challenger(self) -> tuple[CalibratedGBM, dict[str, float], str] | None:
        mv = self._alias(CHALLENGER)
        if mv is None:
            return None
        return self._load(mv.run_id), self._metrics(mv.run_id), str(mv.version)

    # ---------- writes ----------
    def register(self, model: CalibratedGBM, metrics: dict[str, float], meta: dict[str, Any]) -> str:
        """Create a new version and make it champion (used by ``promote_if_better``)."""
        version = self._create_version(model, metrics, meta)
        self._set_champion(version)
        ch = self._alias(CHALLENGER)
        if ch is not None and ch.version == version:
            self.client.delete_registered_model_alias(self.name, CHALLENGER)
        return version

    def promote_challenger(self) -> str | None:
        """Make the current challenger the champion. Returns the promoted version, or None if none."""
        ch = self._alias(CHALLENGER)
        if ch is None:
            return None
        self._set_champion(str(ch.version))
        self.client.delete_registered_model_alias(self.name, CHALLENGER)
        return str(ch.version)

    def rollback(self, audit_path: str | Path | None = None) -> dict[str, str]:
        """Point ``champion`` back at the version it replaced and write an audit record.

        Raises ``RuntimeError`` when there is no champion or it has no recorded predecessor.
        """
        cur = self._alias(CHAMPION)
        if cur is None:
            raise RuntimeError("no champion to roll back")
        prev = self.client.get_model_version(self.name, str(cur.version)).tags.get(PREVIOUS_TAG)
        if not prev:
            raise RuntimeError(f"champion v{cur.version} has no previous version to roll back to")
        self.client.set_registered_model_alias(self.name, CHAMPION, prev)
        record = {"action": "rollback", "model": self.name, "from_version": str(cur.version),
                  "to_version": prev, "at_ms": int(time.time() * 1000)}
        if self.audit is not None:
            self.audit.record("registry", "model_rollback", "model", self.name,
                              {"from_version": record["from_version"], "to_version": prev})
        if audit_path is not None:
            path = Path(audit_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record) + "\n")
        return record

    def register_challenger(self, model: CalibratedGBM, metrics: dict[str, float], meta: dict[str, Any]) -> str:
        version = self._create_version(model, metrics, meta)
        self.client.set_registered_model_alias(self.name, CHALLENGER, version)
        return version

    # ---------- helpers ----------
    def _alias(self, alias: str):
        try:
            return self.client.get_model_version_by_alias(self.name, alias)
        except MlflowException:
            return None

    def _set_champion(self, version: str) -> None:
        cur = self._alias(CHAMPION)
        self.client.set_registered_model_alias(self.name, CHAMPION, version)
        previous = None
        if cur is not None and str(cur.version) != str(version):
            previous = str(cur.version)
            self.client.set_model_version_tag(self.name, str(version), PREVIOUS_TAG, previous)
        if self.audit is not None:
            self.audit.record("registry", "model_promoted", "model", self.name,
                              {"version": str(version), "previous": previous})

    def _metrics(self, run_id: str) -> dict[str, float]:
        return {k: float(v) for k, v in self.client.get_run(run_id).data.metrics.items()}

    def _load(self, run_id: str) -> CalibratedGBM:
        import joblib

        with tempfile.TemporaryDirectory() as tmp:
            path = self.client.download_artifacts(run_id, MODEL_FILE, tmp)
            return joblib.load(path)

    def _create_version(self, model: CalibratedGBM, metrics: dict[str, float], meta: dict[str, Any]) -> str:
        import joblib

        run = self.client.create_run(self.experiment_id)
        run_id = run.info.run_id
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / MODEL_FILE
            joblib.dump(model, local)
            self.client.log_artifact(run_id, str(local))
        for k, v in metrics.items():
            self.client.log_metric(run_id, k, float(v))
        self.client.set_tag(run_id, "meta", json.dumps(meta, default=str))
        self.client.set_terminated(run_id)
        mv = self.client.create_model_version(self.name, source=f"{run.info.artifact_uri}/{MODEL_FILE}",
                                              run_id=run_id)
        return str(mv.version)
