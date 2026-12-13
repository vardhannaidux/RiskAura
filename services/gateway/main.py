"""Ingestion gateway (feature 6): auth, validation, idempotency, rate limit, DLQ.

POST /v1/transactions  async path  -> Kafka txn.raw (202)
POST /v1/score         sync path   -> scoring service, returns the decision (payment app waiting)
"""
from __future__ import annotations

import json
import time
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError

from services.common import metrics as M
from services.common import tracing
from services.common.auth import Principal, UserStore, login, require_role
from services.common.cors import add_cors
from services.common.events import TOPIC_DLQ, TOPIC_RAW, EventProducer, KafkaEventProducer
from services.common.idempotency import IdempotencyGuard
from services.common.logging import log_event, setup_logging
from services.common.models import Transaction
from services.common.ratelimit import TokenBucketLimiter
from services.common.settings import get_settings
from services.common.users import default_user_store
from services.gateway.system_health import prometheus_metrics, system_health

SERVICE = "gateway"
log = setup_logging(SERVICE)

Scorer = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


class LoginRequest(BaseModel):
    username: str
    password: str


def _dependency_errors() -> tuple[type[Exception], ...]:
    """Infrastructure errors that mean "retry later" rather than a server bug."""
    errs: list[type[Exception]] = [BufferError]          # local Kafka producer queue full (broker down)
    try:
        from redis.exceptions import RedisError
        errs.append(RedisError)
    except ImportError:  # pragma: no cover
        pass
    try:
        from confluent_kafka import KafkaException
        errs.append(KafkaException)
    except ImportError:  # pragma: no cover
        pass
    return tuple(errs)


def http_scorer(base_url: str, timeout_ms: int) -> Scorer:
    client = httpx.AsyncClient(base_url=base_url, timeout=timeout_ms / 1000)

    async def score(txn: dict[str, Any]) -> dict[str, Any]:
        r = await client.post("/v1/score", json=txn)
        r.raise_for_status()
        return r.json()

    return score


def create_app(producer: EventProducer | None = None, redis=None, scorer: Scorer | None = None,
               users: UserStore | None = None, limiter: TokenBucketLimiter | None = None,
               health: Callable[[], Awaitable[dict[str, Any]]] | None = None) -> FastAPI:
    s = get_settings()
    state: dict[str, Any] = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        tracing.setup_tracing(SERVICE)  # no-op unless OTEL_EXPORTER_OTLP_ENDPOINT is set
        if producer is None:
            state["producer"] = KafkaEventProducer(s.kafka_bootstrap, client_id=SERVICE)
        if redis is None:
            import redis.asyncio as aioredis
            state["redis"] = aioredis.from_url(s.redis_url, decode_responses=True)
        yield
        state["producer"].flush()

    state.update(producer=producer, redis=redis,
                 scorer=scorer or http_scorer(s.scoring_url, s.score_timeout_ms),
                 users=users, limiter=limiter or TokenBucketLimiter(s.rate_limit_per_second,
                                                                    s.rate_limit_burst))
    app = FastAPI(title="Risk Aura gateway", version="0.1.0", lifespan=lifespan)
    add_cors(app)
    M.mount_metrics(app)

    async def dependency_down(request: Request, exc: Exception) -> JSONResponse:
        # Redis (idempotency) or the Kafka producer queue is unavailable. Nothing was accepted, so the
        # client can safely retry the same txn_id: answer 503 + Retry-After instead of a bare 500.
        log_event(log, "dependency unavailable", path=request.url.path, error=type(exc).__name__)
        M.REQUESTS.labels(SERVICE, request.url.path, "503").inc()
        return JSONResponse({"detail": "a dependency is unavailable, retry later",
                             "dependency": type(exc).__name__}, status_code=503, headers={"Retry-After": "2"})

    for exc_type in _dependency_errors():
        app.add_exception_handler(exc_type, dependency_down)

    def guard() -> IdempotencyGuard:
        return IdempotencyGuard(state["redis"])

    def user_store() -> UserStore:
        if state["users"] is None:
            state["users"] = default_user_store()
        return state["users"]

    @app.middleware("http")
    async def rate_limit(request: Request, call_next):
        if request.url.path.startswith("/v1/"):
            key = request.client.host if request.client else "unknown"
            if not state["limiter"].allow(key):
                M.RATE_LIMITED.labels(SERVICE).inc()
                return JSONResponse({"detail": "rate limit exceeded"}, status_code=429,
                                    headers={"Retry-After": "1"})
        response = await call_next(request)
        M.REQUESTS.labels(SERVICE, request.url.path, str(response.status_code)).inc()
        return response

    async def parse_txn(request: Request) -> Transaction:
        body = await request.body()
        try:
            return Transaction.model_validate_json(body)
        except ValidationError as e:
            errors = json.loads(e.json(include_url=False, include_input=False))
            reason = "json" if any(err.get("type") == "json_invalid" for err in errors) else "schema"
        except ValueError as e:
            errors, reason = [{"msg": str(e)}], "json"
        M.DLQ.labels(SERVICE, reason).inc()
        state["producer"].produce(TOPIC_DLQ, None, {
            "source": SERVICE, "reason": reason, "errors": errors,
            "raw": body.decode("utf-8", errors="replace")[:4000], "received_at": int(time.time() * 1000)})
        raise HTTPException(422, detail=errors)

    @app.get("/healthz")
    async def healthz() -> dict:
        return {"status": "ok", "service": SERVICE}

    async def default_health() -> dict[str, Any]:
        urls = {"scoring": s.scoring_url, "feature": s.feature_url, "case": s.case_url,
                "realtime": s.realtime_url}
        report = await system_health(urls, state["redis"], s.postgres_sync_dsn, s.kafka_bootstrap)
        report["services"].insert(0, {"name": "gateway", "status": "ok", "latency_ms": 0.0, "error": None})
        return report

    @app.get("/v1/system/health")
    async def system_health_route(_: Principal = Depends(require_role("viewer"))) -> dict:
        """Service /healthz, Redis, Postgres and Kafka consumer lag. Never fails on a dead dependency."""
        return await (health or default_health)()

    @app.get("/v1/system/metrics")
    async def system_metrics_route(_: Principal = Depends(require_role("viewer"))) -> dict:
        return await prometheus_metrics(s.prometheus_url)

    @app.post("/v1/auth/login")
    async def do_login(req: LoginRequest) -> dict:
        return {"access_token": login(user_store(), req.username, req.password), "token_type": "bearer"}

    @app.post("/v1/transactions", status_code=202)
    async def ingest(request: Request, _: Principal = Depends(require_role("analyst"))) -> JSONResponse:
        txn = await parse_txn(request)
        if not await guard().claim(txn.txn_id):
            M.DUPLICATES.labels(SERVICE).inc()
            return JSONResponse({"txn_id": txn.txn_id, "status": "duplicate"}, status_code=200)
        try:
            with tracing.span("gateway.ingest", attributes={"txn.id": txn.txn_id}):
                state["producer"].produce(TOPIC_RAW, txn.payer_id, txn.scoring_view(),
                                          headers=tracing.inject_headers())
        except Exception:
            await guard().release(txn.txn_id)
            raise
        M.INGESTED.labels(SERVICE, "async").inc()
        return JSONResponse({"txn_id": txn.txn_id, "status": "accepted"}, status_code=202)

    @app.post("/v1/score")
    async def score(request: Request, _: Principal = Depends(require_role("analyst"))) -> dict:
        t0 = time.perf_counter()
        txn = await parse_txn(request)
        g = guard()
        if not await g.claim(txn.txn_id):
            M.DUPLICATES.labels(SERVICE).inc()
            cached = await g.get_result(txn.txn_id)
            if cached is None:
                raise HTTPException(409, "transaction is already being scored")
            return {**cached, "duplicate": True}
        try:
            decision = await state["scorer"](txn.scoring_view())
        except (httpx.HTTPError, TimeoutError) as e:
            # Scoring unreachable: fail safe to REVIEW, never silently approve.
            log_event(log, "scoring unavailable", txn_id=txn.txn_id, error=type(e).__name__)
            decision = {
                "txn_id": txn.txn_id, "payer_id": txn.payer_id,
                "decided_at": int(time.time() * 1000), "decision": "REVIEW", "risk_score": 0.5,
                "layer_scores": {}, "reason_codes": ["SCORING_UNAVAILABLE"], "rules_fired": [],
                "model_version": "none", "degraded": True,
                "latency_ms": (time.perf_counter() - t0) * 1000,
            }
        await g.save_result(txn.txn_id, decision)
        M.INGESTED.labels(SERVICE, "sync").inc()
        M.DECISION_LATENCY.observe(time.perf_counter() - t0)
        return decision

    return app


app = create_app()
