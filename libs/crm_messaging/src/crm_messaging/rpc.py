"""Senkron istek/yanıt istemcisi: RabbitMQ RPC + direct reply-to (ADR-0026, events.md §8).

Servis kapalıyken kuyruk yoktur; `mandatory` yayın `basic.return` ile hemen döner ve istemci
beklemeden hata verir. Yanıt `timeout` içinde gelmezse istek düşer; otomatik retry yoktur.
Art arda `failure_threshold` hatada devre `open_seconds` boyunca açılır ve RabbitMQ'ya
gidilmez; süre dolunca tek deneme yapılır (half-open).
"""

from __future__ import annotations

import contextlib
import logging
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any

import pika

from crm_messaging.connection import connect
from crm_messaging.envelope import CORRELATION_HEADER

logger = logging.getLogger(__name__)
DIRECT_REPLY_TO = "amq.rabbitmq.reply-to"


class RpcUnavailable(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason  # no_route | timeout | remote_error | circuit_open | connection


class CircuitBreaker:
    def __init__(
        self, failure_threshold: int = 3, open_seconds: float = 30.0, clock=time.monotonic
    ) -> None:
        self._threshold = failure_threshold
        self._open_seconds = open_seconds
        self._clock = clock
        self._failures = 0
        self._opened_at: float | None = None
        self._lock = threading.Lock()

    def allow(self) -> bool:
        with self._lock:
            if self._opened_at is None:
                return True
            if self._clock() - self._opened_at >= self._open_seconds:
                self._opened_at = None  # half-open: bir deneme
                self._failures = self._threshold - 1
                return True
            return False

    def success(self) -> None:
        with self._lock:
            self._failures, self._opened_at = 0, None

    def failure(self) -> None:
        with self._lock:
            self._failures += 1
            if self._failures >= self._threshold:
                self._opened_at = self._clock()


@dataclass(frozen=True, slots=True)
class RpcReply:
    content_type: str | None
    headers: dict[str, Any]
    body: bytes


class RpcClient:
    def __init__(self, amqp_url: str, exchange: str, routing_key: str, *, timeout: float = 5.0,
                 breaker: CircuitBreaker | None = None, app_id: str = "crm") -> None:  # fmt: skip
        self._amqp_url = amqp_url
        self._exchange = exchange
        self._routing_key = routing_key
        self._timeout = timeout
        self._breaker = breaker or CircuitBreaker()
        self._app_id = app_id
        self._connection: pika.Connection | None = None
        self._lock = threading.Lock()

    def _channel(self):
        with self._lock:
            if self._connection is None or not self._connection.is_open:
                self._connection = connect(
                    self._amqp_url, name=f"{self._app_id}-rpc", timeout=self._timeout
                )
            return self._connection.channel(timeout=self._timeout)

    def call(self, body: bytes, *, message_type: str, correlation_id: str | None,
             headers: dict[str, Any] | None = None) -> RpcReply:  # fmt: skip
        if not self._breaker.allow():
            raise RpcUnavailable("circuit_open")
        try:
            reply = self._call(body, message_type, correlation_id, headers or {})
        except RpcUnavailable:
            self._breaker.failure()
            raise
        except Exception as exc:
            self._breaker.failure()
            with self._lock:
                self._connection = None
            logger.warning("RPC çağrısı başarısız", extra={"error": type(exc).__name__})
            raise RpcUnavailable("connection") from exc
        if reply.headers.get("x-rpc-status") != "ok":
            self._breaker.failure()
            raise RpcUnavailable("remote_error")
        self._breaker.success()
        return reply

    def _call(
        self, body: bytes, message_type: str, correlation_id: str | None, headers: dict
    ) -> RpcReply:
        request_id = str(uuid.uuid4())  # AMQP correlation_id yalnızca istek/yanıt eşleştirmesi
        done, returned = threading.Event(), threading.Event()
        holder: dict[str, RpcReply] = {}
        channel = self._channel()

        def on_reply(_ch, _method, props, payload) -> None:
            if props.correlation_id != request_id:
                logger.debug("Tanınmayan RPC yanıtı atıldı")
                return
            holder["reply"] = RpcReply(props.content_type, dict(props.headers or {}), payload)
            done.set()

        def on_return(*_args) -> None:
            returned.set()
            done.set()

        try:
            channel.add_on_return_callback(on_return)
            channel.basic_consume(DIRECT_REPLY_TO, on_reply, auto_ack=True)
            channel.basic_publish(
                self._exchange, self._routing_key, body, mandatory=True,
                properties=pika.BasicProperties(
                    reply_to=DIRECT_REPLY_TO, correlation_id=request_id, delivery_mode=1,
                    expiration=str(int(self._timeout * 1000)), type=message_type,
                    app_id=self._app_id, content_type="application/json",
                    headers={**headers, "rpc_version": 1,
                             **({CORRELATION_HEADER: correlation_id} if correlation_id else {})},
                ),
            )  # fmt: skip
            arrived = done.wait(self._timeout)
        finally:
            with contextlib.suppress(Exception):  # kanal zaten kapanmış olabilir
                channel.close(timeout=2)
        if returned.is_set():
            raise RpcUnavailable("no_route")
        if not arrived:
            raise RpcUnavailable("timeout")
        return holder["reply"]
