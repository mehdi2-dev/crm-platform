"""Katalog use case'leri (rest.md §2.5) ve diğer modüllerin kullandığı stok servisi."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any, Protocol

from crm.modules.catalog.domain.model import (
    Category,
    MovementType,
    Product,
    ProductSnapshot,
    ProductType,
    StockChange,
    money,
    rate,
)
from crm.shared.application.pagination import Page, PageRequest
from crm.shared.application.ports import Clock, UnitOfWork
from crm.shared.domain.access import Actor
from crm.shared.domain.errors import Conflict, NotFound, ValidationFailed


@dataclass(frozen=True, slots=True)
class ProductFilters:
    category_id: uuid.UUID | None = None
    type: ProductType | None = None
    is_active: bool | None = None
    q: str | None = None
    sort: str = "name"


class CatalogRepository(Protocol):
    def categories(self, include_inactive: bool) -> list[Category]: ...
    def get_category(
        self, category_id: uuid.UUID, *, for_update: bool = False
    ) -> Category | None: ...
    def category_name_exists(self, name: str, exclude_id: uuid.UUID | None = None) -> bool: ...
    def add(self, item: Any) -> None: ...
    def active_products_in(self, category_id: uuid.UUID) -> int: ...
    def get_product(self, product_id: uuid.UUID, *, for_update: bool = False) -> Product | None: ...
    def sku_exists(self, sku: str) -> bool: ...
    def products(self, filters: ProductFilters, page: PageRequest) -> Page[Product]: ...
    def lock_products_ordered(
        self, product_ids: Iterable[uuid.UUID]
    ) -> dict[uuid.UUID, Product]: ...
    def snapshots(self, product_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, ProductSnapshot]: ...
    def add_movement(
        self,
        product: Product,
        movement: MovementType,
        delta: int,
        *,
        sale_id: uuid.UUID | None,
        reason: str | None,
        by: uuid.UUID | None,
    ) -> None: ...
    def movements(self, product_id: uuid.UUID, page: PageRequest) -> Page[dict]: ...


class ProductUsage(Protocol):
    def in_use(self, product_id: uuid.UUID) -> bool: ...


class CatalogUnitOfWork(UnitOfWork, Protocol):
    catalog: CatalogRepository
    usage: ProductUsage


UowFactory = Callable[[], CatalogUnitOfWork]


class Categories:
    def __init__(self, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    def list(self, actor: Actor) -> list[Category]:
        actor.require("catalog.read")
        with self._uow() as uow:
            return uow.catalog.categories(include_inactive=actor.has("catalog.manage"))

    def create(self, actor: Actor, name: str, description: str | None) -> Category:
        actor.require("catalog.manage")
        name = " ".join(name.split())
        now = self._clock.now()
        with self._uow() as uow:
            if uow.catalog.category_name_exists(name):
                raise Conflict("category_name_taken", "Bu adda bir kategori var.")
            category = Category(uuid.uuid4(), name, True, now, now, description)
            uow.catalog.add(category)
            uow.audit.record(
                actor=actor,
                action="category.created",
                entity_type="category",
                entity_id=str(category.id),
                after={"name": name},
            )
            uow.commit()
            return category

    def update(self, actor: Actor, category_id: uuid.UUID, changes: dict[str, Any]) -> Category:
        actor.require("catalog.manage")
        with self._uow() as uow:
            category = uow.catalog.get_category(category_id, for_update=True)
            if category is None:
                raise NotFound()
            before = {
                "name": category.name,
                "description": category.description,
                "is_active": category.is_active,
            }
            if "name" in changes:
                name = " ".join(changes["name"].split())
                if uow.catalog.category_name_exists(name, exclude_id=category.id):
                    raise Conflict("category_name_taken", "Bu adda bir kategori var.")
                category.name = name
            if "description" in changes:
                category.description = changes["description"]
            if "is_active" in changes:
                category.is_active = bool(changes["is_active"])
            category.updated_at = self._clock.now()
            uow.audit.record(
                actor=actor,
                action="category.updated",
                entity_type="category",
                entity_id=str(category.id),
                before=before,
                after={
                    "name": category.name,
                    "description": category.description,
                    "is_active": category.is_active,
                },
            )
            uow.commit()
            return category

    def delete(self, actor: Actor, category_id: uuid.UUID) -> None:
        actor.require("catalog.manage")
        with self._uow() as uow:
            category = uow.catalog.get_category(category_id, for_update=True)
            if category is None:
                raise NotFound()
            if uow.catalog.active_products_in(category.id):
                raise Conflict("resource_in_use", "Kategoride ürün var.")
            category.deleted_at = self._clock.now()
            category.deleted_by = actor.user_id
            uow.audit.record(
                actor=actor,
                action="category.deleted",
                entity_type="category",
                entity_id=str(category.id),
                before={"name": category.name},
            )
            uow.commit()


@dataclass(frozen=True, slots=True)
class ProductData:
    category_id: uuid.UUID
    sku: str
    name: str
    type: ProductType
    unit_price: Any
    vat_rate: Any
    stock: int | None = None
    description: str | None = None


class Products:
    def __init__(self, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    def list(self, actor: Actor, filters: ProductFilters, page: PageRequest) -> Page[Product]:
        actor.require("catalog.read")
        if not actor.has("catalog.manage"):
            filters = ProductFilters(
                filters.category_id, filters.type, True, filters.q, filters.sort
            )
        with self._uow() as uow:
            return uow.catalog.products(filters, page)

    def get(self, actor: Actor, product_id: uuid.UUID) -> Product:
        actor.require("catalog.read")
        with self._uow() as uow:
            product = uow.catalog.get_product(product_id)
            if product is None or (not product.is_active and not actor.has("catalog.manage")):
                raise NotFound()
            return product

    def create(self, actor: Actor, data: ProductData) -> Product:
        actor.require("catalog.manage")
        now = self._clock.now()
        sku = data.sku.strip().upper()
        if not sku or not data.name.strip():
            raise ValidationFailed("validation_error", "SKU ve ad zorunlu.")
        if data.type is ProductType.SERVICE and data.stock is not None:
            raise ValidationFailed("not_stock_tracked", "Hizmet ürünlerinde stok girilmez.")
        if data.type is ProductType.PHYSICAL and (data.stock or 0) < 0:
            raise ValidationFailed("validation_error", "Stok negatif olamaz.")
        with self._uow() as uow:
            category = uow.catalog.get_category(data.category_id)
            if category is None:
                raise ValidationFailed("validation_error", "Kategori bulunamadı.")
            if uow.catalog.sku_exists(sku):
                raise Conflict("sku_taken", "Bu SKU kullanılmış (silinmiş ürünler dahil).")
            product = Product(
                id=uuid.uuid4(),
                category_id=category.id,
                sku=sku,
                name=data.name.strip(),
                type=data.type,
                unit_price=money(data.unit_price),
                vat_rate=rate(data.vat_rate, "vat_rate"),
                is_active=True,
                created_at=now,
                updated_at=now,
                description=data.description,
                stock=(data.stock or 0) if data.type is ProductType.PHYSICAL else None,
            )
            uow.catalog.add(product)
            if product.stock:
                uow.catalog.add_movement(
                    product,
                    MovementType.MANUAL_ADJUSTMENT,
                    product.stock,
                    sale_id=None,
                    reason="Açılış stoğu",
                    by=actor.user_id,
                )
            uow.audit.record(
                actor=actor,
                action="product.created",
                entity_type="product",
                entity_id=str(product.id),
                after=product.audit_view(),
            )
            uow.commit()
            return product

    def update(self, actor: Actor, product_id: uuid.UUID, changes: dict[str, Any]) -> Product:
        actor.require("catalog.manage")
        with self._uow() as uow:
            product = uow.catalog.get_product(product_id, for_update=True)
            if product is None:
                raise NotFound()
            before = product.audit_view()
            if "category_id" in changes:
                if uow.catalog.get_category(changes["category_id"]) is None:
                    raise ValidationFailed("validation_error", "Kategori bulunamadı.")
                product.category_id = changes["category_id"]
            if changes.get("name"):
                product.name = changes["name"].strip()
            if "description" in changes:
                product.description = changes["description"]
            if "unit_price" in changes:
                product.unit_price = money(changes["unit_price"])
            if "vat_rate" in changes:
                product.vat_rate = rate(changes["vat_rate"], "vat_rate")
            product.updated_at = self._clock.now()
            uow.audit.record(
                actor=actor,
                action="product.updated",
                entity_type="product",
                entity_id=str(product.id),
                before=before,
                after=product.audit_view(),
            )
            uow.commit()
            return product

    def set_active(self, actor: Actor, product_id: uuid.UUID, active: bool) -> Product:
        actor.require("catalog.manage")
        with self._uow() as uow:
            product = uow.catalog.get_product(product_id, for_update=True)
            if product is None:
                raise NotFound()
            before = product.audit_view()
            product.is_active = active
            product.updated_at = self._clock.now()
            uow.audit.record(
                actor=actor,
                action="product.activated" if active else "product.deactivated",
                entity_type="product",
                entity_id=str(product.id),
                before=before,
                after=product.audit_view(),
            )
            uow.commit()
            return product

    def delete(self, actor: Actor, product_id: uuid.UUID) -> None:
        actor.require("catalog.manage")
        with self._uow() as uow:
            product = uow.catalog.get_product(product_id, for_update=True)
            if product is None:
                raise NotFound()
            if uow.usage.in_use(product.id):
                raise Conflict(
                    "resource_in_use", "Teklif veya satışta kullanılan ürün silinemez; pasife alın."
                )
            before = product.audit_view()
            product.deleted_at = self._clock.now()
            product.deleted_by = actor.user_id
            product.is_active = False
            uow.audit.record(
                actor=actor,
                action="product.deleted",
                entity_type="product",
                entity_id=str(product.id),
                before=before,
                after=product.audit_view(),
            )
            uow.commit()

    def adjust_stock(self, actor: Actor, product_id: uuid.UUID, delta: int, reason: str) -> Product:
        actor.require("stock.adjust")
        if not reason or not reason.strip():
            raise ValidationFailed("reason_required", "Stok düzeltmesi için gerekçe zorunlu.")
        with self._uow() as uow:
            product = uow.catalog.get_product(product_id, for_update=True)
            if product is None:
                raise NotFound()
            before = product.audit_view()
            product.adjust_stock(delta)
            product.updated_at = self._clock.now()
            uow.catalog.add_movement(
                product,
                MovementType.MANUAL_ADJUSTMENT,
                delta,
                sale_id=None,
                reason=reason.strip(),
                by=actor.user_id,
            )
            uow.audit.record(
                actor=actor,
                action="stock.adjusted",
                entity_type="product",
                entity_id=str(product.id),
                before=before,
                after=product.audit_view() | {"reason": reason.strip()},
            )
            uow.commit()
            return product

    def movements(self, actor: Actor, product_id: uuid.UUID, page: PageRequest) -> Page[dict]:
        actor.require("catalog.read")
        with self._uow() as uow:
            if uow.catalog.get_product(product_id) is None:
                raise NotFound()
            return uow.catalog.movements(product_id, page)


def allocate_stock(
    repo: CatalogRepository,
    quantities: dict[uuid.UUID, int],
    *,
    movement: MovementType,
    sale_id: uuid.UUID,
    by: uuid.UUID | None,
) -> list[StockChange]:
    """Satış/iptal için stok değişimi (is-kurallari §5 adım 4-6). Ürünler id sırasıyla kilitlenir
    (deadlock önleme); satışta bir ürün bile yetersizse hiçbir şey değişmeden 409 döner."""
    products = repo.lock_products_ordered(quantities)
    sign = -1 if movement is MovementType.SALE else 1
    if movement is MovementType.SALE:
        short = [
            {
                "product_id": str(pid),
                "sku": products[pid].sku,
                "requested": qty,
                "available": products[pid].stock,
            }
            for pid, qty in sorted(quantities.items())
            if (products[pid].stock or 0) < qty
        ]
        if short:
            raise Conflict(
                "insufficient_stock", f"{len(short)} üründe stok yetersiz.", errors=short
            )
    changes = []
    for pid in sorted(quantities):
        product = products[pid]
        after = product.adjust_stock(sign * quantities[pid])
        repo.add_movement(
            product, movement, sign * quantities[pid], sale_id=sale_id, reason=None, by=by
        )
        changes.append(StockChange(pid, product.sku, sign * quantities[pid], after))
    return changes


def physical_quantities(lines: Iterable[Any]) -> dict[uuid.UUID, int]:
    totals: dict[uuid.UUID, int] = defaultdict(int)
    for line in lines:
        if ProductType(line.product_type) is ProductType.PHYSICAL:
            totals[line.product_id] += line.quantity
    return dict(totals)
