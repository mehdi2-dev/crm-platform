from __future__ import annotations

import uuid

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from crm.modules.customers.adapters.outbound.models import customer_contacts, customers
from crm.modules.customers.application.ports import CustomerFilters
from crm.modules.customers.domain.model import Contact, Customer
from crm.shared.application.pagination import Page, PageRequest
from crm.shared.domain.access import AccessScope, ScopeKind


def scope_filter(query, scope: AccessScope):
    """Merkezi kapsam filtresi (ADR-0005): kapsam dışı kayıt hiç dönmez."""
    if scope.kind is ScopeKind.TEAM:
        return query.where(customers.c.team_id == scope.team_id)
    if scope.kind is ScopeKind.OWNER:
        return query.where(customers.c.owner_id == scope.user_id)
    return query


class SqlCustomerRepository:
    def __init__(self, session: Session) -> None:
        self._s = session

    def get(
        self, customer_id: uuid.UUID, scope: AccessScope, *, for_update: bool = False
    ) -> Customer | None:
        query = scope_filter(
            select(Customer).where(customers.c.id == customer_id, customers.c.deleted_at.is_(None)),
            scope,
        )
        if for_update:
            query = query.with_for_update()
        return self._s.scalars(query).first()

    def add(self, customer: Customer) -> None:
        self._s.add(customer)
        self._s.flush()

    def list(
        self, scope: AccessScope, filters: CustomerFilters, page: PageRequest
    ) -> Page[Customer]:
        query = scope_filter(select(Customer).where(customers.c.deleted_at.is_(None)), scope)
        for column, value in (
            (customers.c.type, filters.type),
            (customers.c.owner_id, filters.owner_id),
            (customers.c.team_id, filters.team_id),
        ):
            if value is not None:
                query = query.where(column == value)
        if filters.city:
            query = query.where(func.lower(customers.c.city) == filters.city.strip().lower())
        if filters.q:
            pattern = f"%{filters.q.strip()}%"
            query = query.where(
                or_(
                    customers.c.display_name.ilike(pattern),
                    customers.c.email_normalized.ilike(pattern),
                    customers.c.tax_number == filters.q.strip(),
                )
            )
        total = self._s.scalar(select(func.count()).select_from(query.subquery())) or 0
        rows = self._s.scalars(
            query.order_by(customers.c.created_at.desc(), customers.c.id)
            .offset(page.offset)
            .limit(page.page_size)
        ).all()
        return Page(list(rows), page.page, page.page_size, total)

    def contacts(self, customer_id: uuid.UUID) -> list[Contact]:
        query = (
            select(Contact)
            .where(
                customer_contacts.c.customer_id == customer_id,
                customer_contacts.c.deleted_at.is_(None),
            )
            .order_by(customer_contacts.c.is_primary.desc(), customer_contacts.c.full_name)
        )
        return list(self._s.scalars(query))

    def get_contact(self, customer_id: uuid.UUID, contact_id: uuid.UUID) -> Contact | None:
        query = select(Contact).where(
            customer_contacts.c.id == contact_id,
            customer_contacts.c.customer_id == customer_id,
            customer_contacts.c.deleted_at.is_(None),
        )
        return self._s.scalars(query.with_for_update()).first()

    def add_contact(self, contact: Contact) -> None:
        self._s.add(contact)
        self._s.flush()

    def clear_primary(self, customer_id: uuid.UUID, except_id: uuid.UUID | None) -> None:
        query = update(customer_contacts).where(
            customer_contacts.c.customer_id == customer_id, customer_contacts.c.is_primary
        )
        if except_id is not None:
            query = query.where(customer_contacts.c.id != except_id)
        self._s.execute(query.values(is_primary=False))
        self._s.flush()

    def open_records_of(self, owner_id: uuid.UUID) -> list[Customer]:
        query = select(Customer).where(
            customers.c.owner_id == owner_id, customers.c.deleted_at.is_(None)
        )
        return list(self._s.scalars(query.with_for_update()))
