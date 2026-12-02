"""Teklif önizleme RPC sunucusu (ADR-0026, events.md §8). DB'ye bağlanmaz.

Kuyruk durable + auto-delete classic'tir: son sunucu kapanınca silinir, böylece CRM
`mandatory` yayınla servisin kapalı olduğunu beklemeden öğrenir.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable

import pika

from crm_common.context import correlation_scope
from crm_messaging.connection import connect
from crm_messaging.envelope import CORRELATION_HEADER
from crm_messaging.topology import PDF_RPC_EXCHANGE

logger = logging.getLogger(__name__)
QUEUE = "pdf.rpc.render-preview"
ROUTING_KEY = "pdf.rpc.render-preview"


def declare_rpc_queue(channel) -> None:
    channel.exchange_declare(PDF_RPC_EXCHANGE, "direct", durable=True)
    channel.queue_declare(
        QUEUE, durable=True, auto_delete=True, arguments={"x-queue-type": "classic"}
    )
    channel.queue_bind(QUEUE, PDF_RPC_EXCHANGE, routing_key=ROUTING_KEY)


class PreviewRpcServer:
    def __init__(self, amqp_url: str, render: Callable[[dict], bytes]) -> None:
        self._amqp_url = amqp_url
        self._render = render
        self.ready = threading.Event()

    def run(self, stop: threading.Event) -> None:
        delay = 1.0
        while not stop.is_set():
            try:
                connection = connect(self._amqp_url, name="pdf-rpc")
            except Exception:
                logger.warning("RabbitMQ'ya bağlanılamadı", extra={"retry_in": delay})
                stop.wait(delay)
                delay = min(delay * 2, 30.0)
                continue
            delay = 1.0
            try:
                channel = connection.channel()
                declare_rpc_queue(channel)
                channel.basic_qos(prefetch_count=1)
                channel.basic_consume(QUEUE, self._on_request)
                self.ready.set()
                logger.info("Önizleme RPC kuyruğu dinleniyor")
                while not stop.is_set() and connection.is_open:
                    stop.wait(0.5)
            except Exception:
                logger.exception("RPC bağlantısı koptu")
            finally:
                self.ready.clear()
                if not connection.is_closed:
                    connection.abort()

    def _on_request(self, channel, method, props: pika.BasicProperties, body: bytes) -> None:
        headers = props.headers or {}
        with correlation_scope(headers.get(CORRELATION_HEADER)):
            try:
                request = json.loads(body)
                content = self._render(request["quote"])
                reply = pika.BasicProperties(correlation_id=props.correlation_id, delivery_mode=1,
                                             content_type="application/pdf",
                                             headers={"x-rpc-status": "ok"})  # fmt: skip
            except Exception as exc:
                code = (
                    "too_large"
                    if type(exc).__name__ == "PreviewTooLarge"
                    else (
                        "invalid_request"
                        if isinstance(exc, (KeyError, ValueError, TypeError))
                        else "render_failed"
                    )
                )
                logger.exception("Önizleme üretilemedi", extra={"error_code": code})
                content = json.dumps(
                    {"error_code": code, "message": "Önizleme üretilemedi."}
                ).encode()
                reply = pika.BasicProperties(correlation_id=props.correlation_id, delivery_mode=1,
                                             content_type="application/json",
                                             headers={"x-rpc-status": "error"})  # fmt: skip
            if props.reply_to:
                channel.basic_publish("", props.reply_to, content, properties=reply)
            channel.basic_ack(method.delivery_tag)  # yanıt yayınlandıktan sonra
