"""`CatalogCache` portunun Redis adaptörü (ADR-0023).

Tüm anahtarlar bir sürüm numarası taşır (`crm:catalog:v<n>:...`). Katalogda herhangi bir
değişiklik commit olunca sürüm bir artırılır; eski anahtarlar okunmaz ve TTL (5 dk) ile düşer.
Böylece tek bir `INCR` liste, detay ve kategori cache'lerinin hepsini geçersiz kılar.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import asdict, fields
from datetime import datetime
from decimal import Decimal
from typing import Any

from crm.modules.catalog.application.use_cases import ProductFilters
from crm.modules.catalog.domain.model import Category, Product, ProductType
from crm.platform.redis import RedisCache
from crm.shared.application.pagination import Page, PageRequest

VERSION_KEY = "crm:catalog:version"
TTL_SECONDS = 300


def _dump(obj: Any) -> dict[str, Any]:
    return asdict(obj)


def _load(cls, data: dict[str, Any]):
    converted: dict[str, Any] = {}
    for f in fields(cls):
        value = data.get(f.name)
        if value is None:
            converted[f.name] = None
        elif f.name == "id" or f.name.endswith("_id") or f.name == "deleted_by":
            converted[f.name] = uuid.UUID(value)
        elif f.name.endswith("_at"):
            converted[f.name] = datetime.fromisoformat(value)
        elif f.name in ("unit_price", "vat_rate"):
            converted[f.name] = Decimal(value)
        elif f.name == "type":
            converted[f.name] = ProductType(value)
        else:
            converted[f.name] = value
    return cls(**converted)


class RedisCatalogCache:
    def __init__(self, cache: RedisCache) -> None:
        self._cache = cache

    def _key(self, suffix: str) -> str:
        version = self._cache.get(VERSION_KEY)
        return f"crm:catalog:v{version or 0}:{suffix}"

    def _get(self, suffix: str) -> Any | None:
        return self._cache.get(self._key(suffix))

    def _put(self, suffix: str, value: Any) -> None:
        self._cache.set(self._key(suffix), value, TTL_SECONDS)

    # --- kategoriler -----------------------------------------------------------------
    def categories(self, include_inactive: bool) -> list[Category] | None:
        raw = self._get(f"categories:{'all' if include_inactive else 'active'}")
        return [_load(Category, item) for item in raw] if raw is not None else None

    def put_categories(self, include_inactive: bool, items: list[Category]) -> None:
        self._put(f"categories:{'all' if include_inactive else 'active'}",
                  [_dump(c) for c in items])  # fmt: skip

    # --- ürünler -----------------------------------------------------------------------
    def product(self, product_id: uuid.UUID) -> Product | None:
        raw = self._get(f"product:{product_id}")
        return _load(Product, raw) if raw is not None else None

    def put_product(self, product: Product) -> None:
        self._put(f"product:{product.id}", _dump(product))

    @staticmethod
    def _list_key(filters: ProductFilters, page: PageRequest) -> str:
        params = json.dumps([asdict(filters), page.page, page.page_size], default=str,
                            sort_keys=True)  # fmt: skip
        return "products:" + hashlib.sha256(params.encode()).hexdigest()[:32]

    def products(self, filters: ProductFilters, page: PageRequest) -> Page[Product] | None:
        raw = self._get(self._list_key(filters, page))
        if raw is None:
            return None
        return Page([_load(Product, i) for i in raw["items"]], raw["page"], raw["page_size"],
                    raw["total"])  # fmt: skip

    def put_products(self, filters: ProductFilters, page: PageRequest, result: Page[Product]):
        self._put(self._list_key(filters, page), {
            "items": [_dump(p) for p in result.items], "page": result.page,
            "page_size": result.page_size, "total": result.total,
        })  # fmt: skip

    def invalidate(self) -> None:
        self._cache.incr(VERSION_KEY)
