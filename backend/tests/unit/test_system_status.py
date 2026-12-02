"""Sistem durumu: health probe ve RabbitMQ Management eşlemesi (rest.md §2.12)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import httpx
import pytest

from crm.platform.system_status import (
    HttpHealthProbe,
    RabbitManagementClient,
    SystemStatusService,
    parse_targets,
)
from crm.shared.domain.access import Actor, Role
from crm.shared.domain.errors import PermissionDenied


def client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler), timeout=2)


def test_probe_results():
    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host == "slow":
            raise httpx.ReadTimeout("timeout", request=request)
        if host == "gone":
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(200 if host == "ok" else 503)

    probe = HttpHealthProbe(client(handler))
    up = probe.check("a", "http://ok/health/ready")
    assert up.status == "up" and up.latency_ms is not None
    assert probe.check("b", "http://bad/health/ready").error == "http_503"
    assert probe.check("c", "http://slow/health/ready").error == "timeout"
    assert probe.check("d", "http://gone/health/ready").error == "unreachable"


def test_broker_maps_main_and_dead_letter_counts():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"], seen["auth"] = request.url.raw_path, request.headers["authorization"]
        return httpx.Response(
            200,
            json=[
                {"name": "pdf.quote-created", "messages": 3, "consumers": 0},
                {"name": "pdf.quote-created.dlq", "messages": 2, "consumers": 0},
                {"name": "pdf.quote-created.retry", "messages": 9, "consumers": 0},
            ],
        )

    status = RabbitManagementClient(
        client(handler), "http://rabbit/api", "amqp://crm:s3cret@rabbit:5672/%2F"
    ).status()
    assert status.status == "up"
    assert seen["path"].startswith(b"/api/queues/%2F")
    assert seen["auth"].startswith("Basic ")
    pdf = next(q for q in status.queues if q.name == "pdf.quote-created")
    assert (pdf.messages, pdf.consumers, pdf.dlq_messages) == (3, 0, 2)
    other = next(q for q in status.queues if q.name == "crm.lead-assigned")
    assert (other.messages, other.dlq_messages) == (0, 0)
    assert all(not q.name.endswith((".dlq", ".retry")) for q in status.queues)


def test_broker_down():
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    url = "amqp://a:b@r/x"
    status = RabbitManagementClient(client(handler), "http://rabbit/api", url).status()
    assert status.status == "down" and status.queues == []


class Clock:
    def now(self):
        return datetime(2026, 12, 2, 9, 0, tzinfo=UTC)


def test_service_requires_settings_manage_and_lists_crm_first():
    probe = HttpHealthProbe(client(lambda r: httpx.Response(200)))
    broker = RabbitManagementClient(
        client(lambda r: httpx.Response(200, json=[])), "http://rabbit/api", "amqp://a:b@r/x"
    )
    service = SystemStatusService(probe, broker, parse_targets("pdf-api=http://pdf/h, x"), Clock())
    with pytest.raises(PermissionDenied):
        service(Actor(uuid.uuid4(), Role.MANAGER, None, frozenset({"users.read"})))
    result = service(Actor(uuid.uuid4(), Role.ADMIN, None, frozenset({"settings.manage"})))
    assert [s.name for s in result.services] == ["crm-api", "pdf-api"]
    assert result.broker.status == "up"
