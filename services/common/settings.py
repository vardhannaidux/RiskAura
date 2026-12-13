"""Typed settings for every service, read from environment / .env (keys match .env.example)."""
from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    service_name: str = "riskaura"

    postgres_user: str = "riskaura"
    postgres_password: str = "riskaura-local-dev"
    postgres_db: str = "riskaura"
    postgres_host: str = "localhost"
    postgres_port: int = 5432

    redis_url: str = "redis://localhost:6379/0"

    kafka_bootstrap: str = "localhost:9092"
    schema_registry_url: str = "http://localhost:8081"

    jwt_secret: str = "dev-only-insecure-secret-change-me"
    jwt_expire_minutes: int = 60
    users_backend: str = "dev"          # "db" = users table, "dev" = in-memory dev accounts
    admin_username: str = "admin"
    admin_password: str | None = None   # seeds the admin on first start when users_backend = "db"

    mlflow_tracking_uri: str = "http://localhost:5000"
    model_dir: str = "models"

    scoring_url: str = "http://localhost:8002"
    feature_url: str = "http://localhost:8001"      # feature service has no /healthz: reported as unknown
    case_url: str = "http://localhost:8003"
    realtime_url: str = "http://localhost:8005"
    prometheus_url: str | None = None               # unset = GET /v1/system/metrics reports unavailable
    model_timeout_ms: int = 80
    score_timeout_ms: int = 120
    decision_review_threshold: float = 0.35
    decision_decline_threshold: float = 0.80

    # Browser origins allowed to call the APIs (the Vite dashboard). Comma-separated; "*" allows any.
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173"

    rate_limit_per_second: float = 2000.0
    rate_limit_burst: int = 4000

    # Drift-triggered retraining: unset airflow_api_url = the FeatureDriftPSI alert does not start a DAG.
    airflow_api_url: str | None = None          # e.g. http://airflow-webserver:8080
    airflow_api_user: str | None = None
    airflow_api_password: str | None = None
    airflow_retrain_dag: str = "retrain_gbm"

    @property
    def postgres_dsn(self) -> str:
        return (f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
                f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}")

    @property
    def postgres_sync_dsn(self) -> str:
        """Synchronous driver (psycopg 3) for the feature service's fallback store."""
        return (f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
                f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}")


@lru_cache
def get_settings() -> Settings:
    return Settings()
