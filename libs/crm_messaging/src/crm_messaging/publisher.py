"""Publisher confirms + `mandatory` ile onaylı yayın (ADR-0011, events.md §5.1).

pika 1.5 `Channel` ile confirm eşleştirmesi: `basic_publish(on_publish=...)` her yayının
delivery tag'ini IOLoop thread'inde bildirir; ack/nack ve return callback'leri kanalın
worker thread'inde gelir. Broker yönlendiremediği mesajı önce Basic.Return, ardından
Basic.Ack ile döndürür; bu yüzden return işareti ack'ten önce kaydedilir.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field

import pika
from pika import spec


@dataclass(slots=True)
class OutgoingMessage:
    key: str
    exchange: str
    routing_key: str
    body: bytes
    properties: pika.BasicProperties
    mandatory: bool = True


@dataclass(slots=True)
class _Pending:
    done: threading.Event = field(default_factory=threading.Event)
    error: str | None = None


class ConfirmingPublisher:
    """Kendi kanalında yayın yapar. Delivery callback'i içinden de güvenle çağrılabilir."""

    def __init__(self, connection: pika.Connection) -> None:
        self._lock = threading.Lock()
        self._by_tag: dict[int, _Pending] = {}
        self._early: dict[int, str | None] = {}  # tag kaydından önce gelen confirm'ler
        self._multiple_upto: tuple[int, str | None] = (0, None)
        self._returned: dict[str, str] = {}
        self._channel = connection.channel()
        self._channel.add_on_return_callback(self._on_return)
        self._channel.confirm_delivery(self._on_confirm)

    @property
    def channel(self) -> pika.adapters.thread_safe_connection.Channel:
        return self._channel

    def publish_many(
        self, messages: list[OutgoingMessage], timeout: float = 10.0
    ) -> dict[str, str | None]:
        """Her mesaj için `None` (onaylandı) veya hata metni döner."""
        pendings: dict[str, _Pending] = {}
        for msg in messages:
            pending = _Pending()
            pendings[msg.key] = pending
            self._channel.basic_publish(
                msg.exchange,
                msg.routing_key,
                msg.body,
                properties=msg.properties,
                mandatory=msg.mandatory,
                on_publish=lambda tag, p=pending: self._register(tag, p),
            )
        results: dict[str, str | None] = {}
        for msg in messages:
            pending = pendings[msg.key]
            if not pending.done.wait(timeout):
                results[msg.key] = "confirm_timeout"
                continue
            error = pending.error
            with self._lock:
                returned = self._returned.pop(msg.properties.message_id or "", None)
            results[msg.key] = error or (f"returned: {returned}" if returned else None)
        return results

    def publish(self, message: OutgoingMessage, timeout: float = 10.0) -> str | None:
        return self.publish_many([message], timeout)[message.key]

    def close(self) -> None:
        if self._channel.is_open:
            self._channel.close()

    # --- callback'ler -------------------------------------------------------------
    def _register(self, tag: int, pending: _Pending) -> None:
        with self._lock:
            if tag in self._early:
                pending.error = self._early.pop(tag)
                pending.done.set()
            elif tag <= self._multiple_upto[0]:
                pending.error = self._multiple_upto[1]
                pending.done.set()
            else:
                self._by_tag[tag] = pending

    def _on_confirm(self, frame: pika.frame.Method) -> None:
        method = frame.method
        error = None if isinstance(method, spec.Basic.Ack) else "nack"
        with self._lock:
            if method.multiple:
                self._multiple_upto = (method.delivery_tag, error)
            tags = (
                [t for t in self._by_tag if t <= method.delivery_tag]
                if method.multiple
                else [method.delivery_tag]
            )
            for tag in tags:
                pending = self._by_tag.pop(tag, None)
                if pending is None:
                    self._early[tag] = error
                    continue
                pending.error = error
                pending.done.set()

    def _on_return(self, _channel, method: spec.Basic.Return, props, _body) -> None:
        with self._lock:
            self._returned[props.message_id or ""] = f"{method.reply_code} {method.reply_text}"
