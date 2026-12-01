from __future__ import annotations

import uuid
from collections.abc import Iterable
from typing import Any

from sqlalchemy import func, insert, or_, select
from sqlalchemy.orm import Session

from crm.modules.catalog.adapters.outbound.models import (
    product_categories,
    products,
    stock_movements,
)
from crm.modules.catalog.application.use_cases import ProductFilters
from crm.modules.catalog.domain.model import (
    Category,
    MovementType,
    Product,
    ProductSnapshot,
    ProductType,
)
from crm.shared.application.pagination import Page, PageRequest

_SORTS = {
    "name": (products.c.name,),
    "-name": (products.c.name.desc(),),
    "unit_price": (products.c.unit_price,),
    "-unit_price": (products.c.unit_price.desc(),),
}


class SqlCatalogRepository:
    def __init__(self, session: Session) -> None:
        self._s = session

    def categories(self, include_inactive: bool) -> list[Category]:
        query = select(Category).where(product_categories.c.deleted_at.is_(None))
        if not include_inactive:
            query = query.where(product_categories.c.is_active)
        return list(self._s.scalars(query.order_by(product_categories.c.name)))

    def get_category(self, category_id: uuid.UUID, *, for_update: bool = False) -> Category | None:
        query = select(Category).where(
            product_categories.c.id == category_id, product_categories.c.deleted_at.is_(None)
        )
        return self._s.scalars(query.with_for_update() if for_update else query).first()

    def category_name_exists(self, name: str, exclude_id: uuid.UUID | None = None) -> bool:
        query = select(product_categories.c.id).where(
            func.lower(product_categories.c.name) == name.lower(),
            product_categories.c.deleted_at.is_(None),
        )
        if exclude_id is not None:
            query = query.where(product_categories.c.id != exclude_id)
        return self._s.execute(query).first() is not None

    def add(self, item: Any) -> None:
        self._s.add(item)
        self._s.flush()

    def active_products_in(self, category_id: uuid.UUID) -> int:
        query = select(func.count()).where(
            products.c.category_id == category_id, products.c.deleted_at.is_(None)
        )
        return self._s.scalar(query) or 0

    def get_product(self, product_id: uuid.UUID, *, for_update: bool = False) -> Product | None:
        query = select(Product).where(products.c.id == product_id, products.c.deleted_at.is_(None))
        return self._s.scalars(query.with_for_update() if for_update else query).first()

    def sku_exists(self, sku: str) -> bool:
        return (
            self._s.execute(select(products.c.id).where(products.c.sku == sku)).first() is not None
        )

    def products(self, filters: ProductFilters, page: PageRequest) -> Page[Product]:
        query = select(Product).where(products.c.deleted_at.is_(None))
        if filters.category_id:
            query = query.where(products.c.category_id == filters.category_id)
        if filters.type:
            query = query.where(products.c.type == filters.type)
        if filters.is_active is not None:
            query = query.where(products.c.is_active.is_(filters.is_active))
        if filters.q:
            pattern = f"%{filters.q.strip()}%"
            query = query.where(or_(products.c.name.ilike(pattern), products.c.sku.ilike(pattern)))
        total = self._s.scalar(select(func.count()).select_from(query.subquery())) or 0
        order = _SORTS.get(filters.sort, _SORTS["name"]) + (products.c.id,)
        rows = self._s.scalars(query.order_by(*order).offset(page.offset).limit(page.page_size))
        return Page(list(rows), page.page, page.page_size, total)

    def lock_products_ordered(self, product_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, Product]:
        """`SELECT … ORDER BY id FOR UPDATE`: iki satış aynı ürünleri hep aynı sırayla kilitler,
        böylece birbirini beklerken deadlock oluşmaz (ADR-0009). Pasif ürün de satılabilir."""
        ids = sorted(set(product_ids))
        if not ids:
            return {}
        query = (
            select(Product).where(products.c.id.in_(ids)).order_by(products.c.id).with_for_update()
        )
        return {p.id: p for p in self._s.scalars(query)}

    def snapshots(self, product_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, ProductSnapshot]:
        ids = list(set(product_ids))
        if not ids:
            return {}
        query = (
            select(products, product_categories.c.name.label("category_name"))
            .join(product_categories, product_categories.c.id == products.c.category_id)
            .where(products.c.id.in_(ids), products.c.deleted_at.is_(None))
        )
        return {
            row.id: ProductSnapshot(
                row.id,
                row.sku,
                row.name,
                ProductType(row.type),
                row.category_id,
                row.category_name,
                row.unit_price,
                row.vat_rate,
                row.is_active,
            )
            for row in self._s.execute(query)
        }

    def add_movement(self, product, movement, delta, *, sale_id, reason, by) -> None:
        self._s.flush()  # ürünün stok değişikliği önce yazılsın (stock_after tutarlı olsun)
        self._s.execute(
            insert(stock_movements).values(
                product_id=product.id,
                movement_type=MovementType(movement),
                quantity_delta=delta,
                stock_after=product.stock,
                sale_id=sale_id,
                reason=reason,
                created_by=by,
            )
        )

    def movements(self, product_id: uuid.UUID, page: PageRequest) -> Page[dict]:
        query = select(stock_movements).where(stock_movements.c.product_id == product_id)
        total = self._s.scalar(select(func.count()).select_from(query.subquery())) or 0
        rows = self._s.execute(
            query.order_by(stock_movements.c.created_at.desc(), stock_movements.c.id.desc())
            .offset(page.offset)
            .limit(page.page_size)
        ).mappings()
        return Page([dict(r) for r in rows], page.page, page.page_size, total)
