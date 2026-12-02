"""`EventPublisher` portunun Transactional Outbox adaptörü (ADR-0011)."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from crm.platform.messaging_tables import OutboxRecord
from crm.shared.domain.events import DomainEvent
from crm_common.context import get_correlation_id
from crm_common.json import to_json
from crm_messaging.topology import ROUTING_KEYS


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
