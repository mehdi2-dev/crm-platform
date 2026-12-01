from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from crm.modules.sales.adapters.outbound.models import sales
from crm.modules.sales.application.use_cases import SaleFilters
from crm.modules.sales.domain.model import Sale
from crm.shared.application.pagination import Page, PageRequest
from crm.shared.domain.access import AccessScope, ScopeKind


def scope_filter(query, scope: AccessScope):
    if scope.kind is ScopeKind.TEAM:
        return query.where(sales.c.team_id == scope.team_id)
    if scope.kind is ScopeKind.OWNER:
        return query.where(sales.c.owner_id == scope.user_id)
    return query


class SqlSaleRepository:
    def __init__(self, session: Session) -> None:
        self._s = session

    def get(
        self, sale_id: uuid.UUID, scope: AccessScope, *, for_update: bool = False
    ) -> Sale | None:
        query = scope_filter(select(Sale).where(sales.c.id == sale_id), scope)
        return self._s.scalars(query.with_for_update() if for_update else query).first()

    def add(self, sale: Sale) -> None:
        self._s.add(sale)
        self._s.flush()

    def list(self, scope: AccessScope, filters: SaleFilters, page: PageRequest) -> Page[Sale]:
        query = scope_filter(select(Sale), scope)
        for column, value in (
            (sales.c.status, filters.status),
            (sales.c.owner_id, filters.owner_id),
            (sales.c.team_id, filters.team_id),
            (sales.c.customer_id, filters.customer_id),
        ):
            if value is not None:
                query = query.where(column == value)
        if filters.sold_from:
            query = query.where(sales.c.sold_at >= filters.sold_from)
        if filters.sold_to:
            query = query.where(sales.c.sold_at <= filters.sold_to)
        total = self._s.scalar(select(func.count()).select_from(query.subquery())) or 0
        rows = self._s.scalars(
            query.order_by(sales.c.sold_at.desc(), sales.c.id)
            .offset(page.offset)
            .limit(page.page_size)
        )
        return Page(list(rows), page.page, page.page_size, total)

    def next_number(self, year: int) -> str:
        value = self._s.scalar(select(func.nextval("sale_number_seq")))
        return f"STS-{year}-{value:06d}"
