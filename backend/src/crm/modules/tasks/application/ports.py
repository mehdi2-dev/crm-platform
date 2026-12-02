from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from crm.modules.tasks.domain.model import (
    Interaction,
    Note,
    Task,
    TaskPriority,
    TaskStatus,
    TaskType,
)
from crm.shared.application.directory import UserDirectory, UserRef
from crm.shared.application.pagination import Page, PageRequest
from crm.shared.application.ports import UnitOfWork
from crm.shared.domain.access import AccessScope, Actor


@dataclass(frozen=True, slots=True)
class TaskFilters:
    status: TaskStatus | None = None
    type: TaskType | None = None
    priority: TaskPriority | None = None
    assignee_id: uuid.UUID | None = None
    lead_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    overdue: bool | None = None
    due_from: datetime | None = None
    due_to: datetime | None = None
    sort: str = "due_at"


@dataclass(frozen=True, slots=True)
class RelatedRecord:
    entity_type: str  # lead | customer
    id: uuid.UUID
    owner_id: uuid.UUID | None
    team_id: uuid.UUID | None
    display_name: str


class TaskRepository(Protocol):
    def get(
        self, task_id: uuid.UUID, scope: AccessScope, *, for_update: bool = False
    ) -> Task | None: ...
    def add(self, task: Task) -> None: ...
    def list(
        self, scope: AccessScope, filters: TaskFilters, page: PageRequest, now: datetime
    ) -> Page[Task]: ...
    def open_for(
        self, *, lead_id: uuid.UUID | None, customer_id: uuid.UUID | None
    ) -> list[Task]: ...
    def has_open_first_call(self, lead_id: uuid.UUID, assignee_id: uuid.UUID) -> bool: ...
    def overdue_candidates(self, now: datetime, limit: int) -> list[Task]: ...
    def link_lead_to_customer(self, lead_id: uuid.UUID, customer_id: uuid.UUID) -> None: ...
    def add_interaction(self, interaction: Interaction) -> None: ...
    def interactions(
        self, *, lead_id=None, customer_id=None, page: PageRequest
    ) -> Page[Interaction]: ...
    def add_note(self, note: Note) -> None: ...
    def notes(self, *, lead_id=None, customer_id=None, page: PageRequest) -> Page[Note]: ...


class RecordLookup(Protocol):
    """Görevin ilişkili olduğu lead/müşteri. `actor` verilirse kapsam dışı kayıt None döner."""

    def find(
        self, entity_type: str, entity_id: uuid.UUID, actor: Actor | None
    ) -> RelatedRecord | None: ...


class TaskDirectory(UserDirectory, Protocol):
    def team_manager(self, team_id: uuid.UUID | None) -> UserRef | None: ...


class TasksUnitOfWork(UnitOfWork, Protocol):
    tasks: TaskRepository
    records: RecordLookup
    users: TaskDirectory
