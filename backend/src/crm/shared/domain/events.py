"""Domain event'lerinin temeli. Domain RabbitMQ veya outbox bilmez; yalnızca olayı tanımlar."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True, kw_only=True, slots=True)
class DomainEvent:
    event_type: str
    aggregate_type: str
    aggregate_id: str
    payload: Mapping[str, Any]
    occurred_at: datetime
    event_version: int = 1
    # Aynı event'in sonuca göre farklı yönlendirilmesi için (ör. QuoteDecided → "approved").
    routing_suffix: str | None = None
