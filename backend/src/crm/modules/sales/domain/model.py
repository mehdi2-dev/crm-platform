"""Satış ve iptal kuralları (is-kurallari §5-6, ADR-0009, ADR-0010)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Any

from crm.shared.domain.errors import Conflict, Forbidden, ValidationFailed

CANCEL_WINDOW = timedelta(days=30)  # 720 saat


class SaleStatus(StrEnum):
    COMPLETED = "completed"
    CANCELLED = "cancelled"


@dataclass(eq=False)
class SaleLine:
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
    line_subtotal: Decimal
    line_discount: Decimal
    line_net: Decimal
    line_vat: Decimal
    line_total: Decimal
    sale_id: uuid.UUID | None = None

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


@dataclass(eq=False)
class Sale:
    id: uuid.UUID
    sale_number: str
    quote_id: uuid.UUID
    quote_version_id: uuid.UUID
    customer_id: uuid.UUID
    owner_id: uuid.UUID
    team_id: uuid.UUID | None
    status: SaleStatus
    header_discount_rate: Decimal
    subtotal: Decimal
    discount_total: Decimal
    net_total: Decimal
    vat_total: Decimal
    grand_total: Decimal
    effective_discount_rate: Decimal
    sold_at: datetime
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime
    currency: str = "TRY"
    cancelled_at: datetime | None = None
    cancelled_by: uuid.UUID | None = None
    cancel_reason: str | None = None
    lines: list[SaleLine] = field(default_factory=list)

    def totals(self) -> dict[str, Decimal]:
        return {
            k: getattr(self, k)
            for k in (
                "subtotal",
                "discount_total",
                "net_total",
                "vat_total",
                "grand_total",
                "effective_discount_rate",
                "header_discount_rate",
            )
        }

    def within_cancel_window(self, now: datetime) -> bool:
        return now - self.sold_at <= CANCEL_WINDOW

    def cancel(
        self, actor_id: uuid.UUID, reason: str | None, now: datetime, *, late_allowed: bool
    ) -> None:
        if SaleStatus(self.status) is not SaleStatus.COMPLETED:
            raise Conflict("invalid_state_transition", "Satış zaten iptal edilmiş.")
        if not self.within_cancel_window(now) and not late_allowed:
            raise Forbidden(
                "cancel_window_expired", "30 günü geçen satışı yalnızca yönetici iptal edebilir."
            )
        if not (reason or "").strip():
            raise ValidationFailed("reason_required", "İptal gerekçesi zorunlu.")
        self.status = SaleStatus.CANCELLED
        self.cancelled_at, self.cancelled_by = now, actor_id
        self.cancel_reason = reason.strip()
        self.updated_at = now
