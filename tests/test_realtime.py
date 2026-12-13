import asyncio

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from services.common.auth import create_token
from services.common.events import TOPIC_ALERTS, TOPIC_DECISION
from services.realtime.main import Hub, create_app


def fake_source(items, delay=0.05):
    async def src():
        await asyncio.sleep(delay)
        for it in items:
            yield it
            await asyncio.sleep(0.01)
        await asyncio.sleep(3600)
    return src


def test_hub_routes_by_topic_and_drops_oldest():
    hub = Hub()
    a, b = hub.subscribe({TOPIC_DECISION}, size=2), hub.subscribe({TOPIC_ALERTS})
    assert hub.publish(TOPIC_DECISION, {"n": 1}) == 1
    hub.publish(TOPIC_DECISION, {"n": 2})
    hub.publish(TOPIC_DECISION, {"n": 3})
    assert a.queue.qsize() == 2 and a.dropped == 1 and b.queue.empty()
    assert '"n": 2' in a.queue.get_nowait()
    hub.unsubscribe(a)
    assert hub.publish(TOPIC_DECISION, {"n": 4}) == 0


def test_websocket_receives_decisions_and_alerts():
    items = [(TOPIC_DECISION, {"txn_id": "T1", "decision": "DECLINE"}),
             (TOPIC_ALERTS, {"alert_id": "A1", "kind": "MULE_RING"})]
    app = create_app(source=fake_source(items, delay=0.3))
    tok = create_token("vic", "viewer")
    with TestClient(app) as c, c.websocket_connect(f"/ws?token={tok}") as ws:
        got = [ws.receive_json(), ws.receive_json()]
    assert got[0] == {"topic": TOPIC_DECISION, "data": {"txn_id": "T1", "decision": "DECLINE"}}
    assert got[1]["topic"] == TOPIC_ALERTS


def test_topic_filter():
    items = [(TOPIC_DECISION, {"txn_id": "T1"}), (TOPIC_ALERTS, {"alert_id": "A1"})]
    app = create_app(source=fake_source(items, delay=0.3))
    tok = create_token("vic", "viewer")
    with TestClient(app) as c, c.websocket_connect(f"/ws?token={tok}&topics={TOPIC_ALERTS}") as ws:
        assert ws.receive_json()["topic"] == TOPIC_ALERTS


@pytest.mark.parametrize("path", ["/ws", "/ws?token=garbage"])
def test_rejects_missing_or_bad_token(path):
    with TestClient(create_app(source=fake_source([]))) as c, pytest.raises(WebSocketDisconnect), \
            c.websocket_connect(path):
        pass


def test_rejects_unknown_topics():
    tok = create_token("vic", "viewer")
    with TestClient(create_app(source=fake_source([]))) as c, pytest.raises(WebSocketDisconnect), \
            c.websocket_connect(f"/ws?token={tok}&topics=secret"):
        pass


def test_idle_socket_gets_heartbeats(monkeypatch):
    """With no traffic the server still sends a heartbeat, so clients can tell idle from dead."""
    import services.realtime.main as rt

    monkeypatch.setattr(rt, "HEARTBEAT_S", 0.2)
    app = create_app(source=fake_source([], delay=0.01))
    tok = create_token("vic", "viewer")
    with TestClient(app) as c, c.websocket_connect(f"/ws?token={tok}") as ws:
        msg = ws.receive_json()
    assert msg["topic"] == "heartbeat" and isinstance(msg["data"]["ts"], int)
