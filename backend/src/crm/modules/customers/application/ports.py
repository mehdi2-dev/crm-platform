from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Protocol

from crm.modules.customers.domain.model import Contact, Customer, CustomerType
from crm.shared.application.directory import DuplicateLookup, OpenWorkTransfer, UserDirectory
from crm.shared.application.pagination import Page, PageRequest
from crm.shared.application.ports import UnitOfWork
from crm.shared.domain.access import AccessScope


@dataclass(frozen=True, slots=True)
class CustomerFilters:
    type: CustomerType | None = None
    owner_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    city: str | None = None
    q: str | None = None


class CustomerRepository(Protocol):
    def get(
        self, customer_id: uuid.UUID, scope: AccessScope, *, for_update: bool = False
    ) -> Customer | None: ...
    def add(self, customer: Customer) -> None: ...
    def list(
        self, scope: AccessScope, filters: CustomerFilters, page: PageRequest
    ) -> Page[Customer]: ...
    def contacts(self, customer_id: uuid.UUID) -> list[Contact]: ...
    def get_contact(self, customer_id: uuid.UUID, contact_id: uuid.UUID) -> Contact | None: ...
    def add_contact(self, contact: Contact) -> None: ...
    def clear_primary(self, customer_id: uuid.UUID, except_id: uuid.UUID | None) -> None: ...
    def open_records_of(self, owner_id: uuid.UUID) -> list[Customer]: ...


class UsageChecker(Protocol):
    """quotes/sales: müşterinin teklif veya satışı var mı (silme engeli)."""

    def in_use(self, customer_id: uuid.UUID) -> bool: ...


class CustomersUnitOfWork(UnitOfWork, Protocol):
    customers: CustomerRepository
    duplicates: DuplicateLookup
    users: UserDirectory
    usage: UsageChecker
    tasks: OpenWorkTransfer
