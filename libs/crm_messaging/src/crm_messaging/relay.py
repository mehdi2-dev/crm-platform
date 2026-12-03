"""Transactional Outbox relay (ADR-0011, events.md §5.1).

`FOR UPDATE SKIP LOCKED` ile bir parti alır, publisher confirms + `mandatory` ile yayınlar;
onaylananları `published_at` ile işaretler, diğerlerini üstel backoff ile erteler.
Aynı tablo şeması CRM ve Reporting veritabanlarında kullanılır.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass

from sqlalchemy import Engine, text

from crm_messaging.connection import connect
from crm_messaging.envelope import Envelope
from crm_messaging.publisher import ConfirmingPublisher, OutgoingMessage
from crm_messaging.topology import EVENTS_EXCHANGE, declare_all

logger = logging.getLogger(__name__)

_CLAIM = text(
    """
    SELECT id, event_type, event_version, routing_key, payload, correlation_id, occurred_at
    FROM outbox
    WHERE published_at IS NULL AND next_attempt_at <= now()
    ORDER BY created_at
    LIMIT :limit
    FOR UPDATE SKIP LOCKED
    """
)
_MARK_PUBLISHED = text(
    "UPDATE outbox SET published_at = now(), last_error = NULL WHERE id = ANY(:ids)"
)
_MARK_FAILED = text(
    """
    UPDATE outbox
    SET attempts = attempts + 1,
        last_error = :error,
        next_attempt_at = now() + least(60, power(2, attempts)) * interval '1 second'
    WHERE id = :id
    """
)
_STATS = text(
    "SELECT count(*), extract(epoch FROM now() - min(created_at)) FROM outbox "
    "WHERE published_at IS NULL"
)


@dataclass(frozen=True, slots=True)
class RelayConfig:
    amqp_url: str
    producer: str
    batch_size: int = 100
    poll_interval: float = 1.0
    stats_interval: float = 30.0
    stale_after_seconds: float = 300.0


class OutboxRelay:
    def __init__(self, engine: Engine, config: RelayConfig) -> None:
        self._engine = engine
        self._config = config
        self._connection = None
        self._publisher: ConfirmingPublisher | None = None
        self._next_stats = 0.0

    def run(self, stop: threading.Event) -> None:
        logger.info("Outbox relay başladı", extra={"producer": self._config.producer})
        while not stop.is_set():
            try:
                published = self.relay_once()
            except Exception:
                logger.exception("Relay döngüsü hata verdi")
                published = 0
            self._report_stats()
            if published == 0:
                stop.wait(self._config.poll_interval)
        self._disconnect()

    def relay_once(self) -> int:
        """Bir parti işler; işlenen satır sayısını döner (yayınlanamayanlar dahil)."""
        with self._engine.begin() as conn:
            rows = conn.execute(_CLAIM, {"limit": self._config.batch_size}).mappings().all()
            if not rows:
                return 0
            messages = [self._to_message(row) for row in rows]
            results = self._publish(messages)
            published = [row["id"] for row in rows if results[str(row["id"])] is None]
            for row in rows:
                if results[str(row["id"])] is None:
                    # İz zinciri: isteğin correlation ID'si yayınlanan event'e taşınır (ADR-0019).
                    logger.info("Event yayınlandı", extra={
                        "event_type": row["event_type"], "message_id": str(row["id"]),
                        "routing_key": row["routing_key"], "correlation_id": row["correlation_id"],
                    })  # fmt: skip
            if published:
                conn.execute(_MARK_PUBLISHED, {"ids": published})
            failures = {k: v for k, v in results.items() if v is not None}
            for key, error in failures.items():
                conn.execute(_MARK_FAILED, {"id": key, "error": error[:1000]})
        if failures:
            logger.warning(
                "Bazı outbox kayıtları yayınlanamadı",
                extra={"failed": len(failures), "first_error": next(iter(failures.values()))},
            )
            if any(e.startswith("returned") for e in failures.values()):
                self._disconnect()  # bir sonraki bağlantıda topoloji yeniden declare edilir
        return len(rows)

    def _to_message(self, row) -> OutgoingMessage:
        envelope = Envelope(
            message_id=row["id"],
            event_type=row["event_type"],
            event_version=row["event_version"],
            occurred_at=row["occurred_at"],
            correlation_id=row["correlation_id"],
            producer=self._config.producer,
            payload=row["payload"],
        )
        return OutgoingMessage(
            key=str(row["id"]),
            exchange=EVENTS_EXCHANGE,
            routing_key=row["routing_key"],
            body=envelope.to_body(),
            properties=envelope.properties(),
        )

    def _publish(self, messages: list[OutgoingMessage]) -> dict[str, str | None]:
        try:
            publisher = self._ensure_publisher()
            return publisher.publish_many(messages)
        except Exception as exc:
            self._disconnect()
            error = f"{type(exc).__name__}: {exc}"
            return {m.key: error for m in messages}

    def _ensure_publisher(self) -> ConfirmingPublisher:
        if (
            self._publisher is not None
            and self._connection is not None
            and self._connection.is_open
        ):
            return self._publisher
        self._disconnect()
        self._connection = connect(self._config.amqp_url, name=f"{self._config.producer}-relay")
        channel = self._connection.channel()
        declare_all(channel)
        channel.close()
        self._publisher = ConfirmingPublisher(self._connection)
        logger.info("RabbitMQ bağlantısı kuruldu, topoloji declare edildi")
        return self._publisher

    def _disconnect(self) -> None:
        connection, self._connection, self._publisher = self._connection, None, None
        if connection is not None and not connection.is_closed:
            connection.abort(timeout=5)

    def _report_stats(self) -> None:
        now = time.monotonic()
        if now < self._next_stats:
            return
        self._next_stats = now + self._config.stats_interval
        try:
            with self._engine.connect() as conn:
                pending, oldest = conn.execute(_STATS).one()
        except Exception:
            logger.warning("Outbox istatistikleri okunamadı", exc_info=True)
            return
        extra = {"pending": pending, "oldest_age_seconds": round(float(oldest or 0), 1)}
        if oldest and oldest > self._config.stale_after_seconds:
            logger.warning("Outbox'ta uzun süredir yayınlanamayan kayıt var", extra=extra)
        else:
            logger.info("Outbox durumu", extra=extra)
