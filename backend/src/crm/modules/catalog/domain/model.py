"""Katalog: kategori, ürün (fiziksel/hizmet) ve stok hareketleri (er.md §2.5, ADR-0024)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any

from crm.shared.domain.errors import Conflict, ValidationFailed

TWO = Decimal("0.01")


class ProductType(StrEnum):
    PHYSICAL = "physical"
    SERVICE = "service"


class MovementType(StrEnum):
    SALE = "sale"
    CANCEL_RETURN = "cancel_return"
    MANUAL_ADJUSTMENT = "manual_adjustment"


def money(value: Any, field: str = "unit_price") -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValidationFailed("validation_error", f"{field} geçerli bir tutar olmalı.") from exc
    if not number.is_finite() or number < 0 or number != number.quantize(TWO):
        raise ValidationFailed(
            "validation_error", f"{field} 0 veya pozitif, en fazla 2 ondalıklı olmalı."
        )
    return number.quantize(TWO)


def rate(value: Any, field: str) -> Decimal:
    number = money(value, field)
    if number > 100:
        raise ValidationFailed("validation_error", f"{field} 0 ile 100 arasında olmalı.")
    return number


@dataclass(eq=False)
class Category:
    id: uuid.UUID
    name: str
    is_active: bool
    created_at: datetime
    updated_at: datetime
    description: str | None = None
    deleted_at: datetime | None = None
    deleted_by: uuid.UUID | None = None


@dataclass(eq=False)
class Product:
    id: uuid.UUID
    category_id: uuid.UUID
    sku: str
    name: str
    type: ProductType
    unit_price: Decimal
    vat_rate: Decimal
    is_active: bool
    created_at: datetime
    updated_at: datetime
    stock: int | None = None
    description: str | None = None
    deleted_at: datetime | None = None
    deleted_by: uuid.UUID | None = None

    @property
    def tracks_stock(self) -> bool:
        return ProductType(self.type) is ProductType.PHYSICAL

    def adjust_stock(self, delta: int) -> int:
        """Stoğu değiştirir; yeni değeri döner. Negatife düşemez (DB'de de CHECK var)."""
        if not self.tracks_stock:
            raise ValidationFailed("not_stock_tracked", "Hizmet ürünlerinde stok tutulmaz.")
        if delta == 0:
            raise ValidationFailed("validation_error", "Miktar sıfır olamaz.")
        if (self.stock or 0) + delta < 0:
            raise Conflict(
                "insufficient_stock",
                "Stok yetersiz.",
                errors=[{"product_id": str(self.id), "sku": self.sku,
                         "requested": -delta, "available": self.stock}],
            )  # fmt: skip
        self.stock = (self.stock or 0) + delta
        return self.stock

    def audit_view(self) -> dict[str, Any]:
        return {
            "sku": self.sku,
            "name": self.name,
            "category_id": self.category_id,
            "unit_price": self.unit_price,
            "vat_rate": self.vat_rate,
            "is_active": self.is_active,
            "stock": self.stock,
            "deleted_at": self.deleted_at,
        }


@dataclass(frozen=True, slots=True)
class ProductSnapshot:
    """Teklif kalemine kopyalanan ürün bilgisi (is-kurallari §4)."""

    product_id: uuid.UUID
    sku: str
    product_name: str
    product_type: ProductType
    category_id: uuid.UUID
    category_name: str
    unit_price: Decimal
    vat_rate: Decimal
    is_active: bool


@dataclass(frozen=True, slots=True)
class StockChange:
    product_id: uuid.UUID
    sku: str
    quantity_delta: int
    stock_after: int
