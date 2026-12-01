"""Use case'lerin bağımlı olduğu altyapı portları. Adaptörleri `crm.platform`'dadır."""

from __future__ import annotations

from datetime import datetime
from types import TracebackType
from typing import Protocol, Self

from crm.shared.domain.events import DomainEvent


class Clock(Protocol):
    def now(self) -> datetime:
        """Şu anki zaman, UTC ve timezone-aware."""
        ...


class EventPublisher(Protocol):
    def publish(self, event: DomainEvent) -> None:
        """Event'i iş transaction'ının parçası olarak kaydeder (Transactional Outbox)."""
        ...


class UnitOfWork(Protocol):
    """Bir use case'in tek transaction'ı. Event'ler aynı transaction'da outbox'a yazılır."""

    events: EventPublisher

    def __enter__(self) -> Self: ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...

    def commit(self) -> None: ...

    def rollback(self) -> None: ...
