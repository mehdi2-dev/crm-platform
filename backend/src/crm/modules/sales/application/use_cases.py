"""Satış ve iptal (rest.md §2.7, is-kurallari §5-6, UC-14/UC-15)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from crm.modules.sales.domain.model import Sale, SaleLine, SaleStatus
from crm.shared.application.directory import UserDirectory, UserRef
from crm.shared.application.pagination import Page, PageRequest
from crm.shared.application.ports import Clock, UnitOfWork
from crm.shared.domain.access import AccessScope, Actor
from crm.shared.domain.errors import Conflict, NotFound
from crm.shared.domain.events import DomainEvent

ISTANBUL = ZoneInfo("Europe/Istanbul")


@dataclass(frozen=True, slots=True)
class SaleFilters:
    status: SaleStatus | None = None
    owner_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    sold_from: datetime | None = None
    sold_to: datetime | None = None


class SaleRepository(Protocol):
    def get(
        self, sale_id: uuid.UUID, scope: AccessScope, *, for_update: bool = False
    ) -> Sale | None: ...
    def add(self, sale: Sale) -> None: ...
    def list(self, scope: AccessScope, filters: SaleFilters, page: PageRequest) -> Page[Sale]: ...
    def next_number(self, year: int) -> str: ...


class QuoteGateway(Protocol):
    def find(self, quote_id: uuid.UUID, scope: AccessScope) -> bool: ...
    def lock_for_sale(self, quote_id: uuid.UUID, scope: AccessScope) -> Any | None: ...


class StockGateway(Protocol):
    def take_for_sale(self, lines: Any, sale_id: uuid.UUID, by: uuid.UUID) -> list: ...
    def return_for_cancel(self, lines: Any, sale_id: uuid.UUID, by: uuid.UUID) -> list: ...


class CustomerSnapshots(Protocol):
    def snapshot(self, customer_id: uuid.UUID, actor: Actor | None) -> dict[str, Any] | None: ...


class SalesDirectory(UserDirectory, Protocol):
    def team_manager(self, team_id: uuid.UUID | None) -> UserRef | None: ...
    def team_name(self, team_id: uuid.UUID) -> str | None: ...


class SaleLock(Protocol):
    """Redis ön kilidi (ADR-0009): aynı teklif için eşzamanlı istekleri erkenden ayırır.
    Asıl doğruluk DB kilitlerinden gelir; Redis kapalıysa kilit atlanır (fail-open)."""

    def acquire(self, key: str) -> str | None: ...
    def release(self, key: str, token: str) -> None: ...


class SalesUnitOfWork(UnitOfWork, Protocol):
    sales: SaleRepository
    quotes: QuoteGateway
    stock: StockGateway
    customers: CustomerSnapshots
    users: SalesDirectory


UowFactory = Callable[[], SalesUnitOfWork]


def _owner(uow: SalesUnitOfWork, owner_id, team_id) -> dict[str, Any]:
    owner = uow.users.get(owner_id)
    return {
        "user_id": owner_id,
        "full_name": owner.full_name if owner else None,
        "email": owner.email if owner else None,
        "team_id": team_id,
        "team_name": uow.users.team_name(team_id) if team_id else None,
    }


def _actor(uow: SalesUnitOfWork, actor: Actor) -> dict[str, Any]:
    me = uow.users.get(actor.user_id)
    return {"user_id": actor.user_id, "full_name": me.full_name if me else None}


class Sales:
    def __init__(self, uow: UowFactory, clock: Clock, lock: SaleLock) -> None:
        self._uow = uow
        self._clock = clock
        self._lock = lock

    def list(self, actor: Actor, filters: SaleFilters, page: PageRequest) -> Page[Sale]:
        actor.require("sales.read")
        with self._uow() as uow:
            return uow.sales.list(actor.scope, filters, page)

    def get(self, actor: Actor, sale_id: uuid.UUID) -> Sale:
        actor.require("sales.read")
        with self._uow() as uow:
            sale = uow.sales.get(sale_id, actor.scope)
            if sale is None:
                raise NotFound()
            return sale

    def create(self, actor: Actor, quote_id: uuid.UUID, version_no: int | None = None) -> Sale:
        actor.require("sales.create")
        with self._uow() as uow:  # adım 1: kapsam kontrolü kilitsiz (kapsam dışı → 404)
            if not uow.quotes.find(quote_id, actor.scope):
                raise NotFound()
        key = f"lock:sale:quote:{quote_id}"
        token = self._lock.acquire(key)  # adım 1b: Redis ön kilidi, kapsam kontrolünden SONRA
        if token is None:
            raise Conflict("sale_in_progress", "Bu teklif için satış işlemi sürüyor.")
        try:
            return self._create(actor, quote_id, version_no)
        finally:
            self._lock.release(key, token)

    def _create(self, actor: Actor, quote_id: uuid.UUID, version_no: int | None) -> Sale:
        now = self._clock.now()
        with self._uow() as uow:
            quote = uow.quotes.lock_for_sale(quote_id, actor.scope)  # adım 2: FOR UPDATE
            if quote is None:
                raise NotFound()
            if version_no is not None and version_no != quote.version_no:
                raise Conflict("quote_version_mismatch", "Teklifin güncel versiyonu değişmiş.")
            if quote.status == "converted":  # adım 3
                raise Conflict("quote_already_converted", "Bu tekliften zaten satış yapılmış.")
            if quote.expire_if_due(now.astimezone(ISTANBUL).date(), now):
                uow.audit.record(
                    actor=None,
                    action="quote.expired",
                    entity_type="quote",
                    entity_id=str(quote.id),
                    team_id=quote.team_id,
                    after={"status": "expired"},
                )
                uow.commit()
                raise Conflict("quote_expired", "Teklifin geçerlilik süresi dolmuş.")
            if quote.status != "approved":
                raise Conflict("quote_not_approved", "Satış için teklif onaylı olmalı.")

            sale_id = uuid.uuid4()
            totals = quote.totals()
            sale = Sale(
                id=sale_id,
                sale_number=uow.sales.next_number(now.astimezone(ISTANBUL).year),
                quote_id=quote.id,
                quote_version_id=quote.version_id,
                customer_id=quote.customer_id,
                owner_id=quote.owner_id,
                team_id=quote.team_id,
                status=SaleStatus.COMPLETED,
                sold_at=now,
                created_by=actor.user_id,
                created_at=now,
                updated_at=now,
                **totals,
            )
            sale.lines = [
                SaleLine(id=uuid.uuid4(), **line.snapshot()) for line in quote.lines
            ]  # adım 7: teklif versiyonundaki snapshot değerlerle
            uow.sales.add(sale)
            # Adım 4-6: stok (ürünler id sırasıyla kilitlenir). Hareketler satışa bağlı olduğu için
            # satış satırından sonra yazılır; stok yetersizse transaction'ın tamamı geri alınır.
            stock = uow.stock.take_for_sale(quote.lines, sale_id, actor.user_id)
            quote.mark_converted(now)
            uow.audit.record(
                actor=actor,
                action="sale.created",
                entity_type="sale",
                entity_id=str(sale.id),
                team_id=sale.team_id,
                after={
                    "sale_number": sale.sale_number,
                    "quote_id": quote.id,
                    "grand_total": sale.grand_total,
                    "stock": [vars_(c) for c in stock],
                },
            )
            manager = uow.users.team_manager(sale.team_id)
            uow.events.publish(
                DomainEvent(
                    event_type="SaleCompleted",
                    aggregate_type="sale",
                    aggregate_id=str(sale.id),
                    occurred_at=now,
                    payload={
                        "sale_id": sale.id,
                        "sale_number": sale.sale_number,
                        "quote_id": quote.id,
                        "quote_number": quote.number,
                        "quote_version_no": quote.version_no,
                        "quote_created_at": quote.created_at,
                        "sold_at": now,
                        "currency": sale.currency,
                        "customer": uow.customers.snapshot(sale.customer_id, None),
                        "owner": _owner(uow, sale.owner_id, sale.team_id),
                        "team_manager": manager.event_ref() if manager else None,
                        "created_by": _actor(uow, actor),
                        "lines": [line.snapshot() for line in sale.lines],
                        "totals": sale.totals(),
                    },
                )
            )
            uow.commit()  # adım 8
            return sale

    def cancel(self, actor: Actor, sale_id: uuid.UUID, reason: str | None) -> Sale:
        actor.require("sales.cancel")
        now = self._clock.now()
        with self._uow() as uow:
            sale = uow.sales.get(sale_id, actor.scope, for_update=True)
            if sale is None:
                raise NotFound()
            sale.cancel(actor.user_id, reason, now, late_allowed=actor.has("sales.cancel_late"))
            returned = uow.stock.return_for_cancel(sale.lines, sale.id, actor.user_id)
            uow.audit.record(
                actor=actor,
                action="sale.cancelled",
                entity_type="sale",
                entity_id=str(sale.id),
                team_id=sale.team_id,
                before={"status": "completed"},
                after={"status": "cancelled", "reason": sale.cancel_reason},
            )
            manager = uow.users.team_manager(sale.team_id)
            customer = uow.customers.snapshot(sale.customer_id, None) or {}
            uow.events.publish(
                DomainEvent(
                    event_type="SaleCancelled",
                    aggregate_type="sale",
                    aggregate_id=str(sale.id),
                    occurred_at=now,
                    payload={
                        "sale_id": sale.id,
                        "sale_number": sale.sale_number,
                        "quote_id": sale.quote_id,
                        "quote_number": None,
                        "sold_at": sale.sold_at,
                        "cancelled_at": now,
                        "reason": sale.cancel_reason,
                        "customer": {
                            "customer_id": sale.customer_id,
                            "display_name": customer.get("display_name"),
                        },
                        "owner": _owner(uow, sale.owner_id, sale.team_id),
                        "team_manager": manager.event_ref() if manager else None,
                        "cancelled_by": _actor(uow, actor),
                        "totals": sale.totals(),
                        "returned_stock": [
                            {"product_id": c.product_id, "sku": c.sku, "quantity": c.quantity_delta}
                            for c in returned
                        ],
                    },
                )
            )
            uow.commit()
            return sale


def vars_(change: Any) -> dict[str, Any]:
    return {
        "product_id": change.product_id,
        "sku": change.sku,
        "delta": change.quantity_delta,
        "stock_after": change.stock_after,
    }
