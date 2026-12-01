"""`EventPublisher` portunun Transactional Outbox adaptörü (ADR-0011)."""

from __future__ import annotations

import uuid
from dataclasses import asdict, is_dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from crm.platform.messaging_tables import OutboxRecord
from crm.shared.domain.events import DomainEvent
from crm_common.context import get_correlation_id
from crm_messaging.topology import ROUTING_KEYS


def to_json(value: Any) -> Any:
    """Payload kuralları (events.md §1): para/oran string, zaman ISO 8601 UTC, tarih YYYY-MM-DD."""
    if isinstance(value, dict):
        return {str(k): to_json(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set | frozenset):
        return [to_json(v) for v in value]
    if is_dataclass(value) and not isinstance(value, type):
        return to_json(asdict(value))
    if isinstance(value, Decimal | uuid.UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
    if isinstance(value, date):
        return value.isoformat()
    return value


def routing_key_for(event: DomainEvent) -> str:
    try:
        base = ROUTING_KEYS[event.event_type]
    except KeyError as exc:
        raise ValueError(f"Topolojide tanımsız event: {event.event_type}") from exc
    return f"{base}.{event.routing_suffix}" if event.routing_suffix else base


class OutboxEventPublisher:
    def __init__(self, session: Session) -> None:
        self._session = session

    def publish(self, event: DomainEvent) -> None:
        if event.occurred_at.tzinfo is None:
            raise ValueError("occurred_at timezone bilgisi taşımalı (UTC)")
        self._session.add(
            OutboxRecord(
                id=uuid.uuid4(),
                event_type=event.event_type,
                event_version=event.event_version,
                routing_key=routing_key_for(event),
                aggregate_type=event.aggregate_type,
                aggregate_id=event.aggregate_id,
                payload=to_json(dict(event.payload)),
                correlation_id=get_correlation_id(),
                occurred_at=event.occurred_at,
            )
        )
