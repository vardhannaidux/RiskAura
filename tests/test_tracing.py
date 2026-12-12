import json

import fakeredis
import pytest
import sqlalchemy as sa
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from services.common import tracing
from services.common.events import InMemoryProducer
from services.feature.features import OnlineFeatureStore
from services.feature.main import FeatureProcessor
from services.scoring.engine import Layers, ScoringEngine
from services.scoring.ledger import DecisionLedger, Processed
from services.scoring.main import handle_message
from tests.test_scoring_service import good_txn

EXPORTER = InMemorySpanExporter()


def make_txn(i: int = 1) -> dict:
    return {"txn_id": f"T{i:04d}", "event_time": 1_700_000_000_000 + i * 1000, "payer_id": "U1",
            "payer_vpa": "u1@bank", "payee_id": "M9", "payee_vpa": "m9@bank", "payee_type": "MERCHANT",
            "amount": 250.0, "txn_type": "P2P", "channel": "APP", "device_id": "D1", "lat": 12.97,
            "lon": 77.59, "pin_attempts": 1}


@pytest.fixture(autouse=True)
def _spans():
    tracing.setup_tracing("test", exporter=EXPORTER)  # global provider is set once per process
    EXPORTER.clear()
    yield
    EXPORTER.clear()


def test_no_endpoint_means_no_exporter_and_no_headers(monkeypatch):
    # The global provider is process-wide and set by the autouse fixture; without an endpoint
    # setup_tracing must do nothing and inject() must add no headers outside a span.
    monkeypatch.delenv(tracing.ENDPOINT_ENV, raising=False)
    assert tracing.setup_tracing("svc", endpoint="") is None
    assert tracing.inject_headers() == {}
    with tracing.span("outside any request"):
        pass


def test_inject_and_extract_share_the_trace_id():
    with tracing.span("producer") as parent:
        headers = tracing.inject_headers()
        trace_id = parent.get_span_context().trace_id
    assert "traceparent" in headers
    ctx = tracing.extract_context({k: v.encode() for k, v in headers.items()})
    with tracing.span("consumer", context=ctx) as child:
        assert child.get_span_context().trace_id == trace_id
    assert tracing.extract_context(None) is None


def test_kafka_header_helpers_roundtrip():
    pairs = tracing.kafka_headers({"traceparent": "00-abc-def-01"})
    assert pairs == [("traceparent", b"00-abc-def-01")]
    assert tracing.headers_from_kafka(pairs) == {"traceparent": b"00-abc-def-01"}
    assert tracing.headers_from_kafka(None) == {}


def test_feature_processor_joins_the_gateway_trace():
    producer = InMemoryProducer()
    proc = FeatureProcessor(OnlineFeatureStore(fakeredis.FakeRedis(decode_responses=True)), producer)
    txn = make_txn(1)
    gateway = {"traceparent": "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"}
    raw = json.dumps(txn).encode()
    assert proc.handle(raw, headers={k: v.encode() for k, v in gateway.items()}) == "ok"
    names = {s.name: s for s in EXPORTER.get_finished_spans()}
    assert {"feature.handle", "feature.compute"} <= set(names)
    assert names["feature.handle"].context.trace_id == int("0af7651916cd43dd8448eb211c80319c", 16)
    out_headers = producer.headers[-1]
    assert out_headers["traceparent"].split("-")[1] == "0af7651916cd43dd8448eb211c80319c"


class _StubEngine:
    def score(self, txn, feats):
        return {"txn_id": txn["txn_id"], "payer_id": txn["payer_id"], "decision": "APPROVE", "degraded": False}


def test_scoring_publishes_decision_with_trace_headers():
    producer = InMemoryProducer()
    trace_id = "0af7651916cd43dd8448eb211c80319c"
    headers = {"traceparent": f"00-{trace_id}-b7ad6b7169203331-01"}
    body = {"txn": good_txn(), "features": {"amount": 250.0}}
    engine = ScoringEngine(Layers())
    decision = handle_message(json.dumps(body), engine, producer, headers=headers)
    assert decision is not None
    assert producer.headers[-1]["traceparent"].split("-")[1] == trace_id
    names = {s.name: s for s in EXPORTER.get_finished_spans()}
    assert names["scoring.score"].context.trace_id == int(trace_id, 16)


def test_database_commit_is_a_child_span(tmp_path):
    eng = sa.create_engine(f"sqlite:///{tmp_path / 'd.db'}")
    led = DecisionLedger(eng)
    led.create_all()
    with tracing.span("scoring.score") as parent:
        led.commit([Processed("t", 0, 0, {"txn_id": "X", "payer_id": "P", "decided_at": 1_767_225_600_000,
                                          "decision": "APPROVE", "risk_score": 0.1, "layer_scores": {},
                                          "reason_codes": [], "rules_fired": [], "model_version": "v",
                                          "degraded": False, "latency_ms": 1.0})])
        parent_id = parent.get_span_context().span_id
    db = next(s for s in EXPORTER.get_finished_spans() if s.name == "db.decisions.commit")
    assert db.parent.span_id == parent_id
    assert db.attributes["records"] == 1
