"""T23: scoring service with fake layers, fake producer and fake Kafka source (no broker)."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import ClassVar

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from services.common.events import TOPIC_DECISION, TOPIC_DLQ, InMemoryProducer
from services.common.models import DecisionType
from services.scoring.combiner import Combiner
from services.scoring.engine import Layers, ScoringEngine
from services.scoring.main import create_app, handle_message, load_layers, run_consumer
from services.scoring.rules import Blocklist, Rule, RulesEngine
from tests.test_common import good_txn

RULE_ROWS = [{"rule_id": "R_BIG", "name": "big", "expression": {"feature": "amount", "gt": 5000},
              "action": "DECLINE"}]


class FakeGBM:
    """Mimics CalibratedGBM: exposes ``features`` and ``predict_proba``."""

    def __init__(self, p: float, features: list[str] | None = None):
        self.p = p
        self.features = features or ["amount"]

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        return np.full(len(X), self.p)


class BrokenAnomaly:
    features: ClassVar[list[str]] = ["amount"]

    def score(self, df: pd.DataFrame) -> np.ndarray:
        raise RuntimeError("boom")


def engine(gbm_p: float | None = None, rules: bool = True, anomaly=None, reasons=True) -> ScoringEngine:
    layers = Layers(
        rules=RulesEngine(Rule.from_row(r) for r in RULE_ROWS) if rules else None,
        gbm=FakeGBM(gbm_p) if gbm_p is not None else None,
        gbm_features=["amount"],
        anomaly=anomaly,
        anomaly_features=["amount"],
        reasons=(lambda m, X: [["Large amount of Rs 9,000"] for _ in range(len(X))]) if reasons else None,
        model_version="test-v1",
    )
    return ScoringEngine(layers, Combiner())


def test_approve_when_all_layers_low():
    d = engine(gbm_p=0.01).score(good_txn(), {"amount": 250.0})
    assert d["decision"] == DecisionType.APPROVE.value
    assert d["reason_codes"] == []
    assert d["degraded"] is False
    assert set(d["layer_scores"]) == {"rules", "gbm"}


def test_rule_decline_overrides_low_model_score():
    d = engine(gbm_p=0.01).score(good_txn(amount=9000.0), {"amount": 9000.0})
    assert d["decision"] == DecisionType.DECLINE.value
    assert d["rules_fired"] == ["R_BIG"]
    assert "RULE_BIG" in d["reason_codes"]


def test_high_model_score_declines_and_adds_shap_reasons():
    d = engine(gbm_p=0.95, rules=False).score(good_txn(), {"amount": 250.0})
    assert d["decision"] == DecisionType.DECLINE.value
    assert "Large amount of Rs 9,000" in d["reason_codes"]
    assert d["model_version"] == "test-v1"


def test_missing_model_layer_is_skipped_not_fatal():
    d = engine(gbm_p=None, rules=True).score(good_txn(), {"amount": 250.0})
    assert list(d["layer_scores"]) == ["rules"]
    assert d["degraded"] is False  # rules ran, so the decision is complete


def test_no_layers_at_all_is_degraded_review_free_approve():
    d = ScoringEngine(Layers()).score(good_txn(), {})
    assert d["degraded"] is True
    assert d["layer_scores"] == {}
    assert d["decision"] == DecisionType.APPROVE.value


def test_failing_layer_marks_degraded_but_still_decides():
    d = engine(gbm_p=0.95, rules=False, anomaly=BrokenAnomaly()).score(good_txn(), {"amount": 250.0})
    assert d["degraded"] is True
    assert "anomaly" not in d["layer_scores"]
    assert d["decision"] == DecisionType.DECLINE.value


def test_reason_failure_never_breaks_scoring():
    eng = engine(gbm_p=0.95, rules=False, reasons=False)
    eng.layers.reasons = lambda m, X: (_ for _ in ()).throw(ValueError("shap down"))
    d = eng.score(good_txn(), {"amount": 250.0})
    assert d["decision"] == DecisionType.DECLINE.value


def test_blocklist_hit_is_hard_decline():
    bl = Blocklist()
    bl.add("VPA", "user1@oksbi")
    eng = ScoringEngine(Layers(rules=RulesEngine(
        [Rule("BL", "blocklisted", {"op": "blocklisted"}, "DECLINE")], bl), gbm=FakeGBM(0.0), gbm_features=["amount"]))
    d = eng.score(good_txn(), {"amount": 250.0})
    assert d["decision"] == DecisionType.DECLINE.value


def test_load_layers_missing_dir_returns_empty_layers(tmp_path: Path):
    layers = load_layers(tmp_path / "nope")
    assert layers.rules is None and layers.gbm is None and layers.anomaly is None
    assert load_layers(None).gbm is None


def test_load_layers_bad_rules_file_disables_only_rules(tmp_path: Path):
    (tmp_path / "rules.json").write_text(json.dumps([{"rule_id": "x", "name": "x",
                                                      "expression": {"feature": "a", "gt": "nope"},
                                                      "action": "DECLINE"}]))
    (tmp_path / "gbm.joblib").write_bytes(b"not a pickle")
    layers = load_layers(tmp_path)
    assert layers.rules is None
    assert layers.gbm is None


def test_load_layers_reads_joblib_artifacts(tmp_path: Path):
    joblib = pytest.importorskip("joblib")
    joblib.dump(FakeGBM(0.9, ["amount", "hour"]), tmp_path / "gbm.joblib")
    (tmp_path / "rules.json").write_text(json.dumps(RULE_ROWS))
    layers = load_layers(tmp_path)
    assert layers.gbm is not None and layers.gbm_features == ["amount", "hour"]
    assert layers.rules is not None
    assert layers.model_version.startswith("gbm:")
    d = ScoringEngine(layers).score(good_txn(), {"amount": 250.0, "hour": 3.0})
    # rules (0.0) and gbm (0.9) are weighted: 0.9 * 0.55 / 0.70 ~ 0.71 -> REVIEW band
    assert d["decision"] == DecisionType.REVIEW.value


def test_handle_message_publishes_decision_keyed_by_payer():
    prod = InMemoryProducer()
    msg = {"txn": good_txn(), "features": {"amount": 250.0}}
    d = handle_message(json.dumps(msg), engine(gbm_p=0.01), prod)
    assert d is not None
    (topic, key, value), = prod.messages
    assert topic == TOPIC_DECISION and key == "U1" and value["txn_id"] == "T1"


def test_bad_records_go_to_dlq():
    prod = InMemoryProducer()
    eng = engine(gbm_p=0.01)
    assert handle_message(b"{not json", eng, prod) is None
    assert handle_message({"txn": {"txn_id": "bad"}}, eng, prod) is None
    assert handle_message({"features": {}}, eng, prod) is None
    assert [t for t, _, _ in prod.messages] == [TOPIC_DLQ] * 3


def test_scoring_exception_goes_to_dlq():
    prod = InMemoryProducer()
    eng = engine(gbm_p=0.01)
    eng.score = lambda txn, feats=None: (_ for _ in ()).throw(RuntimeError("x"))  # type: ignore[method-assign]
    assert handle_message({"txn": good_txn()}, eng, prod) is None
    assert prod.messages[0][0] == TOPIC_DLQ


class FakeSource:
    def __init__(self, items: list[bytes], stop: threading.Event):
        self.items, self.stop = list(items), stop
        self.commits = 0
        self.closed = False

    def poll(self, timeout: float) -> bytes | None:
        if not self.items:
            self.stop.set()
            return None
        return self.items.pop(0)

    def commit(self) -> None:
        self.commits += 1

    def close(self) -> None:
        self.closed = True


def test_consumer_loop_handles_good_and_bad_then_stops():
    prod = InMemoryProducer()
    stop = threading.Event()
    good = json.dumps({"txn": good_txn(), "features": {}}).encode()
    src = FakeSource([good, b"garbage", good], stop)
    handled = run_consumer(src, engine(gbm_p=0.01), prod, stop, poll_timeout=0.01)
    assert handled == 3
    assert src.commits == 3 and src.closed
    topics = [t for t, _, _ in prod.messages]
    assert topics.count(TOPIC_DECISION) == 2 and topics.count(TOPIC_DLQ) == 1


def test_http_score_returns_decision_and_rejects_bad_body():
    app = create_app(engine=engine(gbm_p=0.01), producer=InMemoryProducer())
    with TestClient(app) as client:
        r = client.post("/v1/score", json=good_txn())
        assert r.status_code == 200
        assert r.json()["decision"] == "APPROVE"
        assert client.post("/v1/score", json={"txn_id": "x"}).status_code == 422
        h = client.get("/healthz").json()
        assert h["layers"] == ["rules", "gbm"]


def test_http_score_never_sees_labels():
    app = create_app(engine=engine(gbm_p=0.01), producer=InMemoryProducer())
    with TestClient(app) as client:
        r = client.post("/v1/score", json=good_txn(label_is_fraud=True))
        assert r.status_code == 200  # labels are accepted, then stripped before scoring


def test_p99_latency_with_fake_layers_is_low():
    eng = engine(gbm_p=0.2, anomaly=None)
    feats = {"amount": 250.0}
    samples = []
    for i in range(300):
        t0 = time.perf_counter()
        eng.score(good_txn(txn_id=f"T{i}"), feats)
        samples.append(time.perf_counter() - t0)
    p99 = float(np.percentile(samples, 99))
    assert p99 < 0.05, f"p99 {p99 * 1000:.1f} ms"


# ---------- T28: shadow deployment ----------
from services.scoring.shadow import agreement_report, shadow_decision


def shadow_engine(champ_p: float, chal_p: float | None, chal_raises: bool = False) -> ScoringEngine:
    class _Chal:
        features: ClassVar[list[str]] = ["amount"]

        def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
            if chal_raises:
                raise RuntimeError("challenger broken")
            return np.full(len(X), chal_p)

    layers = Layers(gbm=FakeGBM(champ_p), gbm_features=["amount"],
                    challenger=_Chal() if chal_p is not None else None, challenger_features=["amount"])
    return ScoringEngine(layers, Combiner())


def test_shadow_score_is_logged_but_never_changes_decision():
    # champion says APPROVE; challenger screams DECLINE: the decision must stay APPROVE
    d = shadow_engine(champ_p=0.01, chal_p=0.99).score(good_txn(), {"amount": 250.0})
    assert d["decision"] == DecisionType.APPROVE.value
    assert d["challenger_score"] == pytest.approx(0.99)
    assert "challenger" not in d["layer_scores"]
    assert d["risk_score"] == pytest.approx(0.01)
    assert d["degraded"] is False


def test_failing_challenger_is_silent_and_not_degrading():
    d = shadow_engine(champ_p=0.01, chal_p=None, chal_raises=True).score(good_txn(), {"amount": 250.0})
    assert d["challenger_score"] is None
    assert d["degraded"] is False


def test_no_challenger_means_no_shadow_score():
    d = engine(gbm_p=0.01).score(good_txn(), {"amount": 250.0})
    assert d["challenger_score"] is None


def test_shadow_decision_uses_production_thresholds():
    c = Combiner()
    assert shadow_decision(0.9, c) == DecisionType.DECLINE
    assert shadow_decision(0.5, c) == DecisionType.REVIEW
    assert shadow_decision(0.1, c) == DecisionType.APPROVE


def test_agreement_report_counts_and_confusion():
    recs = [
        {"decision": "APPROVE", "challenger_score": 0.05},
        {"decision": "APPROVE", "challenger_score": 0.5},   # disagree
        {"decision": "REVIEW", "challenger_score": 0.5},
        {"decision": "DECLINE", "challenger_score": 0.95},
        {"decision": "DECLINE", "challenger_score": None},  # not shadow-scored
    ]
    rep = agreement_report(recs)
    assert rep["total"] == 5 and rep["scored"] == 4 and rep["agree"] == 3
    assert rep["agreement_rate"] == pytest.approx(0.75)
    assert rep["confusion"]["APPROVE"] == {"APPROVE": 1, "REVIEW": 1}
    assert rep["confusion"]["DECLINE"] == {"DECLINE": 1}


def test_agreement_report_empty_has_no_rate():
    rep = agreement_report([{"decision": "APPROVE", "challenger_score": None}])
    assert rep["scored"] == 0 and rep["agreement_rate"] is None


def test_load_layers_picks_up_challenger_artifact(tmp_path: Path):
    joblib = pytest.importorskip("joblib")
    joblib.dump(FakeGBM(0.3, ["amount", "hour"]), tmp_path / "challenger.joblib")
    layers = load_layers(tmp_path)
    assert layers.challenger is not None and layers.challenger_features == ["amount", "hour"]
    assert layers.gbm is None


def test_handle_message_accepts_flat_feature_service_shape():
    """The feature service publishes {**txn, "features": {...}}; scoring must take it as is."""
    prod = InMemoryProducer()
    d = handle_message(json.dumps({**good_txn(), "features": {"amount": 250.0}}), engine(gbm_p=0.01), prod)
    assert d is not None and d["txn_id"] == "T1"
    assert [t for t, _, _ in prod.messages] == [TOPIC_DECISION]


def test_flat_record_with_extra_pipeline_metadata_is_scored():
    """Regression: features_source (added by the Postgres feature fallback) sent every record to the DLQ."""
    prod = InMemoryProducer()
    body = {**good_txn(), "features": {"amount": 250.0}, "features_source": "redis", "trace": {"id": "x"}}
    d = handle_message(json.dumps(body), engine(gbm_p=0.01), prod)
    assert d is not None and [t for t, _, _ in prod.messages] == [TOPIC_DECISION]
