import json
import threading
import time
import uuid

import pytest
import redis
from sqlalchemy import text
from starlette.websockets import WebSocketDisconnect

from crm_messaging.envelope import Envelope
from crm_messaging.idempotency import IdempotentExecutor
from notification_service.adapters.inbound.http import api as ws_api
from notification_service.adapters.outbound.delivery import channel
from notification_service.entrypoints.worker import make_handler

USER = uuid.uuid4()
OTHER = uuid.uuid4()


def lead_assigned(user=USER, by=OTHER) -> Envelope:
    return Envelope(
        event_type="LeadAssigned",
        producer="crm",
        correlation_id="c-1",
        payload={
            "lead_id": str(uuid.uuid4()),
            "lead": {"company_name": "Kaya Unlu"},
            "assigned_to": {"user_id": str(user), "full_name": "Ayşe", "email": "ayse@firma.com"},
            "assigned_by": {"user_id": str(by), "full_name": "Can"},
        },
    )


def deliver(app, envelope) -> bool:
    container = app.state.container
    return IdempotentExecutor(container.session_factory, "notification.lead-assigned").run(
        envelope, make_handler(container)
    )


def auth(token, user=USER):
    return {"Authorization": f"Bearer {token(user)}"}


def test_event_creates_notification_and_email_once(app, client, token):
    envelope = lead_assigned()
    assert deliver(app, envelope) is True
    assert deliver(app, envelope) is False  # aynı mesaj tekrar işlenmez
    body = client.get("/api/v1/notifications", headers=auth(token)).json()
    assert body["total"] == 1 and body["items"][0]["title"] == "Yeni lead atandı: Kaya Unlu"
    with app.state.container.engine.connect() as conn:
        emails = conn.execute(text("SELECT recipient_email, status FROM email_deliveries")).all()
    assert emails == [("ayse@firma.com", "pending")]
    other = client.get("/api/v1/notifications", headers=auth(token, OTHER)).json()
    assert other["total"] == 0  # başkasının bildirimi görünmez


def test_read_flags(app, client, token):
    deliver(app, lead_assigned())
    deliver(app, lead_assigned())
    assert client.get("/api/v1/notifications/unread-count", headers=auth(token)).json() == {
        "count": 2
    }
    first = client.get("/api/v1/notifications", headers=auth(token)).json()["items"][0]
    r = client.post(f"/api/v1/notifications/{first['id']}/read", headers=auth(token, OTHER))
    assert r.status_code == 404  # başkasının bildirimi
    assert (
        client.post(f"/api/v1/notifications/{first['id']}/read", headers=auth(token)).status_code
        == 204
    )
    assert (
        client.get("/api/v1/notifications?unread_only=true", headers=auth(token)).json()["total"]
        == 1
    )
    assert client.post("/api/v1/notifications/read-all", headers=auth(token)).status_code == 204
    assert client.get("/api/v1/notifications/unread-count", headers=auth(token)).json() == {
        "count": 0
    }
    assert client.get("/api/v1/notifications").status_code == 401


def test_push_happens_only_after_commit(app):
    pubsub = redis.Redis.from_url(app.state.container.settings.redis_url).pubsub()
    pubsub.subscribe(channel(USER))
    pubsub.get_message(timeout=1)  # abonelik onayı
    deliver(app, lead_assigned())
    message = pubsub.get_message(timeout=2)
    assert message and json.loads(message["data"])["data"]["title"] == "Yeni lead atandı: Kaya Unlu"
    container = app.state.container

    def boom(envelope, session):
        make_handler(container)(envelope, session)
        raise RuntimeError("geçici")

    with pytest.raises(RuntimeError):
        IdempotentExecutor(container.session_factory, "x").run(lead_assigned(), boom)
    assert pubsub.get_message(timeout=1) is None  # rollback olan bildirim push edilmez


def test_websocket_auth_and_live_delivery(app, client, token):
    origin = {"origin": "http://localhost:8080"}
    with client.websocket_connect("/ws", headers=origin) as ws:
        ws.send_json({"type": "auth", "token": token(USER)})
        assert ws.receive_json() == {"type": "auth_ok", "unread_count": 0}
        time.sleep(0.3)  # abonelik kurulsun
        threading.Thread(target=deliver, args=(app, lead_assigned())).start()
        pushed = ws.receive_json()
        assert pushed["type"] == "notification" and pushed["data"]["type"] == "lead_assigned"


def test_websocket_rejects_bad_origin_and_bad_token(client, token, monkeypatch):
    with (
        pytest.raises(WebSocketDisconnect) as exc,
        client.websocket_connect("/ws", headers={"origin": "https://kotu.example"}) as ws,
    ):
        ws.receive_json()
    assert exc.value.code == 1008
    with client.websocket_connect("/ws", headers={"origin": "http://localhost:8080"}) as ws:
        ws.send_json({"type": "auth", "token": "sahte"})
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
        assert exc.value.code == 1008
    monkeypatch.setattr(ws_api, "AUTH_TIMEOUT", 0.2)
    with client.websocket_connect("/ws", headers={"origin": "http://localhost:8080"}) as ws:
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()  # 5 sn (testte 0,2 sn) içinde auth gelmedi
        assert exc.value.code == 1008


def test_websocket_closes_with_4401_when_token_expires(client, token):
    from datetime import timedelta

    with client.websocket_connect("/ws", headers={"origin": "http://localhost:8080"}) as ws:
        ws.send_json({"type": "auth", "token": token(USER, ttl=timedelta(seconds=2))})
        assert ws.receive_json()["type"] == "auth_ok"
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
        assert exc.value.code == 4401
