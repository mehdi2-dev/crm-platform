"""`catalog` modülünün diğer modüllere açılan tek girişi: ürün snapshot'ı ve stok servisi."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from typing import Any

from sqlalchemy.orm import Session

from crm.modules.catalog.adapters.outbound.sql import SqlCatalogRepository
from crm.modules.catalog.application.use_cases import allocate_stock, physical_quantities
from crm.modules.catalog.domain.model import MovementType, ProductSnapshot, StockChange


class CatalogGateway:
    def __init__(self, session: Session) -> None:
        self._repo = SqlCatalogRepository(session)

    def snapshots(self, product_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, ProductSnapshot]:
        return self._repo.snapshots(product_ids)

    def take_for_sale(
        self, lines: Iterable[Any], sale_id: uuid.UUID, by: uuid.UUID
    ) -> list[StockChange]:
        return allocate_stock(
            self._repo,
            physical_quantities(lines),
            movement=MovementType.SALE,
            sale_id=sale_id,
            by=by,
        )

    def return_for_cancel(
        self, lines: Iterable[Any], sale_id: uuid.UUID, by: uuid.UUID
    ) -> list[StockChange]:
        return allocate_stock(
            self._repo,
            physical_quantities(lines),
            movement=MovementType.CANCEL_RETURN,
            sale_id=sale_id,
            by=by,
        )
