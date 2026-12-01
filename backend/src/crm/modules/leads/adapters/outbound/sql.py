from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, insert, or_, select
from sqlalchemy.orm import Session

from crm.modules.leads.adapters.outbound.models import lead_assignments, lead_status_history, leads
from crm.modules.leads.application.ports import HistoryEntry, LeadFilters
from crm.modules.leads.domain.model import OPEN_STATUSES, Lead
from crm.shared.application.pagination import Page, PageRequest
from crm.shared.domain.access import AccessScope, ScopeKind


def scope_filter(query, scope: AccessScope):
    """Temsilci kendi lead'leri; yönetici ekibin (havuz dahil) lead'leri; admin hepsi."""
    if scope.kind is ScopeKind.TEAM:
        return query.where(leads.c.team_id == scope.team_id)
    if scope.kind is ScopeKind.OWNER:
        return query.where(leads.c.owner_id == scope.user_id)
    return query


class SqlLeadRepository:
    def __init__(self, session: Session) -> None:
        self._s = session

    def get(
        self, lead_id: uuid.UUID, scope: AccessScope, *, for_update: bool = False
    ) -> Lead | None:
        query = scope_filter(
            select(Lead).where(leads.c.id == lead_id, leads.c.deleted_at.is_(None)), scope
        )
        if for_update:
            query = query.with_for_update()
        return self._s.scalars(query).first()

    def add(self, lead: Lead) -> None:
        self._s.add(lead)
        self._s.flush()

    def list(self, scope: AccessScope, filters: LeadFilters, page: PageRequest) -> Page[Lead]:
        query = scope_filter(select(Lead).where(leads.c.deleted_at.is_(None)), scope)
        if filters.status:
            query = query.where(leads.c.status.in_(filters.status))
        for column, value in (
            (leads.c.owner_id, filters.owner_id),  # kapsamla kesişir (rest.md §1.4)
            (leads.c.team_id, filters.team_id),
            (leads.c.source, filters.source),
        ):
            if value is not None:
                query = query.where(column == value)
        if filters.unassigned is not None:
            column = leads.c.owner_id
            query = query.where(column.is_(None) if filters.unassigned else column.is_not(None))
        if filters.q:
            pattern = f"%{filters.q.strip()}%"
            query = query.where(
                or_(leads.c.contact_name.ilike(pattern), leads.c.company_name.ilike(pattern))
            )
        if filters.created_from:
            query = query.where(leads.c.created_at >= filters.created_from)
        if filters.created_to:
            query = query.where(leads.c.created_at <= filters.created_to)
        total = self._s.scalar(select(func.count()).select_from(query.subquery())) or 0
        rows = self._s.scalars(
            query.order_by(leads.c.created_at.desc(), leads.c.id)
            .offset(page.offset)
            .limit(page.page_size)
        ).all()
        return Page(list(rows), page.page, page.page_size, total)

    def save_status_changes(self, lead: Lead, changed_by: uuid.UUID | None, at: datetime) -> None:
        changes = list(lead.pending_changes)
        lead.pending_changes.clear()
        if changes:
            self._s.flush()
            self._s.execute(
                insert(lead_status_history),
                [
                    {
                        "lead_id": lead.id,
                        "from_status": str(c.from_status) if c.from_status else None,
                        "to_status": str(c.to_status),
                        "reason": c.reason,
                        "changed_by": changed_by,
                        "changed_at": at,
                    }
                    for c in changes
                ],
            )

    def record_assignment(self, lead_id, from_owner, to_owner, by, transferred, at) -> None:
        self._s.flush()
        self._s.execute(
            insert(lead_assignments).values(
                lead_id=lead_id, from_owner_id=from_owner, to_owner_id=to_owner,
                assigned_by=by, transferred_task_count=transferred, assigned_at=at,
            )
        )  # fmt: skip

    def history(self, lead_id: uuid.UUID) -> list[HistoryEntry]:
        status = [
            HistoryEntry("status", r.changed_at, r.changed_by, r.from_status, r.to_status, r.reason)
            for r in self._s.execute(
                select(lead_status_history).where(lead_status_history.c.lead_id == lead_id)
            )
        ]
        assignments = [
            HistoryEntry(
                "assignment",
                r.assigned_at,
                r.assigned_by,
                str(r.from_owner_id) if r.from_owner_id else None,
                str(r.to_owner_id),
            )  # fmt: skip
            for r in self._s.execute(
                select(lead_assignments).where(lead_assignments.c.lead_id == lead_id)
            )
        ]
        return sorted(status + assignments, key=lambda e: e.at)

    def open_records_of(self, owner_id: uuid.UUID) -> list[Lead]:
        query = select(Lead).where(
            leads.c.owner_id == owner_id,
            leads.c.status.in_(OPEN_STATUSES),
            leads.c.deleted_at.is_(None),
        )
        return list(self._s.scalars(query.with_for_update()))
