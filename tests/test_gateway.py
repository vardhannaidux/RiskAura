import fakeredis.aioredis
import httpx
import pytest
from fastapi.testclient import TestClient

from services.common.auth import InMemoryUserStore
from services.common.events import TOPIC_DLQ, TOPIC_RAW, InMemoryProducer
from services.common.ratelimit import TokenBucketLimiter
from services.gateway.main import create_app
from tests.test_common import good_txn


def make(scorer=None, limiter=None):
    prod = InMemoryProducer()
    users = InMemoryUserStore()
    users.add("ana", "pw-ana-123", "analyst")
    users.add("vic", "pw-vic-123", "viewer")

    async def ok_scorer(txn):
        return {"txn_id": txn["txn_id"], "payer_id": txn["payer_id"], "decided_at": 1, "decision": "APPROVE",
                "risk_score": 0.01, "layer_scores": {"rules": 0.0}, "reason_codes": [], "rules_fired": [],
                "model_version": "test", "degraded": False, "latency_ms": 1.0}

    app = create_app(producer=prod, redis=fakeredis.aioredis.FakeRedis(decode_responses=True),
                     scorer=scorer or ok_scorer, users=users, limiter=limiter)
    client = TestClient(app)
    tok = client.post("/v1/auth/login", json={"username": "ana", "password": "pw-ana-123"}).json()["access_token"]
    return client, prod, {"Authorization": f"Bearer {tok}"}


def test_login_rejects_bad_password():
    c, _, _ = make()
    assert c.post("/v1/auth/login", json={"username": "ana", "password": "nope"}).status_code == 401
    assert c.post("/v1/auth/login", json={"username": "ghost", "password": "nope"}).status_code == 401


def test_ingest_and_idempotency():
    c, prod, h = make()
    r1 = c.post("/v1/transactions", json=good_txn(), headers=h)
    r2 = c.post("/v1/transactions", json=good_txn(), headers=h)
    assert r1.status_code == 202 and r2.status_code == 200 and r2.json()["status"] == "duplicate"
    raw = prod.on(TOPIC_RAW)
    assert len(raw) == 1
    assert [k for t, k, _ in prod.messages if t == TOPIC_RAW] == ["U1"]   # keyed by payer


def test_labels_never_reach_kafka():
    c, prod, h = make()
    c.post("/v1/transactions", json=good_txn(label_is_fraud=True, label_scenario="x"), headers=h)
    assert "label_is_fraud" not in prod.on(TOPIC_RAW)[0]


def test_malformed_goes_to_dlq():
    c, prod, h = make()
    assert c.post("/v1/transactions", json=good_txn(amount=-1), headers=h).status_code == 422
    assert c.post("/v1/transactions", content=b"{not json", headers={**h, "content-type": "application/json"}
                  ).status_code == 422
    dlq = prod.on(TOPIC_DLQ)
    assert [d["reason"] for d in dlq] == ["schema", "json"]
    assert prod.on(TOPIC_RAW) == []


def test_viewer_cannot_ingest():
    c, _, _ = make()
    tok = c.post("/v1/auth/login", json={"username": "vic", "password": "pw-vic-123"}).json()["access_token"]
    assert c.post("/v1/transactions", json=good_txn(), headers={"Authorization": f"Bearer {tok}"}
                  ).status_code == 403


def test_sync_score_and_duplicate_returns_cached():
    c, _, h = make()
    d1 = c.post("/v1/score", json=good_txn(txn_id="S1"), headers=h).json()
    d2 = c.post("/v1/score", json=good_txn(txn_id="S1"), headers=h).json()
    assert d1["decision"] == "APPROVE" and d2["duplicate"] is True and d2["decision"] == "APPROVE"


def test_scoring_down_fails_safe_to_review():
    async def broken(_):
        raise httpx.ConnectError("down")

    c, _, h = make(scorer=broken)
    d = c.post("/v1/score", json=good_txn(txn_id="S2"), headers=h).json()
    assert d["decision"] == "REVIEW" and d["degraded"] is True


def test_rate_limit():
    c, _, h = make(limiter=TokenBucketLimiter(rate_per_second=0.001, burst=3))
    # login already used one token
    codes = [c.post("/v1/transactions", json=good_txn(txn_id=f"R{i}"), headers=h).status_code for i in range(4)]
    assert codes[-1] == 429


@pytest.mark.parametrize("path", ["/healthz", "/metrics"])
def test_ops_endpoints(path):
    c, _, _ = make()
    assert c.get(path).status_code == 200


class _DownRedis:
    """Every call fails the way redis-py does when the server is unreachable."""

    def __getattr__(self, name):
        async def fail(*a, **k):
            import redis.exceptions
            raise redis.exceptions.ConnectionError("connection refused")
        return fail


@pytest.mark.parametrize("path", ["/v1/transactions", "/v1/score"])
def test_redis_down_returns_503_and_nothing_is_produced(path):
    prod = InMemoryProducer()
    users = InMemoryUserStore()
    users.add("ana", "pw-ana-123", "analyst")
    c = TestClient(create_app(producer=prod, redis=_DownRedis(), users=users), raise_server_exceptions=False)
    tok = c.post("/v1/auth/login", json={"username": "ana", "password": "pw-ana-123"}).json()["access_token"]
    r = c.post(path, json=good_txn(), headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 503 and r.headers["Retry-After"] == "2"
    assert prod.on(TOPIC_RAW) == []


def test_kafka_queue_full_returns_503():
    class FullProducer(InMemoryProducer):
        def produce(self, topic, key, value):
            raise BufferError("Local: Queue full")

    users = InMemoryUserStore()
    users.add("ana", "pw-ana-123", "analyst")
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    c = TestClient(create_app(producer=FullProducer(), redis=redis, users=users), raise_server_exceptions=False)
    tok = c.post("/v1/auth/login", json={"username": "ana", "password": "pw-ana-123"}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    assert c.post("/v1/transactions", json=good_txn(), headers=h).status_code == 503
    # the idempotency claim was released, so a retry is not reported as a duplicate
    assert c.post("/v1/transactions", json=good_txn(), headers=h).status_code == 503
