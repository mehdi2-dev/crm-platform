"""Görev uçları (rest.md §2.8) ve lead/müşteri görüşme ve notları (rest.md §2.3-2.4)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from crm.modules.tasks.application.ports import TaskFilters
from crm.modules.tasks.application.use_cases import TaskInput
from crm.modules.tasks.domain.model import (
    InteractionType,
    TaskPriority,
    TaskSource,
    TaskStatus,
    TaskType,
)
from crm.platform.auth import CurrentActor
from crm.shared.application.pagination import PageRequest

router = APIRouter()


def container(request: Request):
    return request.app.state.container


Container = Annotated[Any, Depends(container)]


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str
    description: str | None
    type: TaskType
    priority: TaskPriority
    status: TaskStatus
    due_at: datetime
    assignee_id: uuid.UUID
    team_id: uuid.UUID | None
    lead_id: uuid.UUID | None
    customer_id: uuid.UUID | None
    source: TaskSource
    overdue_notified_at: datetime | None
    completed_at: datetime | None
    cancelled_at: datetime | None
    created_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class TaskDetailOut(TaskOut):
    overdue: bool


class TaskPage(BaseModel):
    items: list[TaskDetailOut]
    page: int
    page_size: int
    total: int


class TaskIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    type: TaskType
    priority: TaskPriority = TaskPriority.MEDIUM
    due_at: datetime
    assignee_id: uuid.UUID | None = None
    lead_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None


class TaskPatch(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    type: TaskType | None = None
    priority: TaskPriority | None = None
    due_at: datetime | None = None


class AssignIn(BaseModel):
    assignee_id: uuid.UUID


class InteractionIn(BaseModel):
    type: InteractionType
    occurred_at: datetime
    subject: str = Field(min_length=2, max_length=200)
    summary: str = Field(min_length=2, max_length=10000)


class InteractionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    type: InteractionType
    occurred_at: datetime
    subject: str
    summary: str
    lead_id: uuid.UUID | None
    customer_id: uuid.UUID | None
    created_by: uuid.UUID
    created_at: datetime


class NoteIn(BaseModel):
    body: str = Field(min_length=1, max_length=10000)


class NoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    body: str
    lead_id: uuid.UUID | None
    customer_id: uuid.UUID | None
    created_by: uuid.UUID
    created_at: datetime


def _out(task, now: datetime) -> TaskDetailOut:
    return TaskDetailOut(**TaskOut.model_validate(task).model_dump(), overdue=task.is_overdue(now))


@router.get("/tasks", response_model=TaskPage, tags=["tasks"])
def list_tasks(
    actor: CurrentActor,
    c: Container,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    status: TaskStatus | None = None,
    type: TaskType | None = None,
    priority: TaskPriority | None = None,
    assignee_id: uuid.UUID | None = None,
    lead_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
    overdue: bool | None = None,
    due_from: datetime | None = None,
    due_to: datetime | None = None,
    sort: Annotated[str, Query(pattern="^-?(due_at|priority|created_at)$")] = "due_at",
):
    filters = TaskFilters(
        status, type, priority, assignee_id, lead_id, customer_id, overdue, due_from, due_to, sort
    )
    result = c.tasks.list(actor, filters, PageRequest(page, page_size))
    now = c.clock.now()
    return TaskPage(
        items=[_out(t, now) for t in result.items],
        page=result.page,
        page_size=result.page_size,
        total=result.total,
    )


@router.post("/tasks", response_model=TaskDetailOut, status_code=201, tags=["tasks"])
def create_task(body: TaskIn, actor: CurrentActor, c: Container, response: Response):
    task = c.tasks.create(actor, TaskInput(**body.model_dump()))
    response.headers["Location"] = f"/api/v1/tasks/{task.id}"
    return _out(task, c.clock.now())


@router.get("/tasks/{task_id}", response_model=TaskDetailOut, tags=["tasks"])
def get_task(task_id: uuid.UUID, actor: CurrentActor, c: Container):
    return _out(c.tasks.get(actor, task_id), c.clock.now())


@router.patch("/tasks/{task_id}", response_model=TaskDetailOut, tags=["tasks"])
def update_task(task_id: uuid.UUID, body: TaskPatch, actor: CurrentActor, c: Container):
    return _out(c.tasks.update(actor, task_id, body.model_dump(exclude_unset=True)), c.clock.now())


@router.post("/tasks/{task_id}/assign", response_model=TaskDetailOut, tags=["tasks"])
def assign_task(task_id: uuid.UUID, body: AssignIn, actor: CurrentActor, c: Container):
    return _out(c.tasks.assign(actor, task_id, body.assignee_id), c.clock.now())


@router.post("/tasks/{task_id}/complete", response_model=TaskDetailOut, tags=["tasks"])
def complete_task(task_id: uuid.UUID, actor: CurrentActor, c: Container):
    return _out(c.tasks.complete(actor, task_id), c.clock.now())


@router.post("/tasks/{task_id}/cancel", response_model=TaskDetailOut, tags=["tasks"])
def cancel_task(task_id: uuid.UUID, actor: CurrentActor, c: Container):
    return _out(c.tasks.cancel(actor, task_id), c.clock.now())


# --- görüşme ve notlar: /leads/{id}/... ve /customers/{id}/... -----------------------
Parent = Literal["leads", "customers"]


def _kind(parent: str) -> str:
    return "lead" if parent == "leads" else "customer"


@router.get("/{parent}/{entity_id}/interactions", tags=["activities"])
def list_interactions(
    parent: Parent,
    entity_id: uuid.UUID,
    actor: CurrentActor,
    c: Container,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    result = c.activities.interactions(
        actor, _kind(parent), entity_id, PageRequest(page, page_size)
    )
    return {
        "items": [InteractionOut.model_validate(i) for i in result.items],
        "page": result.page,
        "page_size": result.page_size,
        "total": result.total,
    }


@router.post(
    "/{parent}/{entity_id}/interactions",
    response_model=InteractionOut,
    status_code=201,
    tags=["activities"],
)
def add_interaction(
    parent: Parent, entity_id: uuid.UUID, body: InteractionIn, actor: CurrentActor, c: Container
):
    return c.activities.add_interaction(
        actor, _kind(parent), entity_id, body.type, body.occurred_at, body.subject, body.summary
    )


@router.get("/{parent}/{entity_id}/notes", tags=["activities"])
def list_notes(
    parent: Parent,
    entity_id: uuid.UUID,
    actor: CurrentActor,
    c: Container,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    result = c.activities.notes(actor, _kind(parent), entity_id, PageRequest(page, page_size))
    return {
        "items": [NoteOut.model_validate(n) for n in result.items],
        "page": result.page,
        "page_size": result.page_size,
        "total": result.total,
    }


@router.post(
    "/{parent}/{entity_id}/notes", response_model=NoteOut, status_code=201, tags=["activities"]
)
def add_note(parent: Parent, entity_id: uuid.UUID, body: NoteIn, actor: CurrentActor, c: Container):
    return c.activities.add_note(actor, _kind(parent), entity_id, body.body)
