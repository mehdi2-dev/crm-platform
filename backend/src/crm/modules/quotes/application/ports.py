from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Protocol

from crm.modules.quotes.domain.model import Quote, QuoteStatus, QuoteVersion
from crm.shared.application.directory import UserDirectory, UserRef
from crm.shared.application.pagination import Page, PageRequest
from crm.shared.application.ports import UnitOfWork
from crm.shared.domain.access import AccessScope, Actor


@dataclass(frozen=True, slots=True)
class QuoteFilters:
    status: frozenset[QuoteStatus] | None = None
    customer_id: uuid.UUID | None = None
    owner_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    valid_until_from: date | None = None
    valid_until_to: date | None = None
    q: str | None = None


class QuoteRepository(Protocol):
    def get(
        self, quote_id: uuid.UUID, scope: AccessScope, *, for_update: bool = False
    ) -> Quote | None: ...
    def version(self, quote_id: uuid.UUID, version_no: int) -> QuoteVersion | None: ...
    def versions(self, quote_id: uuid.UUID) -> list[QuoteVersion]: ...
    def add(self, quote: Quote, version: QuoteVersion) -> None: ...
    def add_version(self, version: QuoteVersion) -> None: ...
    def list(self, scope: AccessScope, filters: QuoteFilters, page: PageRequest) -> Page[Quote]: ...
    def next_number(self, year: int) -> str: ...
    def due_for_expiry(self, today: date, limit: int) -> list[Quote]: ...


class CustomerReader(Protocol):
    def snapshot(self, customer_id: uuid.UUID, actor: Actor | None) -> dict[str, Any] | None:
        """Kapsam içindeyse müşteri snapshot'ı (CustomerSnapshot), değilse None."""
        ...


class ProductCatalog(Protocol):
    def snapshots(self, product_ids: Any) -> dict: ...


class SettingsReader(Protocol):
    def discount_threshold(self) -> Decimal: ...


class QuoteDirectory(UserDirectory, Protocol):
    def approvers(self, team_id: uuid.UUID | None, owner_id: uuid.UUID) -> list[UserRef]:
        """Ekip yöneticisi (sahip değilse) + aktif admin'ler (is-kurallari §4)."""
        ...

    def team_name(self, team_id: uuid.UUID) -> str | None: ...

    def team_manager(self, team_id: uuid.UUID | None) -> UserRef | None: ...


class QuotesUnitOfWork(UnitOfWork, Protocol):
    quotes: QuoteRepository
    customers: CustomerReader
    products: ProductCatalog
    settings: SettingsReader
    users: QuoteDirectory


class QuotePreviewRenderer(Protocol):
    """PDF Service'ten anında önizleme (senkron RPC, ADR-0026). Üretilemezse
    `ServiceUnavailable("pdf_preview_unavailable")` fırlatır; kendisi beklemez, retry yapmaz."""

    def render(self, request: dict[str, Any], correlation_id: str | None) -> bytes: ...
