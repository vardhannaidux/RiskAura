"""Scoring service.

Two entry points, one engine:
  * ``POST /v1/score``  sync path: the gateway posts a transaction and waits for the decision.
  * Kafka consumer ``txn.features`` -> ``txn.decision``: async path. Messages are JSON
    ``{"txn": {...}, "features": {...}}`` (features computed by the feature service, T24).

Model layers are optional. ``load_layers`` skips any artifact that is missing or unreadable.
Bad messages go to ``txn.dlq``; the consumer never stops because of one record.
"""
from __future__ import annotations

import json
import os
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Protocol

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from services.common import metrics as M
from services.common import tracing
from services.common.cors import add_cors
from services.common.events import TOPIC_DECISION, TOPIC_DLQ, TOPIC_FEATURES, EventProducer
from services.common.kafka_commit import commit_with_retry
from services.common.logging import log_event, setup_logging
from services.common.models import Transaction
from services.common.settings import get_settings
from services.scoring.combiner import Combiner
from services.scoring.engine import Layers, ScoringEngine
from services.scoring.model_health_api import mount_model_health
from services.scoring.registry_api import mount_registry
from services.scoring.rules import Rule, RulesEngine

SERVICE = "scoring"
log = setup_logging(SERVICE)
CONSUMER_GROUP = "scoring"


def load_layers(model_dir: str | Path | None) -> Layers:
    """Load every optional artifact from ``model_dir``. Missing or broken layers are skipped."""
    layers = Layers()
    if model_dir is None:
        log.warning("no model dir configured; running without model layers")
        return layers
    d = Path(model_dir)

    rules_file = d / "rules.json"
    if rules_file.exists():
        try:
            rows = json.loads(rules_file.read_text())
            layers.rules = RulesEngine(Rule.from_row(r) for r in rows)
        except Exception:
            log.exception("rules.json rejected; rules layer disabled")

    try:
        import joblib
    except ImportError:
        log.warning("joblib not installed; model layers disabled")
        return layers

    versions: list[str] = []
    for attr, fname in (("gbm", "gbm.joblib"), ("anomaly", "anomaly.joblib"), ("challenger", "challenger.joblib")):
        path = d / fname
        if not path.exists():
            continue
        try:
            obj = joblib.load(path)
        except Exception:
            log.exception("%s could not be loaded; layer skipped", fname)
            continue
        feats = list(getattr(obj, "features", []) or [])
        if attr == "gbm":
            layers.gbm, layers.gbm_features = obj, feats
            from ml.explain import reason_codes
            # SHAP needs the tree model itself, not the isotonic-calibration wrapper around it
            layers.reasons = lambda model, X: reason_codes(getattr(model, "model", model), X)
        elif attr == "challenger":
            layers.challenger, layers.challenger_features = obj, feats
        else:
            layers.anomaly, layers.anomaly_features = obj, feats
        versions.append(f"{attr}:{path.stat().st_mtime_ns}")
    if versions:
        layers.model_version = ";".join(versions)
    return layers


class MessageSource(Protocol):
    def poll(self, timeout: float) -> bytes | None: ...
    def commit(self) -> None: ...
    def close(self) -> None: ...


def handle_message(raw: bytes | str | dict[str, Any], engine: ScoringEngine, producer: EventProducer,
                   headers: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Score one ``txn.features`` record. Returns the decision, or None if it was sent to the DLQ.

    Accepts ``{"txn": {...}, "features": {...}}`` and the flat shape the feature service publishes,
    ``{<transaction fields>, "features": {...}}``.
    """
    try:
        body = raw if isinstance(raw, dict) else json.loads(raw)
        # Flat records carry pipeline metadata next to the transaction (features, features_source, ...);
        # validate only the Transaction's own fields so new metadata never sends records to the DLQ.
        txn_body = body["txn"] if "txn" in body else {k: v for k, v in body.items() if k in Transaction.model_fields}
        txn = Transaction.model_validate(txn_body).scoring_view()
        feats = {k: float(v) for k, v in (body.get("features") or {}).items()}
    except (ValueError, KeyError, TypeError, ValidationError) as e:
        M.DLQ.labels(SERVICE, "BAD_RECORD").inc()
        producer.produce(TOPIC_DLQ, None, {"reason": "BAD_RECORD", "error": str(e)[:500], "raw": str(raw)[:2000]})
        return None
    with tracing.span("scoring.score", context=tracing.extract_context(headers),
                      attributes={"txn.id": txn.get("txn_id", "")}):
        return _score_and_publish(txn, feats, engine, producer)


def _score_and_publish(txn: dict[str, Any], feats: dict[str, float], engine: ScoringEngine,
                       producer: EventProducer) -> dict[str, Any] | None:
    t0 = time.perf_counter()
    try:
        decision = engine.score(txn, feats)
    except Exception as e:  # noqa: BLE001
        M.DLQ.labels(SERVICE, "SCORING_ERROR").inc()
        log_event(log, "scoring failed", txn_id=txn.get("txn_id"), error=type(e).__name__)
        producer.produce(TOPIC_DLQ, None, {"reason": "SCORING_ERROR", "txn_id": txn.get("txn_id"), "error": str(e)[:500]})
        return None
    producer.produce(TOPIC_DECISION, decision["payer_id"], decision, headers=tracing.inject_headers())
    M.DECISIONS.labels(decision["decision"], str(decision["degraded"]).lower()).inc()
    M.DECISION_LATENCY.observe(time.perf_counter() - t0)
    return decision


def run_consumer(source: MessageSource, engine: ScoringEngine, producer: EventProducer,
                 stop: threading.Event, poll_timeout: float = 0.5) -> int:
    """Consume until ``stop`` is set. Returns the number of records handled.

    Never dies on an infrastructure error (broker restart, coordinator move): it logs, backs off and keeps
    polling. The decision is flushed before its offset is committed, so a crash can only cause redelivery.
    """
    handled = 0
    try:
        while not stop.is_set():
            try:
                raw = source.poll(poll_timeout)
                if raw is None:
                    continue
                handle_message(raw, engine, producer, headers=getattr(source, "last_headers", None))
                producer.flush()
            except Exception:
                log.exception("consumer loop error; backing off")
                M.DLQ.labels(SERVICE, "CONSUMER_ERROR").inc()
                stop.wait(1.0)
                continue
            commit_with_retry(source.commit, stop)
            handled += 1
    finally:
        producer.flush()
        source.close()
    return handled


class KafkaSource:
    """confluent-kafka consumer on ``txn.features`` with manual commits (at-least-once)."""

    def __init__(self, bootstrap: str, group: str = CONSUMER_GROUP):
        from confluent_kafka import Consumer

        self._c = Consumer({"bootstrap.servers": bootstrap, "group.id": group,
                            "enable.auto.commit": False, "auto.offset.reset": "earliest",
                            "topic.metadata.refresh.interval.ms": 10000})
        self._c.subscribe([TOPIC_FEATURES])

    def poll(self, timeout: float) -> bytes | None:
        msg = self._c.poll(timeout)
        if msg is None or msg.error():
            return None
        self.last_headers = tracing.headers_from_kafka(msg.headers())
        return msg.value()

    def commit(self) -> None:
        self._c.commit(asynchronous=False)

    def close(self) -> None:
        self._c.close()


def warm_up(engine: ScoringEngine) -> None:
    """Score one synthetic transaction at startup so the first real request does not pay for lazy work
    (SHAP explainer build, booster and tree caches): that took p99 to over a second after each restart."""
    feats = {f: 0.0 for f in (engine.layers.gbm_features or [])}
    txn = {"txn_id": "warmup", "payer_id": "warmup", "amount": 1.0}
    try:
        t0 = time.perf_counter()
        engine.score(txn, feats)
        if engine.layers.gbm is not None and engine.layers.reasons is not None:
            engine.layers.reasons(engine.layers.gbm, engine._frame(feats, engine.layers.gbm_features))
        log.info("scoring warm-up done in %.0f ms", (time.perf_counter() - t0) * 1000)
    except Exception:
        log.exception("scoring warm-up failed")


def build_engine(model_dir: str | None, combiner: Combiner | None = None) -> ScoringEngine:
    return ScoringEngine(load_layers(model_dir), combiner)


def _run_exactly_once_worker(s: Any, engine: ScoringEngine, producer: EventProducer, stop: threading.Event) -> None:
    import sqlalchemy as sa

    from services.common.audit import AuditLog
    from services.common.events import TOPIC_FEATURES
    from services.common.users import sync_dsn
    from services.scoring.ledger import DecisionLedger, KafkaOffsetSource, rules_fingerprint, run_exactly_once

    db = sa.create_engine(sync_dsn(s))
    ledger = DecisionLedger(db, group=CONSUMER_GROUP)
    fingerprint = rules_fingerprint(Path(s.model_dir) / "rules.json")
    if fingerprint is not None:
        AuditLog(db).record("scoring", "rules_loaded", "rules", fingerprint[0], {"rules_sha256": fingerprint[0],
                                                                              "count": fingerprint[1]})
    source = KafkaOffsetSource(s.kafka_bootstrap, ledger, TOPIC_FEATURES)

    def handler(raw: Any, outbox: Any) -> dict[str, Any] | None:
        return handle_message(raw, engine, outbox, headers=source.last_headers)

    run_exactly_once(source, ledger, handler, producer, stop)


def create_app(engine: ScoringEngine | None = None, redis=None, producer: EventProducer | None = None,
               consumer_enabled: bool = False) -> FastAPI:
    state: dict[str, Any] = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        tracing.setup_tracing(SERVICE)  # no-op unless OTEL_EXPORTER_OTLP_ENDPOINT is set
        s = get_settings()
        if producer is None:
            from services.common.events import KafkaEventProducer
            state["producer"] = KafkaEventProducer(s.kafka_bootstrap, "scoring")
        else:
            state["producer"] = producer
        state["engine"] = engine or build_engine(s.model_dir)
        warm_up(state["engine"])
        state["redis"] = redis
        stop = threading.Event()
        worker = None
        if consumer_enabled and os.environ.get("SCORING_EXACTLY_ONCE", "0") == "1":
            # decisions + offsets in one Postgres transaction (services/scoring/ledger.py)
            worker = threading.Thread(target=_run_exactly_once_worker, daemon=True,
                                      args=(s, state["engine"], state["producer"], stop))
            worker.start()
        elif consumer_enabled:
            source = KafkaSource(s.kafka_bootstrap)
            worker = threading.Thread(target=run_consumer, daemon=True, name="scoring-consumer",
                                      args=(source, state["engine"], state["producer"], stop))
            worker.start()
        state["worker"] = worker
        try:
            yield
        finally:
            stop.set()
            if worker is not None:
                worker.join(timeout=5)

    app = FastAPI(title="RiskAura scoring", lifespan=lifespan)
    add_cors(app)
    app.state.runtime = state   # engine, producer, consumer thread (read by tests and /healthz)

    @app.get("/healthz")
    def healthz():
        eng = state.get("engine")
        worker = state.get("worker")
        body = {"status": "ok", "layers": eng.available_layers if eng else [],
                "consumer": None if worker is None else worker.is_alive()}
        if worker is not None and not worker.is_alive():
            # The Kafka loop died: report unhealthy so Docker/Kubernetes restarts the container.
            return JSONResponse({**body, "status": "consumer stopped"}, status_code=503)
        return body

    @app.post("/v1/score")
    async def score(request: Request) -> dict:
        t0 = time.perf_counter()
        try:
            txn = Transaction.model_validate(await request.json()).scoring_view()
        except (ValidationError, ValueError) as e:
            raise HTTPException(422, str(e)[:500]) from e
        feats = _online_features(state.get("redis"), txn)
        decision = state["engine"].score(txn, feats)
        M.INGESTED.labels(SERVICE, "sync").inc()
        M.DECISIONS.labels(decision["decision"], str(decision["degraded"]).lower()).inc()
        M.DECISION_LATENCY.observe(time.perf_counter() - t0)
        return decision

    mount_model_health(app)
    mount_registry(app)
    M.mount_metrics(app)
    return app


def _online_features(redis, txn: dict[str, Any]) -> dict[str, float]:
    """Read-only feature lookup for the sync path. Without Redis the rules see no features."""
    if redis is None:
        return {}
    from services.feature.features import OnlineFeatureStore
    return OnlineFeatureStore(redis).compute(txn)


app = create_app(consumer_enabled=os.environ.get("SCORING_CONSUMER", "0") == "1")
