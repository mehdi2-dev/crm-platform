"""`customers` modülünün diğer modüllere açılan tek girişi (mimari.md §3)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from crm.modules.customers.adapters.outbound.models import customer_contacts, customers
from crm.modules.customers.adapters.outbound.sql import SqlCustomerRepository
from crm.modules.customers.application.use_cases import CustomerData, new_customer
from crm.modules.customers.domain.model import CustomerType
from crm.shared.domain.access import Actor
from crm.shared.domain.errors import ValidationFailed


@dataclass(frozen=True, slots=True)
class RecordMatch:
    match_field: str
    entity_type: str
    id: uuid.UUID
    display_name: str
    owner_id: uuid.UUID | None
    team_id: uuid.UUID | None


def find_customer_matches(
    session: Session,
    *,
    email: str | None,
    phone: str | None,
    tax_number: str | None,
    exclude_customer_id: uuid.UUID | None,
) -> list[RecordMatch]:
    """Silinmemiş müşterilerde (e-posta, vergi no, telefon) ve iletişim kişilerinde
    (e-posta, telefon) eşleşme."""
    matches: list[RecordMatch] = []
    wanted = {"email": email, "tax_number": tax_number, "phone": phone}
    columns = {"email": "email_normalized", "tax_number": "tax_number", "phone": "phone_normalized"}
    conditions = [customers.c[columns[f]] == v for f, v in wanted.items() if v]
    if conditions:
        query = select(customers).where(customers.c.deleted_at.is_(None), or_(*conditions))
        if exclude_customer_id is not None:
            query = query.where(customers.c.id != exclude_customer_id)
        for row in session.execute(query).mappings():
            for field, value in wanted.items():
                if value and row[columns[field]] == value:
                    matches.append(
                        RecordMatch(field, "customer", row["id"], row["display_name"],
                                    row["owner_id"], row["team_id"])
                    )  # fmt: skip
    contact_conditions = [
        customer_contacts.c[columns[f]] == wanted[f] for f in ("email", "phone") if wanted[f]
    ]
    if contact_conditions:
        query = (
            select(customer_contacts, customers.c.owner_id, customers.c.team_id)
            .join(customers, customers.c.id == customer_contacts.c.customer_id)
            .where(
                customer_contacts.c.deleted_at.is_(None),
                customers.c.deleted_at.is_(None),
                or_(*contact_conditions),
            )
        )
        if exclude_customer_id is not None:
            query = query.where(customers.c.id != exclude_customer_id)
        for row in session.execute(query).mappings():
            for field in ("email", "phone"):
                if wanted[field] and row[columns[field]] == wanted[field]:
                    matches.append(
                        RecordMatch(field, "customer_contact", row["customer_id"],
                                    row["full_name"], row["owner_id"], row["team_id"])
                    )  # fmt: skip
    return matches


class CustomerCreator:
    """leads dönüştürmesi için: müşteriyi lead'in transaction'ında oluşturur."""

    def __init__(self, session: Session, uow: Any) -> None:
        self._repo = SqlCustomerRepository(session)
        self._uow = uow

    def create_from_lead(
        self, actor: Actor, data: dict[str, Any], *, owner_id: uuid.UUID,
        team_id: uuid.UUID | None, lead_id: uuid.UUID, now: datetime,
    ) -> uuid.UUID:  # fmt: skip
        try:
            payload = CustomerData(**{**data, "type": CustomerType(data.get("type"))})
        except (TypeError, ValueError) as exc:
            raise ValidationFailed(
                "validation_error", "Müşteri bilgileri eksik veya hatalı."
            ) from exc
        view = _CustomersView(self._repo, self._uow)
        customer = new_customer(
            view, actor, payload, owner_id=owner_id, team_id=team_id, now=now,
            source_lead_id=lead_id,
        )  # fmt: skip
        return customer.id

    def visible(self, actor: Actor, customer_id: uuid.UUID) -> bool:
        return self._repo.get(customer_id, actor.scope) is not None


class _CustomersView:
    """`new_customer`'ın beklediği kadarlık bir CustomersUnitOfWork görünümü."""

    def __init__(self, repo: SqlCustomerRepository, uow: Any) -> None:
        self.customers = repo
        self.duplicates = uow.duplicates
        self.audit = uow.audit


def move_customers(session: Session, owner_id: uuid.UUID, team_id: uuid.UUID | None) -> int:
    result = session.execute(
        update(customers)
        .where(customers.c.owner_id == owner_id, customers.c.deleted_at.is_(None))
        .values(team_id=team_id)
    )
    return result.rowcount


def customer_snapshot(session: Session, customer_id: uuid.UUID, actor: Actor | None) -> dict | None:
    """CustomerSnapshot (events.md §1). `actor` verilirse kapsam kontrolü yapılır."""
    repo = SqlCustomerRepository(session)
    from crm.shared.domain.access import AccessScope

    customer = repo.get(customer_id, actor.scope if actor else AccessScope.system())
    if customer is None:
        return None
    return {
        "customer_id": customer.id, "type": str(customer.type),
        "display_name": customer.display_name, "tax_office": customer.tax_office,
        "tax_number": customer.tax_number, "email": customer.email, "phone": customer.phone,
        "address": customer.address, "city": customer.city,
    }  # fmt: skip


def customer_record(session: Session, customer_id: uuid.UUID, scope=None) -> RecordMatch | None:
    from crm.modules.customers.adapters.outbound.sql import scope_filter

    query = select(customers).where(customers.c.id == customer_id, customers.c.deleted_at.is_(None))
    if scope is not None:
        query = scope_filter(query, scope)
    row = session.execute(query).mappings().first()
    if row is None:
        return None
    return RecordMatch(
        "", "customer", row["id"], row["display_name"], row["owner_id"], row["team_id"]
    )
