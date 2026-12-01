"""Teklif: değişmez versiyonlar, fiyat snapshot'ı, indirim hesabı ve onay akışı
(is-kurallari §2 ve §4, ADR-0007, ADR-0008)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Any

from crm.shared.domain.errors import Conflict, Forbidden, ValidationFailed

CENT = Decimal("0.01")
HUNDRED = Decimal(100)


def q2(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


class QuoteStatus(StrEnum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"
    CONVERTED = "converted"
    SUPERSEDED = "superseded"


EXPIRABLE = frozenset({QuoteStatus.DRAFT, QuoteStatus.PENDING_APPROVAL, QuoteStatus.APPROVED})
REVISABLE = frozenset({QuoteStatus.DRAFT, QuoteStatus.APPROVED, QuoteStatus.REJECTED})


def invalid_transition(message: str) -> Conflict:
    return Conflict("invalid_state_transition", message)


@dataclass(eq=False)
class QuoteLine:
    id: uuid.UUID
    line_no: int
    product_id: uuid.UUID
    sku: str
    product_name: str
    product_type: str
    category_id: uuid.UUID
    category_name: str
    unit_price: Decimal
    vat_rate: Decimal
    quantity: int
    discount_rate: Decimal
    line_subtotal: Decimal = Decimal(0)
    line_discount: Decimal = Decimal(0)
    line_net: Decimal = Decimal(0)
    line_vat: Decimal = Decimal(0)
    line_total: Decimal = Decimal(0)
    quote_version_id: uuid.UUID | None = None

    def snapshot(self) -> dict[str, Any]:
        return {
            k: getattr(self, k)
            for k in (
                "line_no",
                "product_id",
                "sku",
                "product_name",
                "product_type",
                "category_id",
                "category_name",
                "quantity",
                "unit_price",
                "vat_rate",
                "discount_rate",
                "line_subtotal",
                "line_discount",
                "line_net",
                "line_vat",
                "line_total",
            )
        }


@dataclass(frozen=True, slots=True)
class Totals:
    subtotal: Decimal
    discount_total: Decimal
    net_total: Decimal
    vat_total: Decimal
    grand_total: Decimal
    effective_discount_rate: Decimal


def price(lines: list[QuoteLine], header_discount_rate: Decimal) -> Totals:
    """Her adımda 2 haneye ROUND_HALF_UP (is-kurallari §4). Genel indirim her kaleme çarpımsal
    uygulanır; böylece KDV kalem bazında doğru kalır."""
    header = Decimal(1) - header_discount_rate / HUNDRED
    for line in lines:
        line.line_subtotal = q2(line.unit_price * line.quantity)
        keep = (Decimal(1) - line.discount_rate / HUNDRED) * header
        line.line_discount = q2(line.line_subtotal * (Decimal(1) - keep))
        line.line_net = line.line_subtotal - line.line_discount
        line.line_vat = q2(line.line_net * line.vat_rate / HUNDRED)
        line.line_total = line.line_net + line.line_vat
    subtotal = sum((li.line_subtotal for li in lines), Decimal(0))
    discount = sum((li.line_discount for li in lines), Decimal(0))
    return Totals(
        subtotal=subtotal,
        discount_total=discount,
        net_total=sum((li.line_net for li in lines), Decimal(0)),
        vat_total=sum((li.line_vat for li in lines), Decimal(0)),
        grand_total=sum((li.line_total for li in lines), Decimal(0)),
        effective_discount_rate=q2(discount / subtotal * HUNDRED) if subtotal else Decimal("0.00"),
    )


@dataclass(eq=False)
class QuoteVersion:
    id: uuid.UUID
    quote_id: uuid.UUID
    version_no: int
    status: QuoteStatus
    valid_until: date
    header_discount_rate: Decimal
    created_by: uuid.UUID
    created_at: datetime
    currency: str = "TRY"
    subtotal: Decimal = Decimal(0)
    discount_total: Decimal = Decimal(0)
    net_total: Decimal = Decimal(0)
    vat_total: Decimal = Decimal(0)
    grand_total: Decimal = Decimal(0)
    effective_discount_rate: Decimal = Decimal(0)
    notes: str | None = None
    approval_required: bool | None = None
    discount_threshold: Decimal | None = None
    submitted_by: uuid.UUID | None = None
    submitted_at: datetime | None = None
    decided_by: uuid.UUID | None = None
    decided_at: datetime | None = None
    decision_reason: str | None = None
    lines: list[QuoteLine] = field(default_factory=list)

    def apply_totals(self) -> None:
        totals = price(self.lines, self.header_discount_rate)
        for name in Totals.__slots__:
            setattr(self, name, getattr(totals, name))

    def totals(self) -> dict[str, Decimal]:
        return {name: getattr(self, name) for name in Totals.__slots__} | {
            "header_discount_rate": self.header_discount_rate
        }

    def is_expired(self, today: date) -> bool:
        """`valid_until` günü sonuna kadar geçerlidir (İstanbul günü, is-kurallari §11)."""
        return QuoteStatus(self.status) in EXPIRABLE and self.valid_until < today


@dataclass(eq=False)
class Quote:
    id: uuid.UUID
    quote_number: str
    customer_id: uuid.UUID
    owner_id: uuid.UUID
    team_id: uuid.UUID | None
    status: QuoteStatus
    current_version_no: int
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime

    def _set(self, version: QuoteVersion, status: QuoteStatus, now: datetime) -> None:
        version.status = status
        self.status = status
        self.updated_at = now

    def expire_if_due(self, version: QuoteVersion, today: date, now: datetime) -> bool:
        if version.is_expired(today):
            self._set(version, QuoteStatus.EXPIRED, now)
            return True
        return False

    def submit(
        self, version: QuoteVersion, threshold: Decimal, actor_id: uuid.UUID, now: datetime
    ) -> bool:
        """Efektif indirim eşikten büyükse onay gerekir; eşitse gerekmez. `True` → otomatik onay."""
        if QuoteStatus(version.status) is not QuoteStatus.DRAFT:
            raise invalid_transition("Yalnızca taslak teklif onaya gönderilebilir.")
        version.approval_required = version.effective_discount_rate > threshold
        version.discount_threshold = threshold
        version.submitted_by, version.submitted_at = actor_id, now
        if version.approval_required:
            self._set(version, QuoteStatus.PENDING_APPROVAL, now)
            return False
        version.decided_at = now
        self._set(version, QuoteStatus.APPROVED, now)
        return True

    def decide(
        self,
        version: QuoteVersion,
        approve: bool,
        actor_id: uuid.UUID,
        reason: str | None,
        now: datetime,
    ) -> None:
        if QuoteStatus(version.status) is not QuoteStatus.PENDING_APPROVAL:
            raise invalid_transition("Yalnızca onay bekleyen teklif onaylanır veya reddedilir.")
        if actor_id == self.owner_id:
            raise Forbidden("self_approval_forbidden", "Kendi teklifinizi onaylayamazsınız.")
        if not approve and not (reason or "").strip():
            raise ValidationFailed("reason_required", "Ret için gerekçe zorunlu.")
        version.decided_by, version.decided_at = actor_id, now
        version.decision_reason = (reason or "").strip() or None
        self._set(version, QuoteStatus.APPROVED if approve else QuoteStatus.REJECTED, now)

    def revise(self, current: QuoteVersion, new: QuoteVersion, now: datetime) -> None:
        status = QuoteStatus(current.status)
        if status is QuoteStatus.PENDING_APPROVAL:
            raise invalid_transition("Onay bekleyen teklif revize edilemez; önce karar verilmeli.")
        if status not in REVISABLE:
            raise invalid_transition(f"{status} durumundaki teklif revize edilemez.")
        current.status = QuoteStatus.SUPERSEDED
        self.current_version_no = new.version_no
        self._set(new, QuoteStatus.DRAFT, now)

    def mark_converted(self, version: QuoteVersion, now: datetime) -> None:
        self._set(version, QuoteStatus.CONVERTED, now)
