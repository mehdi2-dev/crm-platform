from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from crm.modules.leads.domain.model import Lead, LeadSource, LeadStatus
from crm.shared.application.directory import DuplicateLookup, OpenWorkTransfer, UserDirectory
from crm.shared.application.pagination import Page, PageRequest
from crm.shared.application.ports import UnitOfWork
from crm.shared.domain.access import AccessScope, Actor


@dataclass(frozen=True, slots=True)
class LeadFilters:
    status: frozenset[LeadStatus] | None = None
    owner_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    source: LeadSource | None = None
    unassigned: bool | None = None
    q: str | None = None
    created_from: datetime | None = None
    created_to: datetime | None = None


@dataclass(frozen=True, slots=True)
class HistoryEntry:
    kind: str  # status | assignment
    at: datetime
    by: uuid.UUID | None
    from_value: str | None
    to_value: str | None
    reason: str | None = None


class LeadRepository(Protocol):
    def get(
        self, lead_id: uuid.UUID, scope: AccessScope, *, for_update: bool = False
    ) -> Lead | None: ...
    def add(self, lead: Lead) -> None: ...
    def list(self, scope: AccessScope, filters: LeadFilters, page: PageRequest) -> Page[Lead]: ...
    def save_status_changes(
        self, lead: Lead, changed_by: uuid.UUID | None, at: datetime
    ) -> None: ...
    def record_assignment(
        self, lead_id: uuid.UUID, from_owner: uuid.UUID | None, to_owner: uuid.UUID,
        by: uuid.UUID, transferred: int, at: datetime,
    ) -> None: ...  # fmt: skip
    def history(self, lead_id: uuid.UUID) -> list[HistoryEntry]: ...
    def open_records_of(self, owner_id: uuid.UUID) -> list[Lead]: ...


class CustomerCreator(Protocol):
    """customers modülü: dönüştürmede müşteri oluşturur veya mevcut müşteriyi doğrular."""

    def create_from_lead(
        self, actor: Actor, data: dict[str, Any], *, owner_id: uuid.UUID,
        team_id: uuid.UUID | None, lead_id: uuid.UUID, now: datetime,
    ) -> uuid.UUID: ...  # fmt: skip

    def visible(self, actor: Actor, customer_id: uuid.UUID) -> bool: ...


class LeadsUnitOfWork(UnitOfWork, Protocol):
    leads: LeadRepository
    duplicates: DuplicateLookup
    users: UserDirectory
    customers: CustomerCreator
    tasks: OpenWorkTransfer
