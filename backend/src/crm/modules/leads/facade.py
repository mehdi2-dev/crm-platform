"""`leads` modülünün diğer modüllere açılan tek girişi (mimari.md §3)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from crm.modules.leads.adapters.outbound.models import leads
from crm.modules.leads.domain.model import OPEN_STATUSES


@dataclass(frozen=True, slots=True)
class RecordMatch:
    match_field: str
    entity_type: str
    id: uuid.UUID
    display_name: str
    owner_id: uuid.UUID | None
    team_id: uuid.UUID | None


def find_open_lead_matches(
    session: Session,
    *,
    email: str | None,
    phone: str | None,
    tax_number: str | None,
    exclude_lead_id: uuid.UUID | None,
) -> list[RecordMatch]:
    """Açık (new/contacted/qualified), silinmemiş lead'lerde eşleşme (is-kurallari §3)."""
    conditions = [
        (field, column == value)
        for field, column, value in (
            ("email", leads.c.email_normalized, email),
            ("tax_number", leads.c.tax_number, tax_number),
            ("phone", leads.c.phone_normalized, phone),
        )
        if value
    ]
    if not conditions:
        return []
    query = select(leads).where(
        leads.c.status.in_(OPEN_STATUSES),
        leads.c.deleted_at.is_(None),
        or_(*(c for _, c in conditions)),
    )
    if exclude_lead_id is not None:
        query = query.where(leads.c.id != exclude_lead_id)
    matches = []
    for row in session.execute(query).mappings():
        for field, _ in conditions:
            column = {"email": "email_normalized", "tax_number": "tax_number"}.get(
                field, "phone_normalized"
            )
            if row[column] == {"email": email, "tax_number": tax_number, "phone": phone}[field]:
                name = row["company_name"] or row["contact_name"]
                matches.append(
                    RecordMatch(field, "lead", row["id"], name, row["owner_id"], row["team_id"])
                )
    return matches


def move_open_leads(session: Session, owner_id: uuid.UUID, team_id: uuid.UUID | None) -> int:
    """Kullanıcının ekibi değişince açık lead'lerinin `team_id`'si taşınır (EK-12)."""
    result = session.execute(
        update(leads)
        .where(
            leads.c.owner_id == owner_id,
            leads.c.status.in_(OPEN_STATUSES),
            leads.c.deleted_at.is_(None),
        )
        .values(team_id=team_id)
    )
    return result.rowcount


def lead_record(session: Session, lead_id: uuid.UUID, scope=None) -> RecordMatch | None:
    """Görevler ve aktiviteler için lead özeti; `scope` verilirse kapsam dışı kayıt None."""
    from crm.modules.leads.adapters.outbound.sql import scope_filter

    query = select(leads).where(leads.c.id == lead_id, leads.c.deleted_at.is_(None))
    if scope is not None:
        query = scope_filter(query, scope)
    row = session.execute(query).mappings().first()
    if row is None:
        return None
    name = row["company_name"] or row["contact_name"]
    return RecordMatch("", "lead", row["id"], name, row["owner_id"], row["team_id"])
