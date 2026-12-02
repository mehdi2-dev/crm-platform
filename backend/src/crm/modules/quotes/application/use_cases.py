"""Teklif use case'leri (rest.md §2.6, UC-09…UC-12)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from crm.modules.quotes.application.ports import (
    QuoteFilters,
    QuotePreviewRenderer,
    QuotesUnitOfWork,
)
from crm.modules.quotes.domain.model import Quote, QuoteLine, QuoteStatus, QuoteVersion
from crm.shared.application.pagination import Page, PageRequest
from crm.shared.application.ports import Clock
from crm.shared.domain.access import Actor
from crm.shared.domain.errors import Conflict, NotFound, ServiceUnavailable, ValidationFailed
from crm.shared.domain.events import DomainEvent

ISTANBUL = ZoneInfo("Europe/Istanbul")
UowFactory = Callable[[], QuotesUnitOfWork]


def istanbul_today(clock: Clock) -> date:
    return clock.now().astimezone(ISTANBUL).date()


@dataclass(frozen=True, slots=True)
class LineInput:
    product_id: uuid.UUID
    quantity: int
    discount_rate: Decimal = Decimal(0)


@dataclass(frozen=True, slots=True)
class QuoteContent:
    valid_until: date
    lines: list[LineInput]
    header_discount_rate: Decimal = Decimal(0)
    notes: str | None = None


def _rate(value: Decimal, field: str) -> Decimal:
    value = Decimal(value)
    if not Decimal(0) <= value <= Decimal(100) or value != value.quantize(Decimal("0.01")):
        raise ValidationFailed(
            "validation_error", f"{field} 0-100 arasında, en fazla 2 ondalıklı olmalı."
        )
    return value.quantize(Decimal("0.01"))


def build_version(
    uow: QuotesUnitOfWork,
    quote_id: uuid.UUID,
    version_no: int,
    content: QuoteContent,
    actor: Actor,
    clock: Clock,
) -> QuoteVersion:
    """Kalemleri ürünün **o anki** fiyat/KDV/adıyla snapshot'lar ve tutarları hesaplar."""
    if not content.lines:
        raise ValidationFailed("validation_error", "Teklifte en az bir kalem olmalı.")
    if content.valid_until < istanbul_today(clock):
        raise ValidationFailed("validation_error", "Geçerlilik tarihi bugünden önce olamaz.")
    snapshots = uow.products.snapshots(line.product_id for line in content.lines)
    version = QuoteVersion(
        id=uuid.uuid4(),
        quote_id=quote_id,
        version_no=version_no,
        status=QuoteStatus.DRAFT,
        valid_until=content.valid_until,
        header_discount_rate=_rate(content.header_discount_rate, "header_discount_rate"),
        created_by=actor.user_id,
        created_at=clock.now(),
        notes=(content.notes or "").strip() or None,
    )
    for number, line in enumerate(content.lines, start=1):
        snap = snapshots.get(line.product_id)
        if snap is None:
            raise ValidationFailed("validation_error", f"Ürün bulunamadı: {line.product_id}")
        if not snap.is_active:
            raise ValidationFailed("product_inactive", f"Pasif ürün teklife eklenemez: {snap.sku}")
        if line.quantity <= 0:
            raise ValidationFailed("validation_error", "Miktar pozitif tam sayı olmalı.")
        version.lines.append(
            QuoteLine(
                id=uuid.uuid4(),
                line_no=number,
                product_id=snap.product_id,
                sku=snap.sku,
                product_name=snap.product_name,
                product_type=str(snap.product_type),
                category_id=snap.category_id,
                category_name=snap.category_name,
                unit_price=snap.unit_price,
                vat_rate=snap.vat_rate,
                quantity=line.quantity,
                discount_rate=_rate(line.discount_rate, "discount_rate"),
            )
        )
    version.apply_totals()
    return version


def owner_ref(uow: QuotesUnitOfWork, quote: Quote) -> dict[str, Any]:
    owner = uow.users.get(quote.owner_id)
    team_name = uow.users.team_name(quote.team_id) if quote.team_id else None
    return {
        "user_id": quote.owner_id,
        "full_name": owner.full_name if owner else None,
        "email": owner.email if owner else None,
        "team_id": quote.team_id,
        "team_name": team_name,
    }


def actor_ref(uow: QuotesUnitOfWork, actor: Actor) -> dict[str, Any]:
    me = uow.users.get(actor.user_id)
    return {"user_id": actor.user_id, "full_name": me.full_name if me else None}


def content_payload(uow, quote: Quote, version: QuoteVersion, actor: Actor) -> dict[str, Any]:
    """QuoteCreated/QuoteRevised ve onaylı QuoteDecided içeriği (events.md §3.2)."""
    return {
        "quote_id": quote.id,
        "quote_number": quote.quote_number,
        "version_no": version.version_no,
        "status": str(version.status),
        "valid_until": version.valid_until,
        "currency": version.currency,
        "customer": uow.customers.snapshot(quote.customer_id, None),
        "owner": owner_ref(uow, quote),
        "lines": [line.snapshot() for line in version.lines],
        "totals": version.totals(),
        "notes": version.notes,
        "created_by": actor_ref(uow, actor),
        "version_created_at": version.created_at,
        "quote_created_at": quote.created_at,
    }


def _event(event_type: str, quote: Quote, payload: dict, now, suffix: str | None = None):
    return DomainEvent(
        event_type=event_type,
        aggregate_type="quote",
        aggregate_id=str(quote.id),
        payload=payload,
        occurred_at=now,
        routing_suffix=suffix,
    )


def decided_event(uow, quote, version, actor, approved: bool, auto: bool, now) -> DomainEvent:
    payload: dict[str, Any] = {
        "quote_id": quote.id,
        "quote_number": quote.quote_number,
        "version_no": version.version_no,
        "decision": "approved" if approved else "rejected",
        "auto_approved": auto,
        "reason": version.decision_reason,
        "owner": owner_ref(uow, quote),
        "decided_by": actor_ref(uow, actor),
        "decided_at": now,
    }
    if approved:  # PDF Service resmi belgeyi CRM'e sormadan üretebilsin (ADR-0027)
        content = content_payload(uow, quote, version, actor)
        payload |= {
            k: content[k]
            for k in ("valid_until", "currency", "customer", "lines", "totals", "notes")
        }
    return _event("QuoteDecided", quote, payload, now, "approved" if approved else "rejected")


def _audit(uow, actor, action, quote, before=None, after=None):
    uow.audit.record(
        actor=actor,
        action=action,
        entity_type="quote",
        entity_id=str(quote.id),
        team_id=quote.team_id,
        before=before,
        after=after,
    )


def _state(quote: Quote, version: QuoteVersion) -> dict[str, Any]:
    return {
        "status": str(version.status),
        "version_no": version.version_no,
        "grand_total": version.grand_total,
        "effective_discount_rate": version.effective_discount_rate,
    }


class Quotes:
    """Teklif use case'leri tek sınıfta; her metot kendi transaction'ını açar."""

    def __init__(
        self, uow: UowFactory, clock: Clock, previewer: QuotePreviewRenderer | None = None
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._previewer = previewer

    # --- okuma -------------------------------------------------------------------------
    def list(self, actor: Actor, filters: QuoteFilters, page: PageRequest) -> Page[Quote]:
        actor.require("quotes.read")
        with self._uow() as uow:
            return uow.quotes.list(actor.scope, filters, page)

    def get(self, actor: Actor, quote_id: uuid.UUID, version_no: int | None = None):
        actor.require("quotes.read")
        with self._uow() as uow:
            quote = uow.quotes.get(quote_id, actor.scope)
            if quote is None:
                raise NotFound()
            version = uow.quotes.version(quote.id, version_no or quote.current_version_no)
            if version is None:
                raise NotFound()
            return quote, version

    def versions(self, actor: Actor, quote_id: uuid.UUID) -> list[QuoteVersion]:
        actor.require("quotes.read")
        with self._uow() as uow:
            if uow.quotes.get(quote_id, actor.scope) is None:
                raise NotFound()
            return uow.quotes.versions(quote_id)

    def preview(
        self, actor: Actor, quote_id: uuid.UUID, version_no: int, correlation_id: str | None
    ) -> bytes:
        """Versiyonun anlık PDF önizlemesi. Snapshot DB transaction'ında hazırlanır, RPC
        transaction kapandıktan sonra çağrılır (bağlantı beklerken tutulmaz)."""
        actor.require("quotes.read")
        with self._uow() as uow:
            quote = uow.quotes.get(quote_id, actor.scope)
            version = uow.quotes.version(quote_id, version_no) if quote else None
            if version is None:
                raise NotFound()
            request = {
                "quote": content_payload(uow, quote, version, actor),
                "requested_by": actor_ref(uow, actor),
                "requested_at": self._clock.now(),
            }
        if self._previewer is None:
            raise ServiceUnavailable("pdf_preview_unavailable", "Önizleme şu an üretilemiyor.")
        return self._previewer.render(request, correlation_id)

    # --- yazma -------------------------------------------------------------------------
    def create(self, actor: Actor, customer_id: uuid.UUID, content: QuoteContent):
        actor.require("quotes.create")
        now = self._clock.now()
        with self._uow() as uow:
            customer = uow.customers.snapshot(customer_id, actor)
            if customer is None:
                raise NotFound()
            owner = uow.users.get(actor.user_id)
            quote_id = uuid.uuid4()
            version = build_version(uow, quote_id, 1, content, actor, self._clock)
            quote = Quote(
                id=quote_id,
                quote_number=uow.quotes.next_number(now.astimezone(ISTANBUL).year),
                customer_id=customer_id,
                owner_id=actor.user_id,
                team_id=owner.team_id if owner else None,
                status=QuoteStatus.DRAFT,
                current_version_no=1,
                created_by=actor.user_id,
                created_at=now,
                updated_at=now,
            )
            uow.quotes.add(quote, version)
            _audit(uow, actor, "quote.created", quote, after=_state(quote, version))
            uow.events.publish(
                _event("QuoteCreated", quote, content_payload(uow, quote, version, actor), now)
            )
            uow.commit()
            return quote, version

    def revise(self, actor: Actor, quote_id: uuid.UUID, content: QuoteContent):
        actor.require("quotes.update")
        now = self._clock.now()
        with self._uow() as uow:
            quote = uow.quotes.get(quote_id, actor.scope, for_update=True)
            if quote is None:
                raise NotFound()
            current = uow.quotes.version(quote.id, quote.current_version_no)
            if quote.expire_if_due(current, istanbul_today(self._clock), now):
                _audit(uow, None, "quote.expired", quote, after=_state(quote, current))
                uow.commit()
                raise Conflict("invalid_state_transition", "Süresi dolan teklif revize edilemez.")
            before = _state(quote, current)
            new = build_version(uow, quote.id, current.version_no + 1, content, actor, self._clock)
            quote.revise(current, new, now)
            uow.quotes.add_version(new)
            _audit(uow, actor, "quote.revised", quote, before=before, after=_state(quote, new))
            payload = content_payload(uow, quote, new, actor) | {
                "previous_version_no": current.version_no
            }
            uow.events.publish(_event("QuoteRevised", quote, payload, now))
            uow.commit()
            return quote, new

    def _locked_current(self, uow, actor: Actor, quote_id: uuid.UUID, now):
        quote = uow.quotes.get(quote_id, actor.scope, for_update=True)
        if quote is None:
            raise NotFound()
        version = uow.quotes.version(quote.id, quote.current_version_no)
        if quote.expire_if_due(version, istanbul_today(self._clock), now):
            _audit(uow, None, "quote.expired", quote, after=_state(quote, version))
            uow.commit()  # süre dolumu kaydedilir, istek reddedilir (is-kurallari §5 adım 3)
            raise Conflict("quote_expired", "Teklifin geçerlilik süresi dolmuş.")
        return quote, version

    def submit(self, actor: Actor, quote_id: uuid.UUID):
        actor.require("quotes.submit")
        now = self._clock.now()
        with self._uow() as uow:
            quote, version = self._locked_current(uow, actor, quote_id, now)
            before = _state(quote, version)
            auto = quote.submit(version, uow.settings.discount_threshold(), actor.user_id, now)
            _audit(
                uow, actor, "quote.submitted", quote, before=before, after=_state(quote, version)
            )
            if auto:
                uow.events.publish(decided_event(uow, quote, version, actor, True, True, now))
            else:
                approvers = uow.users.approvers(quote.team_id, quote.owner_id)
                customer = uow.customers.snapshot(quote.customer_id, None) or {}
                uow.events.publish(
                    _event(
                        "QuoteApprovalRequested",
                        quote,
                        {
                            "quote_id": quote.id,
                            "quote_number": quote.quote_number,
                            "version_no": version.version_no,
                            "customer": {
                                "customer_id": quote.customer_id,
                                "display_name": customer.get("display_name"),
                            },
                            "owner": owner_ref(uow, quote),
                            "approvers": [a.event_ref() for a in approvers],
                            "effective_discount_rate": version.effective_discount_rate,
                            "discount_threshold": version.discount_threshold,
                            "grand_total": version.grand_total,
                            "valid_until": version.valid_until,
                            "requested_by": actor_ref(uow, actor),
                            "requested_at": now,
                        },
                        now,
                    )
                )
            uow.commit()
            return quote, version

    def decide(self, actor: Actor, quote_id: uuid.UUID, approve: bool, reason: str | None = None):
        actor.require("quotes.approve")
        now = self._clock.now()
        with self._uow() as uow:
            quote, version = self._locked_current(uow, actor, quote_id, now)
            before = _state(quote, version)
            quote.decide(version, approve, actor.user_id, reason, now)
            action = "quote.approved" if approve else "quote.rejected"
            _audit(
                uow,
                actor,
                action,
                quote,
                before=before,
                after=_state(quote, version) | {"reason": version.decision_reason},
            )
            uow.events.publish(decided_event(uow, quote, version, actor, approve, False, now))
            uow.commit()
            return quote, version

    def expire_due(self, limit: int = 500) -> int:
        """Scheduler: süresi dolan açık teklifleri `expired` yapar (sistem işlemi)."""
        now = self._clock.now()
        today = istanbul_today(self._clock)
        with self._uow() as uow:
            count = 0
            for quote in uow.quotes.due_for_expiry(today, limit):
                version = uow.quotes.version(quote.id, quote.current_version_no)
                if quote.expire_if_due(version, today, now):
                    _audit(uow, None, "quote.expired", quote, after=_state(quote, version))
                    count += 1
            uow.commit()
            return count
