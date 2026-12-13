"""T61: GET /v1/system/health and /v1/system/metrics on the gateway. Probes never raise."""
import asyncio
import json

import fakeredis.aioredis
import httpx
import pytest
from fastapi.testclient import TestClient

from services.common.auth import InMemoryUserStore
from services.common.events import InMemoryProducer
from services.gateway.main import create_app
from services.gateway.system_health import (
    overall_status,
    probe_postgres,
    probe_redis,
    probe_service,
    prometheus_metrics,
    system_health,
)


def _run(c):
    return asyncio.run(c)


def _http(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _ok_handler(request):
    if request.url.path == "/healthz":
        return httpx.Response(200, json={"status": "ok"})
    return httpx.Response(404)


def test_probe_service_statuses():
    async def go(handler):
        async with _http(handler) as c:
            return await probe_service("x", "http://svc:8000", c)

    ok = _run(go(_ok_handler))
    assert ok["status"] == "ok" and ok["error"] is None and ok["latency_ms"] >= 0

    assert _run(go(lambda r: httpx.Response(404)))["status"] == "unknown"
    assert _run(go(lambda r: httpx.Response(503)))["status"] == "degraded"
    assert _run(go(lambda r: httpx.Response(200, json={"status": "stopped"})))["status"] == "degraded"

    def refuse(request):
        raise httpx.ConnectError("refused", request=request)

    down = _run(go(refuse))
    assert down["status"] == "down" and down["error"] == "ConnectError"


def test_probe_service_timeout_is_down():
    def slow(request):
        raise httpx.ReadTimeout("slow", request=request)

    async def go():
        async with _http(slow) as c:
            return await probe_service("x", "http://svc:8000", c)

    assert _run(go())["status"] == "down"


def test_probe_redis_ok_and_down():
    async def ok():
        return await probe_redis(fakeredis.aioredis.FakeRedis())

    r = _run(ok())
    assert r["name"] == "redis" and r["status"] == "ok"

    class Broken:
        async def ping(self):
            raise ConnectionError("no redis")

    down = _run(probe_redis(Broken()))
    assert down["status"] == "down" and down["error"] == "ConnectionError"


def test_probe_postgres_sqlite_ok_and_refused_down(tmp_path):
    assert _run(probe_postgres(f"sqlite:///{tmp_path / 'h.db'}"))["status"] == "ok"
    bad = _run(probe_postgres("postgresql+psycopg://u:p@127.0.0.1:1/none"))
    assert bad["name"] == "postgres" and bad["status"] == "down"


def test_probe_kafka_unreachable_is_reported_not_raised():
    from services.gateway.system_health import probe_kafka
    r = _run(probe_kafka("127.0.0.1:1", timeout=0.5))
    assert r["name"] == "kafka" and r["status"] == "down" and r["groups"] == []


def test_overall_status_rules():
    def comp(name, status):
        return {"name": name, "status": status}

    all_ok = [comp("scoring", "ok"), comp("case", "ok"), comp("redis", "ok"), comp("postgres", "ok"),
              comp("kafka", "ok")]
    assert overall_status(all_ok) == "ok"
    assert overall_status(all_ok + [comp("feature", "unknown")]) == "ok"
    assert overall_status([*all_ok[:-1], comp("kafka", "down")]) == "down"          # critical down
    assert overall_status([*all_ok[:2], comp("redis", "ok"), comp("postgres", "ok"), comp("kafka", "ok"),
                           comp("realtime", "down")]) == "degraded"
    assert overall_status([comp("scoring", "down"), comp("case", "down"), comp("redis", "ok"),
                           comp("postgres", "ok"), comp("kafka", "ok")]) == "down"


def test_system_health_reports_each_dependency(tmp_path):
    urls = {"scoring": "http://scoring:8000", "case": "http://case:8000", "feature": "http://feature:8000"}

    def handler(request):
        if request.url.host == "feature":
            return httpx.Response(404)
        return httpx.Response(200, json={"status": "ok"})

    async def go():
        async with _http(handler) as c:
            return await system_health(urls, fakeredis.aioredis.FakeRedis(),
                                       f"sqlite:///{tmp_path / 'h.db'}", "127.0.0.1:1", http=c)

    report = _run(go())
    names = {s["name"]: s["status"] for s in report["services"]}
    assert names == {"scoring": "ok", "case": "ok", "feature": "unknown"}
    deps = {d["name"]: d["status"] for d in report["dependencies"]}
    assert deps["redis"] == "ok" and deps["postgres"] == "ok" and deps["kafka"] == "down"
    assert report["status"] == "down"                      # Kafka is critical
    assert report["consumer_lag"] == []
    json.dumps(report)                                     # JSON-serialisable


def test_prometheus_unset_and_unreachable_and_values():
    assert _run(prometheus_metrics(None)) == {"available": False, "reason": "PROMETHEUS_URL is not set"}

    def refuse(request):
        raise httpx.ConnectError("refused", request=request)

    async def down():
        async with _http(refuse) as c:
            return await prometheus_metrics("http://prom:9090", http=c)

    assert _run(down())["available"] is False

    def vector(request):
        q = request.url.params["query"]
        value = "NaN" if "decisions" in q else "0.0425"
        return httpx.Response(200, json={"status": "success",
                                         "data": {"resultType": "vector", "result": [{"value": [1, value]}]}})

    async def up():
        async with _http(vector) as c:
            return await prometheus_metrics("http://prom:9090/", http=c)

    m = _run(up())
    assert m["available"] is True
    assert m["values"]["p99_latency_ms"] == pytest.approx(0.0425)
    assert m["values"]["decisions_per_s"] is None          # NaN -> null, not a string
    json.dumps(m)


@pytest.fixture
def client():
    users = InMemoryUserStore()
    for n, r in (("vic", "viewer"),):
        users.add(n, f"pw-{n}-12345", r)

    async def health():
        return {"status": "degraded", "checked_at": 1, "services": [], "dependencies": [], "consumer_lag": []}

    c = TestClient(create_app(producer=InMemoryProducer(), redis=fakeredis.aioredis.FakeRedis(decode_responses=True),
                              users=users, health=health))
    t = c.post("/v1/auth/login", json={"username": "vic", "password": "pw-vic-12345"}).json()["access_token"]
    return c, {"Authorization": f"Bearer {t}"}


def test_health_route_requires_viewer_and_returns_report(client):
    c, hdr = client
    assert c.get("/v1/system/health").status_code == 401
    r = c.get("/v1/system/health", headers=hdr)
    assert r.status_code == 200 and r.json()["status"] == "degraded"


def test_metrics_route_unavailable_without_prometheus(client):
    c, hdr = client
    assert c.get("/v1/system/metrics").status_code == 401
    assert c.get("/v1/system/metrics", headers=hdr).json() == {"available": False,
                                                              "reason": "PROMETHEUS_URL is not set"}
