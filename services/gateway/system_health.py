"""System health and metrics for the dashboard (T61).

``system_health``: every service's ``/healthz`` (1 s timeout, run concurrently), Redis PING, Postgres
``SELECT 1`` and Kafka consumer-group lag (feature, scoring, case-live-*). Each probe catches its own errors:
an unreachable dependency is reported as ``down`` with its error class, never raised.

Overall status: ``down`` when a critical dependency (Redis, Postgres, Kafka) is down or every probed service
is down; ``degraded`` when anything else is down or degraded; otherwise ``ok``. ``unknown`` (no /healthz
endpoint, HTTP 404) is reported but does not change the overall status.

``prometheus_metrics``: a few PromQL instant queries when PROMETHEUS_URL is set, else ``{"available": false}``.
"""
from __future__ import annotations

import asyncio
import math
import time
from collections.abc import Mapping
from typing import Any

import httpx

PROBE_TIMEOUT_S = 1.0
CRITICAL = ("redis", "postgres", "kafka")
CONSUMER_PREFIXES = ("feature", "scoring", "case-live")
PROMETHEUS_QUERIES: dict[str, str] = {
    "p99_latency_ms": ('histogram_quantile(0.99, sum by (le) '
                       '(rate(riskaura_decision_latency_seconds_bucket[5m]))) * 1000'),
    "requests_per_s": "sum(rate(riskaura_http_requests_total[1m]))",
    "error_rate": ('sum(rate(riskaura_http_requests_total{status=~"5.."}[5m])) '
                   '/ clamp_min(sum(rate(riskaura_http_requests_total[5m])), 1e-9)'),
    "decisions_per_s": "sum(rate(riskaura_decisions_total[1m]))",
}


def _ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 2)


def _err(e: BaseException) -> str:
    return type(e).__name__


async def probe_service(name: str, base_url: str, client: httpx.AsyncClient) -> dict[str, Any]:
    start = time.perf_counter()
    try:
        r = await client.get(f"{base_url.rstrip('/')}/healthz", timeout=PROBE_TIMEOUT_S)
    except (TimeoutError, httpx.HTTPError, OSError) as e:
        return {"name": name, "status": "down", "latency_ms": _ms(start), "error": _err(e)}
    latency = _ms(start)
    if r.status_code == 404:
        return {"name": name, "status": "unknown", "latency_ms": latency, "error": "no /healthz endpoint"}
    if r.status_code != 200:
        return {"name": name, "status": "degraded", "latency_ms": latency, "error": f"HTTP {r.status_code}"}
    try:
        body = r.json()
    except ValueError:
        body = {}
    status = "ok" if isinstance(body, dict) and body.get("status", "ok") == "ok" else "degraded"
    return {"name": name, "status": status, "latency_ms": latency, "error": None}


async def probe_redis(client: Any) -> dict[str, Any]:
    start = time.perf_counter()
    try:
        await asyncio.wait_for(client.ping(), timeout=PROBE_TIMEOUT_S)
    except Exception as e:  # noqa: BLE001 - any failure means "down", reported not raised
        return {"name": "redis", "status": "down", "latency_ms": _ms(start), "error": _err(e)}
    return {"name": "redis", "status": "ok", "latency_ms": _ms(start), "error": None}


def _select_one(engine: Any) -> None:
    from sqlalchemy import text
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))


async def probe_postgres(sync_dsn: str) -> dict[str, Any]:
    """SELECT 1 through a sync engine in a worker thread (the sync driver is what services use for fallbacks)."""
    from sqlalchemy import create_engine
    start = time.perf_counter()
    try:
        engine = create_engine(sync_dsn, pool_pre_ping=False, connect_args=_connect_args(sync_dsn))
        try:
            await asyncio.wait_for(asyncio.to_thread(_select_one, engine), timeout=PROBE_TIMEOUT_S)
        finally:
            engine.dispose()
    except Exception as e:  # noqa: BLE001
        return {"name": "postgres", "status": "down", "latency_ms": _ms(start), "error": _err(e)}
    return {"name": "postgres", "status": "ok", "latency_ms": _ms(start), "error": None}


def _connect_args(dsn: str) -> dict[str, Any]:
    return {"connect_timeout": 1} if dsn.startswith("postgresql") else {}


def _kafka_lag_sync(bootstrap: str, prefixes: tuple[str, ...], timeout: float) -> dict[str, Any]:
    from confluent_kafka import Consumer, ConsumerGroupTopicPartitions, TopicPartition
    from confluent_kafka.admin import AdminClient

    admin = AdminClient({"bootstrap.servers": bootstrap, "socket.timeout.ms": int(timeout * 1000)})
    listed = admin.list_consumer_groups(request_timeout=timeout).result()
    if listed.errors:                     # broker unreachable or not authorised: report, do not report "ok"
        raise RuntimeError(type(listed.errors[0]).__name__)
    wanted = sorted(g.group_id for g in listed.valid
                    if any(g.group_id == p or g.group_id.startswith(p + "-") for p in prefixes))
    groups: list[dict[str, Any]] = []
    if not wanted:
        return {"status": "ok", "groups": [], "error": None}
    watcher = Consumer({"bootstrap.servers": bootstrap, "group.id": "riskaura-health-probe",
                        "enable.auto.commit": False})
    try:
        for g in wanted:
            fut = admin.list_consumer_group_offsets([ConsumerGroupTopicPartitions(g)],
                                                    request_timeout=timeout)[g]
            committed = fut.result().topic_partitions or []
            lag, parts = 0, 0
            for tp in committed:
                low, high = watcher.get_watermark_offsets(TopicPartition(tp.topic, tp.partition),
                                                          timeout=timeout, cached=False)
                at = tp.offset if tp.offset >= 0 else low
                lag += max(0, high - at)
                parts += 1
            groups.append({"group": g, "lag": int(lag), "partitions": parts})
    finally:
        watcher.close()
    return {"status": "ok", "groups": groups, "error": None}


async def probe_kafka(bootstrap: str, timeout: float = PROBE_TIMEOUT_S) -> dict[str, Any]:
    start = time.perf_counter()
    try:
        out = await asyncio.wait_for(asyncio.to_thread(_kafka_lag_sync, bootstrap, CONSUMER_PREFIXES, timeout),
                                     timeout=timeout * 4)
    except Exception as e:  # noqa: BLE001 - includes wait_for timeouts and missing client libraries
        return {"name": "kafka", "status": "down", "latency_ms": _ms(start), "error": (str(e) or _err(e))[:200],
                "groups": []}
    return {"name": "kafka", "status": "ok", "latency_ms": _ms(start), "error": None, "groups": out["groups"]}


def overall_status(components: list[Mapping[str, Any]]) -> str:
    """down: a critical dependency is down, or every probed service is down. degraded: anything else is
    down/degraded. unknown entries are ignored."""
    by_name = {c["name"]: c["status"] for c in components}
    services = [c for c in components if c["name"] not in CRITICAL and c["status"] != "unknown"]
    if any(by_name.get(n) == "down" for n in CRITICAL):
        return "down"
    if services and all(c["status"] == "down" for c in services):
        return "down"
    if any(c["status"] in ("down", "degraded") for c in components if c["status"] != "unknown"):
        return "degraded"
    return "ok"


async def system_health(service_urls: Mapping[str, str], redis_client: Any, postgres_sync_dsn: str,
                        kafka_bootstrap: str, http: httpx.AsyncClient | None = None) -> dict[str, Any]:
    own = httpx.AsyncClient() if http is None else None
    client = http or own
    try:
        services = await asyncio.gather(*(probe_service(n, u, client) for n, u in service_urls.items()))
    finally:
        if own is not None:
            await own.aclose()
    redis_c, pg_c, kafka_c = await asyncio.gather(probe_redis(redis_client), probe_postgres(postgres_sync_dsn),
                                                  probe_kafka(kafka_bootstrap))
    groups = kafka_c.pop("groups", [])
    components = [*services, redis_c, pg_c, kafka_c]
    return {
        "status": overall_status(components),
        "checked_at": int(time.time() * 1000),
        "services": list(services),
        "dependencies": [redis_c, pg_c, kafka_c],
        "consumer_lag": groups,
    }


def _prom_value(body: Any) -> float | None:
    try:
        result = body["data"]["result"]
        value = float(result[0]["value"][1]) if result else None
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    return None if value is None or math.isnan(value) or math.isinf(value) else value


async def prometheus_metrics(prometheus_url: str | None, http: httpx.AsyncClient | None = None) -> dict[str, Any]:
    if not prometheus_url:
        return {"available": False, "reason": "PROMETHEUS_URL is not set"}
    own = httpx.AsyncClient() if http is None else None
    client = http or own
    base = prometheus_url.rstrip("/")
    try:
        values: dict[str, float | None] = {}
        for name, query in PROMETHEUS_QUERIES.items():
            try:
                r = await client.get(f"{base}/api/v1/query", params={"query": query}, timeout=PROBE_TIMEOUT_S)
                r.raise_for_status()
                values[name] = _prom_value(r.json())
            except (httpx.HTTPError, ValueError, OSError) as e:
                return {"available": False, "reason": f"prometheus unreachable: {_err(e)}"}
        return {"available": True, "queries": PROMETHEUS_QUERIES, "values": values}
    finally:
        if own is not None:
            await own.aclose()
