from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from crm.modules.tasks.adapters.outbound.models import interactions, notes, tasks
from crm.modules.tasks.application.ports import TaskFilters
from crm.modules.tasks.domain.model import Interaction, Note, Task, TaskSource, TaskStatus
from crm.shared.application.pagination import Page, PageRequest
from crm.shared.domain.access import AccessScope, ScopeKind

_SORTS = {
    "due_at": (tasks.c.due_at,),
    "-due_at": (tasks.c.due_at.desc(),),
    "priority": (tasks.c.priority,),
    "created_at": (tasks.c.created_at,),
    "-created_at": (tasks.c.created_at.desc(),),
}


def scope_filter(query, scope: AccessScope):
    """Görevde sahiplik kolonu `assignee_id` (is-kurallari §9)."""
    if scope.kind is ScopeKind.TEAM:
        return query.where(tasks.c.team_id == scope.team_id)
    if scope.kind is ScopeKind.OWNER:
        return query.where(tasks.c.assignee_id == scope.user_id)
    return query


def _page(session: Session, query, page: PageRequest, order) -> tuple[list, int]:
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(query.order_by(*order).offset(page.offset).limit(page.page_size))
    return list(rows), total


class SqlTaskRepository:
    def __init__(self, session: Session) -> None:
        self._s = session

    def get(
        self, task_id: uuid.UUID, scope: AccessScope, *, for_update: bool = False
    ) -> Task | None:
        query = scope_filter(select(Task).where(tasks.c.id == task_id), scope)
        return self._s.scalars(query.with_for_update() if for_update else query).first()

    def add(self, task: Task) -> None:
        self._s.add(task)
        self._s.flush()

    def list(
        self, scope: AccessScope, filters: TaskFilters, page: PageRequest, now: datetime
    ) -> Page[Task]:
        query = scope_filter(select(Task), scope)
        for column, value in (
            (tasks.c.status, filters.status),
            (tasks.c.type, filters.type),
            (tasks.c.priority, filters.priority),
            (tasks.c.assignee_id, filters.assignee_id),
            (tasks.c.lead_id, filters.lead_id),
            (tasks.c.customer_id, filters.customer_id),
        ):
            if value is not None:
                query = query.where(column == value)
        if filters.overdue is True:
            query = query.where(tasks.c.status == TaskStatus.OPEN, tasks.c.due_at < now)
        if filters.due_from:
            query = query.where(tasks.c.due_at >= filters.due_from)
        if filters.due_to:
            query = query.where(tasks.c.due_at <= filters.due_to)
        items, total = _page(
            self._s, query, page, _SORTS.get(filters.sort, _SORTS["due_at"]) + (tasks.c.id,)
        )
        return Page(items, page.page, page.page_size, total)

    def open_for(self, *, lead_id: uuid.UUID | None, customer_id: uuid.UUID | None) -> list[Task]:
        query = select(Task).where(tasks.c.status == TaskStatus.OPEN)
        if lead_id is not None:
            query = query.where(tasks.c.lead_id == lead_id)
        if customer_id is not None:
            query = query.where(tasks.c.customer_id == customer_id)
        return list(self._s.scalars(query.order_by(tasks.c.id).with_for_update()))

    def has_open_first_call(self, lead_id: uuid.UUID, assignee_id: uuid.UUID) -> bool:
        query = select(tasks.c.id).where(
            tasks.c.lead_id == lead_id,
            tasks.c.assignee_id == assignee_id,
            tasks.c.source == TaskSource.LEAD_ASSIGNED,
            tasks.c.status == TaskStatus.OPEN,
        )
        return self._s.execute(query).first() is not None

    def overdue_candidates(self, now: datetime, limit: int) -> list[Task]:
        query = (
            select(Task)
            .where(
                tasks.c.status == TaskStatus.OPEN,
                tasks.c.due_at < now,
                tasks.c.overdue_notified_at.is_(None),
            )
            .order_by(tasks.c.due_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        return list(self._s.scalars(query))

    def link_lead_to_customer(self, lead_id: uuid.UUID, customer_id: uuid.UUID) -> None:
        """Dönüştürmede açık görevler, görüşme ve notlar müşteriye bağlanır; lead_id kalır."""
        self._s.flush()
        self._s.execute(
            update(tasks)
            .where(tasks.c.lead_id == lead_id, tasks.c.status == TaskStatus.OPEN)
            .values(customer_id=customer_id)
        )
        for table in (interactions, notes):
            self._s.execute(
                update(table).where(table.c.lead_id == lead_id).values(customer_id=customer_id)
            )

    def add_interaction(self, interaction: Interaction) -> None:
        self._s.add(interaction)
        self._s.flush()

    def interactions(
        self, *, lead_id=None, customer_id=None, page: PageRequest
    ) -> Page[Interaction]:
        column = interactions.c.lead_id if lead_id else interactions.c.customer_id
        query = select(Interaction).where(column == (lead_id or customer_id))
        items, total = _page(
            self._s, query, page, (interactions.c.occurred_at.desc(), interactions.c.id)
        )
        return Page(items, page.page, page.page_size, total)

    def add_note(self, note: Note) -> None:
        self._s.add(note)
        self._s.flush()

    def notes(self, *, lead_id=None, customer_id=None, page: PageRequest) -> Page[Note]:
        column = notes.c.lead_id if lead_id else notes.c.customer_id
        query = select(Note).where(column == (lead_id or customer_id), notes.c.deleted_at.is_(None))
        items, total = _page(self._s, query, page, (notes.c.created_at.desc(), notes.c.id))
        return Page(items, page.page, page.page_size, total)
