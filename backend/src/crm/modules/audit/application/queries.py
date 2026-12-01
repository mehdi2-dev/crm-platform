"""Denetim kayıtlarını listeleme (rest.md §2.9). Yönetici yalnızca kendi ekibini görür."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from crm.shared.application.pagination import Page, PageRequest
from crm.shared.domain.access import AccessScope, Actor


@dataclass(frozen=True, slots=True)
class AuditFilters:
    entity_type: str | None = None
    entity_id: str | None = None
    actor_id: uuid.UUID | None = None
    action: str | None = None
    created_from: datetime | None = None
    created_to: datetime | None = None


@dataclass(frozen=True, slots=True)
class AuditView:
    id: int
    actor_type: str
    actor_id: uuid.UUID | None
    actor_role: str | None
    action: str
    entity_type: str
    entity_id: str
    team_id: uuid.UUID | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    correlation_id: str | None
    created_at: datetime


class AuditReader(Protocol):
    def list(
        self, scope: AccessScope, filters: AuditFilters, page: PageRequest
    ) -> Page[AuditView]: ...


class ListAuditLogs:
    def __init__(self, reader: AuditReader) -> None:
        self._reader = reader

    def __call__(self, actor: Actor, filters: AuditFilters, page: PageRequest) -> Page[AuditView]:
        actor.require("audit.read")
        return self._reader.list(actor.scope, filters, page)
