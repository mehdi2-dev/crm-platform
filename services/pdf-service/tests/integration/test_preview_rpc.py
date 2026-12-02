"""Önizleme RPC uçtan uca: CRM istemcisi ↔ pdf-rpc sunucusu (ADR-0026)."""

from __future__ import annotations

import json
import threading
import time
import uuid

import pytest

from crm_messaging.rpc import CircuitBreaker, RpcClient, RpcUnavailable
from crm_messaging.topology import PDF_RPC_EXCHANGE
from pdf_service.adapters.outbound.rendering import WeasyRenderer
from pdf_service.adapters.outbound.rpc_server import QUEUE, ROUTING_KEY, PreviewRpcServer
from pdf_service.application.use_cases import render_preview


@pytest.fixture
def server(amqp_url):
    renderer = WeasyRenderer()
    srv = PreviewRpcServer(amqp_url, lambda quote: render_preview(renderer, quote))
    stop = threading.Event()
    thread = threading.Thread(target=srv.run, args=(stop,), daemon=True)
    thread.start()
    assert srv.ready.wait(10)
    yield srv
    stop.set()
    thread.join(10)


def _client(amqp_url, **kwargs) -> RpcClient:
    return RpcClient(amqp_url, PDF_RPC_EXCHANGE, ROUTING_KEY, **kwargs)


def _request(quote) -> bytes:
    return json.dumps({"quote": quote, "requested_by": {"user_id": str(uuid.uuid4())}}).encode()


def test_preview_roundtrip(server, amqp_url, make_quote):
    reply = _client(amqp_url).call(
        _request(make_quote(uuid.uuid4())), message_type="RenderQuotePreview", correlation_id="c-1"
    )
    assert reply.content_type == "application/pdf"
    assert reply.headers["x-rpc-status"] == "ok"
    assert reply.body.startswith(b"%PDF")


def test_invalid_request_returns_error(server, amqp_url):
    with pytest.raises(RpcUnavailable) as exc:
        _client(amqp_url).call(b"{}", message_type="RenderQuotePreview", correlation_id=None)
    assert exc.value.reason == "remote_error"


def _wait_until_queue_gone(amqp_url: str, timeout: float = 10.0) -> None:
    """Önceki testin sunucusu kapanınca RabbitMQ auto-delete kuyruğu asenkron siler;
    "sunucu kapalı" durumu kuyruğun gerçekten yok olmasıyla başlar."""
    import pika

    from crm_messaging.connection import connect

    deadline = time.monotonic() + timeout
    connection = connect(amqp_url, name="pytest-rpc-check")
    try:
        while time.monotonic() < deadline:
            channel = connection.channel()
            try:
                channel.queue_declare(QUEUE, passive=True)
            except pika.exceptions.ChannelClosedByBroker:
                return  # 404: kuyruk yok
            channel.close()
            time.sleep(0.2)
        raise AssertionError("RPC kuyruğu silinmedi")
    finally:
        connection.close()


def test_server_down_fails_fast_and_opens_circuit(amqp_url, make_quote):
    """Sunucu yokken auto-delete kuyruk da yoktur: mandatory yayın hemen geri döner."""
    _wait_until_queue_gone(amqp_url)
    client = _client(amqp_url, timeout=5, breaker=CircuitBreaker(failure_threshold=2))
    body = _request(make_quote(uuid.uuid4()))
    started = time.monotonic()
    for _ in range(2):
        with pytest.raises(RpcUnavailable) as exc:
            client.call(body, message_type="RenderQuotePreview", correlation_id=None)
        assert exc.value.reason == "no_route"
    assert time.monotonic() - started < 3
    with pytest.raises(RpcUnavailable) as exc:
        client.call(body, message_type="RenderQuotePreview", correlation_id=None)
    assert exc.value.reason == "circuit_open"
