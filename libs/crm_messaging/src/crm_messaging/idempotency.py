"""Idempotent consumer (ADR-0013): `processed_messages` kaydı ve iş aynı transaction'dadır."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from crm_messaging.envelope import Envelope

Handler = Callable[[Envelope, Session], None]

_CLAIM = text(
    """
    INSERT INTO processed_messages (consumer, message_id, event_type, processed_at)
    VALUES (:consumer, :message_id, :event_type, :processed_at)
    ON CONFLICT (consumer, message_id) DO NOTHING
    RETURNING message_id
    """
)


class IdempotentExecutor:
    def __init__(self, session_factory: sessionmaker[Session], consumer: str) -> None:
        self._session_factory = session_factory
        self._consumer = consumer

    def run(self, envelope: Envelope, handler: Handler) -> bool:
        """İşi bir kez yapar. Mesaj daha önce işlendiyse `False` döner ve hiçbir şey yazmaz."""
        with self._session_factory() as session, session.begin():
            claimed = session.execute(
                _CLAIM,
                {
                    "consumer": self._consumer,
                    "message_id": envelope.message_id,
                    "event_type": envelope.event_type,
                    "processed_at": datetime.now(UTC),
                },
            ).first()
            if claimed is None:
                return False
            handler(envelope, session)
        return True
