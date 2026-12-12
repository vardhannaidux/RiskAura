import threading

from services.common.events import TOPIC_DECISION, InMemoryProducer
from services.common.kafka_commit import commit_with_retry
from services.scoring.engine import Layers, ScoringEngine
from services.scoring.main import run_consumer
from tests.test_common import good_txn


def test_commit_retries_then_succeeds():
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise RuntimeError("NOT_COORDINATOR")

    assert commit_with_retry(flaky, attempts=5, backoff_s=0.001)
    assert len(calls) == 3


def test_commit_gives_up_without_raising():
    def broken():
        raise RuntimeError("broker down")

    assert commit_with_retry(broken, attempts=2, backoff_s=0.001) is False


class FlakySource:
    """Two records; every commit fails twice before it works (a broker restart in miniature)."""

    def __init__(self, stop: threading.Event):
        import json
        self.items = [json.dumps({"txn": good_txn(), "features": {}}),
                      json.dumps({"txn": {**good_txn(), "txn_id": "T2"}, "features": {}})]
        self.stop, self.fails, self.commits = stop, 0, 0

    def poll(self, timeout):
        if not self.items:
            self.stop.set()
            return None
        return self.items.pop(0)

    def commit(self):
        if self.fails < 2:
            self.fails += 1
            raise RuntimeError("Commit failed: Broker: Not coordinator")
        self.fails = 0
        self.commits += 1

    def close(self):
        pass


def test_scoring_consumer_survives_commit_failures():
    stop = threading.Event()
    src, prod = FlakySource(stop), InMemoryProducer()
    assert run_consumer(src, ScoringEngine(Layers()), prod, stop, poll_timeout=0.01) == 2
    assert [v["txn_id"] for t, _, v in prod.messages if t == TOPIC_DECISION] == ["T1", "T2"]
    assert src.commits == 2


def test_scoring_healthz_reports_dead_consumer():
    from fastapi.testclient import TestClient

    from services.scoring.main import create_app

    class DeadThread:
        def is_alive(self):
            return False

    app = create_app(engine=ScoringEngine(Layers()), producer=InMemoryProducer())
    with TestClient(app) as c:
        assert c.get("/healthz").json()["consumer"] is None      # consumer disabled: healthy
        app.state.runtime["worker"] = DeadThread()
        r = c.get("/healthz")
        assert r.status_code == 503 and r.json()["status"] == "consumer stopped"
