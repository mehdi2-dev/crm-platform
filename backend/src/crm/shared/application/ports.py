"""Use case'lerin bağımlı olduğu altyapı portları. Adaptörleri `crm.platform`'dadır."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from types import TracebackType
from typing import Any, Protocol, Self

from crm.shared.domain.access import Actor
from crm.shared.domain.events import DomainEvent


class Clock(Protocol):
    def now(self) -> datetime:
        """Şu anki zaman, UTC ve timezone-aware."""
        ...


class EventPublisher(Protocol):
    def publish(self, event: DomainEvent) -> None:
        """Event'i iş transaction'ının parçası olarak kaydeder (Transactional Outbox)."""
        ...


class AuditLogger(Protocol):
    def record(
        self,
        *,
        actor: Actor | None,
        action: str,
        entity_type: str,
        entity_id: str,
        team_id: Any = None,
        before: Mapping[str, Any] | None = None,
        after: Mapping[str, Any] | None = None,
    ) -> None:
        """Denetim kaydını iş değişikliğiyle aynı transaction'a ekler (ADR-0018).
        `before`/`after` tam görüntü olabilir; yalnızca değişen alanlar saklanır."""
        ...


class Cache(Protocol):
    """Fail-open cache (ADR-0023): hata durumunda `get` None döner, yazma sessizce atlanır."""

    def get(self, key: str) -> Any | None: ...

    def set(self, key: str, value: Any, ttl_seconds: int) -> None: ...

    def delete(self, *keys: str) -> None: ...


class UnitOfWork(Protocol):
    """Bir use case'in tek transaction'ı. Event'ler ve audit kayıtları aynı transaction'dadır."""

    events: EventPublisher
    audit: AuditLogger

    def __enter__(self) -> Self: ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...

    def commit(self) -> None: ...

    def rollback(self) -> None: ...

    def after_commit(self, callback: Any) -> None:
        """Commit başarılı olursa çalışacak işi kaydeder (ör. cache invalidation)."""
        ...
