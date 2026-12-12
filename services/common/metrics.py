"""Prometheus metrics shared by all services (names used by monitoring/prometheus/alerts.yml)."""
from __future__ import annotations

from fastapi import FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

LATENCY_BUCKETS = (0.005, 0.01, 0.02, 0.04, 0.06, 0.08, 0.1, 0.15, 0.2, 0.3, 0.5, 1.0)

REQUESTS = Counter("riskaura_http_requests_total", "HTTP requests", ["service", "route", "status"])
INGESTED = Counter("riskaura_ingested_total", "Transactions accepted", ["service", "path"])
DUPLICATES = Counter("riskaura_duplicates_total", "Duplicate transactions dropped", ["service"])
DLQ = Counter("riskaura_dlq_total", "Events sent to dead-letter queue", ["service", "reason"])
RATE_LIMITED = Counter("riskaura_rate_limited_total", "Requests rejected by rate limiter", ["service"])
DECISIONS = Counter("riskaura_decisions_total", "Decisions", ["decision", "degraded"])
DECISION_LATENCY = Histogram("riskaura_decision_latency_seconds", "End-to-end decision latency",
                             buckets=LATENCY_BUCKETS)
FEATURE_LATENCY = Histogram("riskaura_feature_latency_seconds", "Feature computation latency",
                            buckets=LATENCY_BUCKETS)
FEATURE_SOURCE = Counter("riskaura_feature_source_total", "Feature records by computation source",
                         ["service", "source"])
FEATURE_HISTORY_ERRORS = Counter("riskaura_feature_history_errors_total",
                                 "Failed writes to the Postgres feature history", ["service"])
FEATURE_PSI = Gauge("riskaura_feature_psi", "Population stability index per feature", ["feature"])
SHADOW_AGREEMENT = Counter("riskaura_shadow_agreement_total", "Champion vs challenger decision agreement",
                           ["agree"])
SHADOW_SCORE = Histogram("riskaura_shadow_score", "Challenger (shadow) risk score",
                         buckets=(0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0))
SHADOW_ERRORS = Counter("riskaura_shadow_errors_total", "Shadow model failures", ["service"])
SCORE_PSI = Gauge("riskaura_score_psi", "Population stability index of the risk score vs reference window")
CONSUMER_LAG = Gauge("riskaura_consumer_lag", "Kafka consumer lag", ["service", "topic", "partition"])


def mount_metrics(app: FastAPI) -> None:
    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
