from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from crm.modules.quotes.adapters.outbound.models import quote_lines, quote_versions, quotes
from crm.modules.quotes.application.ports import QuoteFilters
from crm.modules.quotes.domain.model import EXPIRABLE, Quote, QuoteVersion
from crm.shared.application.pagination import Page, PageRequest
from crm.shared.domain.access import AccessScope, ScopeKind


def scope_filter(query, scope: AccessScope):
    if scope.kind is ScopeKind.TEAM:
        return query.where(quotes.c.team_id == scope.team_id)
    if scope.kind is ScopeKind.OWNER:
        return query.where(quotes.c.owner_id == scope.user_id)
    return query


class SqlQuoteRepository:
    def __init__(self, session: Session) -> None:
        self._s = session

    def get(
        self, quote_id: uuid.UUID, scope: AccessScope, *, for_update: bool = False
    ) -> Quote | None:
        query = scope_filter(select(Quote).where(quotes.c.id == quote_id), scope)
        return self._s.scalars(query.with_for_update() if for_update else query).first()

    def version(self, quote_id: uuid.UUID, version_no: int) -> QuoteVersion | None:
        query = select(QuoteVersion).where(
            quote_versions.c.quote_id == quote_id, quote_versions.c.version_no == version_no
        )
        return self._s.scalars(query).first()

    def versions(self, quote_id: uuid.UUID) -> list[QuoteVersion]:
        query = (
            select(QuoteVersion)
            .where(quote_versions.c.quote_id == quote_id)
            .order_by(quote_versions.c.version_no.desc())
        )
        return list(self._s.scalars(query))

    def add(self, quote: Quote, version: QuoteVersion) -> None:
        self._s.add(quote)
        self._s.add(version)
        self._s.flush()

    def add_version(self, version: QuoteVersion) -> None:
        self._s.add(version)
        self._s.flush()

    def list(self, scope: AccessScope, filters: QuoteFilters, page: PageRequest) -> Page[Quote]:
        query = scope_filter(select(Quote), scope)
        if filters.status:
            query = query.where(quotes.c.status.in_(filters.status))
        for column, value in (
            (quotes.c.customer_id, filters.customer_id),
            (quotes.c.owner_id, filters.owner_id),
            (quotes.c.team_id, filters.team_id),
        ):
            if value is not None:
                query = query.where(column == value)
        if filters.valid_until_from or filters.valid_until_to:
            current = (
                select(quote_versions.c.valid_until)
                .where(
                    quote_versions.c.quote_id == quotes.c.id,
                    quote_versions.c.version_no == quotes.c.current_version_no,
                )
                .scalar_subquery()
            )
            if filters.valid_until_from:
                query = query.where(current >= filters.valid_until_from)
            if filters.valid_until_to:
                query = query.where(current <= filters.valid_until_to)
        if filters.q:
            query = query.where(quotes.c.quote_number.ilike(f"%{filters.q.strip()}%"))
        total = self._s.scalar(select(func.count()).select_from(query.subquery())) or 0
        rows = self._s.scalars(
            query.order_by(quotes.c.created_at.desc(), quotes.c.id)
            .offset(page.offset)
            .limit(page.page_size)
        )
        return Page(list(rows), page.page, page.page_size, total)

    def next_number(self, year: int) -> str:
        value = self._s.scalar(select(func.nextval("quote_number_seq")))
        return f"TKF-{year}-{value:06d}"

    def due_for_expiry(self, today: date, limit: int) -> list[Quote]:
        current = (
            select(quote_versions.c.quote_id)
            .where(
                quote_versions.c.quote_id == quotes.c.id,
                quote_versions.c.version_no == quotes.c.current_version_no,
                quote_versions.c.status.in_(EXPIRABLE),
                quote_versions.c.valid_until < today,
            )
            .exists()
        )
        query = select(Quote).where(current).limit(limit).with_for_update(skip_locked=True)
        return list(self._s.scalars(query))


def customer_has_quotes(session: Session, customer_id: uuid.UUID) -> bool:
    return bool(session.scalar(select(exists().where(quotes.c.customer_id == customer_id))))


def product_in_quotes(session: Session, product_id: uuid.UUID) -> bool:
    return bool(session.scalar(select(exists().where(quote_lines.c.product_id == product_id))))
