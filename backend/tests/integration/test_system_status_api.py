"""Sistem durumu uç noktası: gerçek RabbitMQ Management API (crm_test vhost)."""

from __future__ import annotations

import time

import httpx
import pika

from crm.entrypoints.cli import DEMO_DOMAIN
from crm.platform.system_status import (
    HttpHealthProbe,
    RabbitManagementClient,
    SystemStatusService,
)

PASSWORD = "Demo-Parola-2026"
RABBIT_API = "http://localhost:15672/api"
QUEUE = "notification.lead-assigned"


def login(client, who):
    body = {"email": f"{who}@{DEMO_DOMAIN}", "password": PASSWORD}
    r = client.post("/api/v1/auth/login", json=body)
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_system_status_reports_down_service_and_dlq_count(app, client, amqp, amqp_url):
    http = httpx.Client(timeout=2)
    container = app.state.container
    container.__dict__["system_status"] = SystemStatusService(
        HttpHealthProbe(http),
        RabbitManagementClient(http, RABBIT_API, amqp_url),
        [("pdf-api", "http://127.0.0.1:9/health/ready")],  # kapalı servis
        container.clock,
    )
    channel = amqp.channel()
    for _ in range(2):
        channel.basic_publish("", f"{QUEUE}.dlq", b"{}", pika.BasicProperties(delivery_mode=2))
    channel.close()

    manager = client.get("/api/v1/admin/system-status", headers=login(client, "can.demir"))
    assert manager.status_code == 403
    started = time.monotonic()
    r = client.get("/api/v1/admin/system-status", headers=login(client, "admin"))
    assert r.status_code == 200
    assert time.monotonic() - started < 5
    body = r.json()
    services = {s["name"]: s for s in body["services"]}
    assert services["crm-api"]["status"] == "up"
    assert services["pdf-api"]["status"] == "down" and services["pdf-api"]["error"] == "unreachable"
    assert body["broker"]["status"] == "up"
    queue = next(q for q in body["broker"]["queues"] if q["name"] == QUEUE)
    deadline = time.monotonic() + 10  # Management API istatistikleri birkaç sn gecikebilir
    while queue["dlq_messages"] != 2 and time.monotonic() < deadline:
        time.sleep(1)
        body = client.get("/api/v1/admin/system-status", headers=login(client, "admin")).json()
        queue = next(q for q in body["broker"]["queues"] if q["name"] == QUEUE)
    assert queue["dlq_messages"] == 2
