import pytest
from fastapi.testclient import TestClient

ORIGIN = "http://localhost:5173"


def _apps():
    from services.case.main import create_app as case_app
    from services.common.events import InMemoryProducer
    from services.gateway.main import create_app as gateway_app
    from services.scoring.engine import Layers, ScoringEngine
    from services.scoring.main import create_app as scoring_app
    from simulator.api import create_app as attack_app

    return {
        "gateway": gateway_app(producer=InMemoryProducer(), redis=object()),
        "case": case_app(),
        "scoring": scoring_app(engine=ScoringEngine(Layers()), producer=InMemoryProducer()),
        "attack": attack_app(producer=InMemoryProducer()),
    }


@pytest.mark.parametrize("name", ["gateway", "case", "scoring", "attack"])
def test_dashboard_origin_may_call_the_api(name):
    c = TestClient(_apps()[name])
    r = c.options("/healthz", headers={"Origin": ORIGIN, "Access-Control-Request-Method": "POST",
                                       "Access-Control-Request-Headers": "authorization,content-type"})
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == ORIGIN


def test_unknown_origin_is_not_allowed():
    c = TestClient(_apps()["gateway"])
    r = c.options("/healthz", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in r.headers
