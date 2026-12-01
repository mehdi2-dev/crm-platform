"""Ortak mesaj zarfı (events.md §1)."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import pika

CORRELATION_HEADER = "x-correlation-id"


class EnvelopeError(ValueError):
    """Zarf okunamadı veya eksik; mesaj kalıcı hatalıdır (retry'sız DLQ)."""


@dataclass(frozen=True, slots=True)
class Envelope:
    event_type: str
    payload: dict[str, Any]
    producer: str
    message_id: uuid.UUID = field(default_factory=uuid.uuid4)
    event_version: int = 1
    occurred_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    correlation_id: str | None = None

    def to_body(self) -> bytes:
        return json.dumps(
            {
                "message_id": str(self.message_id),
                "event_type": self.event_type,
                "event_version": self.event_version,
                "occurred_at": self.occurred_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
                "correlation_id": self.correlation_id,
                "producer": self.producer,
                "payload": self.payload,
            },
            ensure_ascii=False,
            separators=(",", ":"),
            default=str,
        ).encode()

    def properties(self) -> pika.BasicProperties:
        headers: dict[str, Any] = {"event_version": self.event_version}
        if self.correlation_id:
            headers[CORRELATION_HEADER] = self.correlation_id
        return pika.BasicProperties(
            message_id=str(self.message_id),
            type=self.event_type,
            app_id=self.producer,
            timestamp=int(self.occurred_at.timestamp()),
            content_type="application/json",
            delivery_mode=pika.DeliveryMode.Persistent,
            headers=headers,
        )

    @classmethod
    def from_body(cls, body: bytes) -> Envelope:
        try:
            data = json.loads(body)
            occurred = data["occurred_at"].replace("Z", "+00:00")
            payload = data["payload"]
            if not isinstance(payload, dict):
                raise TypeError("payload bir nesne olmalı")
            return cls(
                message_id=uuid.UUID(data["message_id"]),
                event_type=str(data["event_type"]),
                event_version=int(data["event_version"]),
                occurred_at=datetime.fromisoformat(occurred),
                correlation_id=data.get("correlation_id"),
                producer=str(data["producer"]),
                payload=payload,
            )
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise EnvelopeError(f"Zarf okunamadı: {exc}") from exc
