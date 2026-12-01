"""Consumer çatısı: manual ack, TTL'li retry, deneme sınırı ve DLQ (ADR-0012, events.md §5.2).

Ack, iş transaction'ı commit edildikten sonra gönderilir. Geçici hatada mesaj reddedilir
(`requeue=False`) ve `crm.retry` → `<queue>.retry` (10 sn) → ana kuyruk yolunu izler.
Deneme sayısı broker'ın yazdığı `x-death` başlığından okunur.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

import pika

from crm_common.context import correlation_scope
from crm_messaging.connection import connect
from crm_messaging.envelope import CORRELATION_HEADER, Envelope, EnvelopeError
from crm_messaging.idempotency import Handler, IdempotentExecutor
from crm_messaging.publisher import ConfirmingPublisher, OutgoingMessage
from crm_messaging.topology import (
    DLQ_EXCHANGE,
    MAX_ATTEMPTS,
    QueueSpec,
    declare_exchanges,
    declare_queue,
)

logger = logging.getLogger(__name__)


class PermanentError(Exception):
    """Tekrar denense de başarılamayacak mesaj (ör. bilinmeyen event sürümü). Retry'sız DLQ."""


def previous_attempts(headers: Mapping[str, Any] | None, queue: str) -> int:
    """Ana kuyruktan reddedilme/teslim sınırı nedeniyle kaç kez dead-letter edildiğini sayar."""
    total = 0
    for death in (headers or {}).get("x-death") or []:
        if death.get("queue") == queue and death.get("reason") in ("rejected", "delivery_limit"):
            total += int(death.get("count", 1))
    return total


def dlq_headers(
    original: Mapping[str, Any] | None,
    *,
    spec: QueueSpec,
    routing_key: str,
    error_type: str,
    error: BaseException,
    attempts: int,
) -> dict[str, Any]:
    headers = {k: v for k, v in (original or {}).items() if k != "x-death"}
    headers.update(
        {
            "x-original-queue": spec.name,
            "x-original-routing-key": routing_key,
            "x-consumer": spec.process,
            "x-error-type": error_type,
            "x-error-class": type(error).__name__,
            "x-error-message": str(error)[:1000],
            "x-attempts": attempts,
            "x-failed-at": datetime.now(UTC).isoformat(),
        }
    )
    return headers


class Consumer:
    def __init__(
        self,
        spec: QueueSpec,
        handler: Handler,
        executor: IdempotentExecutor,
        *,
        amqp_url: str,
        prefetch: int = 10,
        supported_versions: frozenset[int] = frozenset({1}),
    ) -> None:
        self.spec = spec
        self._handler = handler
        self._executor = executor
        self._amqp_url = amqp_url
        self._prefetch = prefetch
        self._versions = supported_versions
        self._publisher: ConfirmingPublisher | None = None
        self.ready = threading.Event()

    def run(self, stop: threading.Event) -> None:
        delay = 1.0
        while not stop.is_set():
            try:
                connection = connect(self._amqp_url, name=f"{self.spec.process}:{self.spec.name}")
            except Exception:
                logger.warning("RabbitMQ'ya bağlanılamadı", extra={"retry_in": delay})
                stop.wait(delay)
                delay = min(delay * 2, 30.0)
                continue
            delay = 1.0
            try:
                self._consume(connection, stop)
            except Exception:
                logger.exception("Consumer bağlantısı koptu", extra={"queue": self.spec.name})
            finally:
                self.ready.clear()
                if not connection.is_closed:
                    connection.abort()

    def _consume(self, connection: pika.Connection, stop: threading.Event) -> None:
        channel = connection.channel()
        declare_exchanges(channel)
        declare_queue(channel, self.spec)
        channel.basic_qos(prefetch_count=self._prefetch)
        self._publisher = ConfirmingPublisher(connection)
        channel.basic_consume(self.spec.name, self._on_message)
        self.ready.set()
        logger.info("Kuyruk dinleniyor", extra={"queue": self.spec.name})
        while not stop.is_set() and connection.is_open:
            stop.wait(0.5)

    # Kanalın worker thread'inde, sırayla çalışır.
    def _on_message(self, channel, method, props: pika.BasicProperties, body: bytes) -> None:
        headers = props.headers or {}
        with correlation_scope(headers.get(CORRELATION_HEADER)):
            attempts = previous_attempts(headers, self.spec.name) + 1
            log = {"queue": self.spec.name, "message_id": props.message_id, "attempt": attempts}
            try:
                envelope = Envelope.from_body(body)
                if envelope.event_version not in self._versions:
                    raise PermanentError(f"Desteklenmeyen event_version: {envelope.event_version}")
                processed = self._executor.run(envelope, self._handler)
            except (EnvelopeError, PermanentError) as exc:
                logger.error("Kalıcı hata, DLQ'ya gönderiliyor", extra=log)
                self._dead_letter(channel, method, props, body, "permanent", exc, attempts)
                return
            except Exception as exc:  # geçici veya beklenmeyen
                if attempts >= MAX_ATTEMPTS:
                    logger.exception("Deneme sınırı aşıldı, DLQ'ya gönderiliyor", extra=log)
                    self._dead_letter(
                        channel, method, props, body, "retries_exhausted", exc, attempts
                    )
                else:
                    logger.warning("Geçici hata, yeniden denenecek", extra=log, exc_info=True)
                    channel.basic_reject(method.delivery_tag, requeue=False)
                return
            channel.basic_ack(method.delivery_tag)
            if processed:
                logger.info("Mesaj işlendi", extra={**log, "event_type": envelope.event_type})
            else:
                logger.debug("Tekrar mesaj atlandı", extra=log)

    def _dead_letter(self, channel, method, props, body, error_type, exc, attempts) -> None:
        assert self._publisher is not None
        properties = pika.BasicProperties(
            message_id=props.message_id,
            type=props.type,
            app_id=props.app_id,
            timestamp=props.timestamp,
            content_type=props.content_type,
            delivery_mode=pika.DeliveryMode.Persistent,
            headers=dlq_headers(
                props.headers,
                spec=self.spec,
                routing_key=method.routing_key,
                error_type=error_type,
                error=exc,
                attempts=attempts,
            ),
        )
        error = self._publisher.publish(
            OutgoingMessage(
                key=props.message_id or str(time.time_ns()),
                exchange=DLQ_EXCHANGE,
                routing_key=self.spec.name,
                body=body,
                properties=properties,
            )
        )
        if error is None:
            channel.basic_ack(method.delivery_tag)
        else:
            logger.error("DLQ yayını başarısız; mesaj retry'a bırakıldı", extra={"error": error})
            channel.basic_reject(method.delivery_tag, requeue=False)
