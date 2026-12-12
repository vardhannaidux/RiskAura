"""Weekly retraining DAG: build features -> train -> evaluate vs champion -> register if better.

Task logic lives in ``ml.retrain`` (unit tested without Airflow). Paths come from Airflow Variables /
environment so nothing machine-specific is committed.
"""
from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

from airflow.decorators import dag, task

DATA_DIR = os.environ.get("RISKAURA_DATA_DIR", "/opt/airflow/data/simulated")
WORK_DIR = os.environ.get("RISKAURA_WORK_DIR", "/opt/airflow/work")
REGISTRY_DIR = os.environ.get("RISKAURA_REGISTRY_DIR", "/opt/airflow/registry")


@dag(dag_id="retrain_gbm", schedule="@weekly", start_date=datetime(2026, 9, 1, tzinfo=UTC), catchup=False,
     default_args={"retries": 1, "retry_delay": timedelta(minutes=5)}, tags=["riskaura", "mlops"])
def retrain_gbm():
    @task
    def build_features() -> str:
        from ml.retrain import build_features_step
        return build_features_step(DATA_DIR, f"{WORK_DIR}/features.parquet")

    @task
    def train_evaluate_register(features_path: str) -> dict:
        from dataclasses import asdict

        from ml.retrain import FileRegistry, promote_if_better, train_step
        model, test = train_step(features_path)
        return asdict(promote_if_better(FileRegistry(REGISTRY_DIR), model, test))

    train_evaluate_register(build_features())


retrain_gbm()
