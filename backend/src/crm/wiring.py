"""Modüller arası bağlantılar: bir modülün portunu başka modüllerin facade'larıyla karşılar.

Modüller birbirini import etmez (import-linter); hepsini bilen tek yer composition katmanıdır.
Her adaptör çağıranın session'ını kullanır, böylece iş tek transaction'da kalır.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Self

from sqlalchemy.orm import Session

from crm.modules.catalog import facade as catalog_facade
from crm.modules.catalog.adapters.outbound.sql import SqlCatalogRepository
from crm.modules.customers import facade as customers_facade
from crm.modules.customers.adapters.outbound.sql import SqlCustomerRepository
from crm.modules.identity.facade import SqlUserDirectory
from crm.modules.leads import facade as leads_facade
from crm.modules.leads.adapters.outbound.sql import SqlLeadRepository
from crm.modules.quotes import facade as quotes_facade
from crm.modules.quotes.adapters.outbound.sql import SqlQuoteRepository
from crm.modules.reporting_requests.adapters.outbound.sql import SqlReportRequestRepository
from crm.modules.sales.adapters.outbound.sql import SqlSaleRepository
from crm.modules.tasks import facade as tasks_facade
from crm.modules.tasks.adapters.outbound.sql import SqlTaskRepository
from crm.modules.tasks.application.ports import RelatedRecord
from crm.platform.outbox import OutboxEventPublisher
from crm.platform.uow import SqlAlchemyUnitOfWork
from crm.shared.application.ports import UnitOfWork
from crm.shared.domain.access import Actor
from crm.shared.domain.duplicates import DuplicateMatch


class SqlDuplicateLookup:
    """Açık lead'ler + müşteriler + iletişim kişileri. Eşleşen kaydın kimliği yalnızca
    istekte bulunanın kapsamındaysa döner (is-kurallari §3, varlık sızdırılmaz)."""

    def __init__(self, session: Session) -> None:
        self._s = session

    def find(
        self,
        *,
        email: str | None,
        phone: str | None,
        tax_number: str | None,
        viewer: Actor,
        exclude_lead_id: uuid.UUID | None = None,
        exclude_customer_id: uuid.UUID | None = None,
    ) -> list[DuplicateMatch]:
        rows = leads_facade.find_open_lead_matches(
            self._s, email=email, phone=phone, tax_number=tax_number,
            exclude_lead_id=exclude_lead_id,
        ) + customers_facade.find_customer_matches(
            self._s, email=email, phone=phone, tax_number=tax_number,
            exclude_customer_id=exclude_customer_id,
        )  # fmt: skip
        result, seen = [], set()
        for row in rows:
            key = (row.match_field, row.entity_type, row.id)
            if key in seen:
                continue
            seen.add(key)
            visible = viewer.scope.allows(row.owner_id, row.team_id)
            result.append(
                DuplicateMatch(
                    row.match_field,
                    row.entity_type,
                    row.id if visible else None,
                    row.display_name if visible else None,
                )
            )
        return result


def _utcnow() -> datetime:
    return datetime.now(UTC)


class SqlRecordLookup:
    """Görev ve aktivitelerin bağlı olduğu lead/müşteri (leads ve customers facade'ları)."""

    def __init__(self, session: Session) -> None:
        self._s = session

    def find(
        self, entity_type: str, entity_id: uuid.UUID, actor: Actor | None
    ) -> RelatedRecord | None:
        scope = actor.scope if actor else None
        finder = (
            leads_facade.lead_record if entity_type == "lead" else customers_facade.customer_record
        )
        row = finder(self._s, entity_id, scope)
        if row is None:
            return None
        return RelatedRecord(entity_type, row.id, row.owner_id, row.team_id, row.display_name)


class CustomerUsage:
    """Teklifi olan müşteri silinemez (satış da tekliften doğar, is-kurallari §10)."""

    def __init__(self, session: Session) -> None:
        self._quotes = quotes_facade.QuotesGateway(session)

    def in_use(self, customer_id: uuid.UUID) -> bool:
        return self._quotes.customer_in_use(customer_id)


class ProductUsage:
    def __init__(self, session: Session) -> None:
        self._quotes = quotes_facade.QuotesGateway(session)

    def in_use(self, product_id: uuid.UUID) -> bool:
        return self._quotes.product_in_use(product_id)


class CustomerSnapshots:
    def __init__(self, session: Session) -> None:
        self._s = session

    def snapshot(self, customer_id: uuid.UUID, actor: Actor | None) -> dict | None:
        return customers_facade.customer_snapshot(self._s, customer_id, actor)


class SqlLeadsUnitOfWork(SqlAlchemyUnitOfWork):
    def __enter__(self) -> Self:
        super().__enter__()
        s = self.session
        self.leads = SqlLeadRepository(s)
        self.duplicates = SqlDuplicateLookup(s)
        self.users = SqlUserDirectory(s)
        self.customers = customers_facade.CustomerCreator(s, self)
        self.tasks = tasks_facade.OpenTaskTransfer(s, _utcnow)
        return self


class SqlCustomersUnitOfWork(SqlAlchemyUnitOfWork):
    def __enter__(self) -> Self:
        super().__enter__()
        s = self.session
        self.customers = SqlCustomerRepository(s)
        self.duplicates = SqlDuplicateLookup(s)
        self.users = SqlUserDirectory(s)
        self.usage = CustomerUsage(s)
        self.tasks = tasks_facade.OpenTaskTransfer(s, _utcnow)
        return self


class SqlCatalogUnitOfWork(SqlAlchemyUnitOfWork):
    def __enter__(self) -> Self:
        super().__enter__()
        self.catalog = SqlCatalogRepository(self.session)
        self.usage = ProductUsage(self.session)
        return self


class SqlQuotesUnitOfWork(SqlAlchemyUnitOfWork):
    def __enter__(self) -> Self:
        super().__enter__()
        s = self.session
        self.quotes = SqlQuoteRepository(s)
        self.customers = CustomerSnapshots(s)
        self.products = catalog_facade.CatalogGateway(s)
        self.users = SqlUserDirectory(s)
        self.settings = self.users  # discount_threshold() identity facade'ında
        return self


class SqlSalesUnitOfWork(SqlAlchemyUnitOfWork):
    """Satış ve iptal stok değiştirir; commit olursa katalog cache'i düşer (ADR-0023)."""

    def __init__(self, *args, on_stock_change: Callable[[], None] | None = None) -> None:
        super().__init__(*args)
        self._on_stock_change = on_stock_change

    def __enter__(self) -> Self:
        super().__enter__()
        if self._on_stock_change:
            self.after_commit(self._on_stock_change)
        s = self.session
        self.sales = SqlSaleRepository(s)
        self.quotes = quotes_facade.QuotesGateway(s)
        self.stock = catalog_facade.CatalogGateway(s)
        self.customers = CustomerSnapshots(s)
        self.users = SqlUserDirectory(s)
        return self


class SqlTasksUnitOfWork(SqlAlchemyUnitOfWork):
    def __enter__(self) -> Self:
        super().__enter__()
        s = self.session
        self.tasks = SqlTaskRepository(s)
        self.records = SqlRecordLookup(s)
        self.users = SqlUserDirectory(s)
        return self


class SqlReportsUnitOfWork(SqlAlchemyUnitOfWork):
    def __enter__(self) -> Self:
        super().__enter__()
        self.reports = SqlReportRequestRepository(self.session)
        self.users = SqlUserDirectory(self.session)
        return self


class SessionTasksView:
    """Consumer'ın verdiği session üzerinde tasks use case görünümü (idempotency transaction'ı)."""

    def __init__(self, session: Session) -> None:
        self.tasks = SqlTaskRepository(session)
        self.records = SqlRecordLookup(session)
        self.users = SqlUserDirectory(session)
        self.events = OutboxEventPublisher(session)


class OwnedRecordsTeamMover:
    """Kullanıcının ekibi değişince açık kayıtlarının `team_id`'si aynı transaction'da taşınır
    (EK-12): açık lead'ler, müşteriler, açık teklifler ve açık görevler."""

    def move(self, uow: UnitOfWork, user_id: uuid.UUID, new_team_id: uuid.UUID | None) -> None:
        session = uow.session  # type: ignore[attr-defined]
        session.flush()
        leads_facade.move_open_leads(session, user_id, new_team_id)
        customers_facade.move_customers(session, user_id, new_team_id)
        quotes_facade.move_open_quotes(session, user_id, new_team_id)
        tasks_facade.move_open_tasks(session, user_id, new_team_id)
