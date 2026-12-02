"""Görev, görüşme ve not use case'leri (rest.md §2.3-2.4 ve §2.8, is-kurallari §7)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from crm.modules.tasks.application.ports import (
    RelatedRecord,
    TaskFilters,
    TasksUnitOfWork,
)
from crm.modules.tasks.domain.model import (
    Interaction,
    InteractionType,
    Note,
    Task,
    TaskPriority,
    TaskSource,
    TaskStatus,
    TaskType,
    first_call_title,
    validate_title,
)
from crm.shared.application.directory import UserRef
from crm.shared.application.pagination import Page, PageRequest
from crm.shared.application.ports import Clock
from crm.shared.domain.access import Actor, Role
from crm.shared.domain.calendar import next_business_day_end
from crm.shared.domain.errors import Forbidden, NotFound, ValidationFailed
from crm.shared.domain.events import DomainEvent

UowFactory = Callable[[], TasksUnitOfWork]


def _invalid_assignee() -> ValidationFailed:
    return ValidationFailed(
        "invalid_assignee", "Görev yalnızca kaydın sahibine veya ekip yöneticisine atanabilir."
    )


def check_task_assignee(
    uow: TasksUnitOfWork, actor: Actor, assignee_id: uuid.UUID, related: RelatedRecord | None
) -> UserRef:
    """Temsilci yalnızca kendine; yönetici ekibine; admin herkese atar. İlişkili kayıt varsa
    atanan kişi o kaydın sahibi veya kaydın ekibinin yöneticisi olmalı (is-kurallari §7)."""
    if assignee_id != actor.user_id:
        actor.require("tasks.assign")
    assignee = uow.users.get(assignee_id)
    if assignee is None or not assignee.is_active:
        raise _invalid_assignee()
    if actor.role is Role.MANAGER and assignee.team_id != actor.team_id:
        raise _invalid_assignee()
    if related is not None and assignee.user_id != related.owner_id:
        manager = uow.users.team_manager(related.team_id)
        if manager is None or manager.user_id != assignee.user_id:
            raise _invalid_assignee()
    return assignee


@dataclass(frozen=True, slots=True)
class TaskInput:
    title: str
    type: TaskType
    due_at: datetime
    priority: TaskPriority = TaskPriority.MEDIUM
    description: str | None = None
    assignee_id: uuid.UUID | None = None
    lead_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None


def _audit(uow, actor, action, task, before=None, after=None):
    uow.audit.record(
        actor=actor,
        action=action,
        entity_type="task",
        entity_id=str(task.id),
        team_id=task.team_id,
        before=before,
        after=after,
    )


class Tasks:
    def __init__(self, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    def list(self, actor: Actor, filters: TaskFilters, page: PageRequest) -> Page[Task]:
        actor.require("tasks.read")
        with self._uow() as uow:
            return uow.tasks.list(actor.scope, filters, page, self._clock.now())

    def get(self, actor: Actor, task_id: uuid.UUID) -> Task:
        actor.require("tasks.read")
        with self._uow() as uow:
            task = uow.tasks.get(task_id, actor.scope)
            if task is None:
                raise NotFound()
            return task

    def create(self, actor: Actor, data: TaskInput) -> Task:
        actor.require("tasks.create")
        if data.lead_id and data.customer_id:
            raise ValidationFailed(
                "validation_error", "Görev lead'e veya müşteriye bağlanır, ikisine birden değil."
            )
        now = self._clock.now()
        with self._uow() as uow:
            related = None
            if data.lead_id or data.customer_id:
                kind = "lead" if data.lead_id else "customer"
                related = uow.records.find(kind, data.lead_id or data.customer_id, actor)
                if related is None:
                    raise NotFound()
            assignee = check_task_assignee(uow, actor, data.assignee_id or actor.user_id, related)
            task = Task(
                id=uuid.uuid4(),
                title=validate_title(data.title),
                type=data.type,
                priority=data.priority,
                status=TaskStatus.OPEN,
                due_at=data.due_at,
                assignee_id=assignee.user_id,
                team_id=assignee.team_id,
                source=TaskSource.MANUAL,
                created_at=now,
                updated_at=now,
                description=data.description,
                lead_id=data.lead_id,
                customer_id=data.customer_id,
                created_by=actor.user_id,
            )
            uow.tasks.add(task)
            if assignee.user_id != actor.user_id:
                _audit(uow, actor, "task.assigned", task, after=task.audit_view())
            uow.commit()
            return task

    def update(self, actor: Actor, task_id: uuid.UUID, changes: dict[str, Any]) -> Task:
        actor.require("tasks.update")
        now = self._clock.now()
        with self._uow() as uow:
            task = uow.tasks.get(task_id, actor.scope, for_update=True)
            if task is None:
                raise NotFound()
            task.ensure_open()
            if "title" in changes:
                task.title = validate_title(changes["title"])
            for name in ("description", "type", "priority"):
                if name in changes:
                    setattr(task, name, changes[name])
            if changes.get("due_at"):
                task.reschedule(changes["due_at"], now)
            task.updated_at = now
            uow.commit()
            return task

    def assign(self, actor: Actor, task_id: uuid.UUID, assignee_id: uuid.UUID) -> Task:
        actor.require("tasks.assign")
        now = self._clock.now()
        with self._uow() as uow:
            task = uow.tasks.get(task_id, actor.scope, for_update=True)
            if task is None:
                raise NotFound()
            task.ensure_open()
            related = self._related(uow, task)
            assignee = check_task_assignee(uow, actor, assignee_id, related)
            before = task.audit_view()
            task.assignee_id, task.team_id, task.updated_at = (
                assignee.user_id,
                assignee.team_id,
                now,
            )
            task.overdue_notified_at = None
            _audit(uow, actor, "task.assigned", task, before=before, after=task.audit_view())
            uow.commit()
            return task

    def complete(self, actor: Actor, task_id: uuid.UUID) -> Task:
        actor.require("tasks.update")
        with self._uow() as uow:
            task = uow.tasks.get(task_id, actor.scope, for_update=True)
            if task is None:
                raise NotFound()
            if actor.role is Role.SALES_REP and task.assignee_id != actor.user_id:
                raise Forbidden("permission_denied", "Görevi yalnızca atanan kişi tamamlar.")
            task.complete(actor.user_id, self._clock.now())
            uow.commit()
            return task

    def cancel(self, actor: Actor, task_id: uuid.UUID) -> Task:
        actor.require("tasks.update")
        with self._uow() as uow:
            task = uow.tasks.get(task_id, actor.scope, for_update=True)
            if task is None:
                raise NotFound()
            if actor.role is Role.SALES_REP and task.created_by != actor.user_id:
                raise Forbidden(
                    "permission_denied", "Görevi oluşturan, yönetici veya admin iptal eder."
                )
            before = task.audit_view()
            task.cancel(actor.user_id, self._clock.now())
            _audit(uow, actor, "task.cancelled", task, before=before, after=task.audit_view())
            uow.commit()
            return task

    @staticmethod
    def _related(uow: TasksUnitOfWork, task: Task) -> RelatedRecord | None:
        if task.lead_id:
            return uow.records.find("lead", task.lead_id, None)
        if task.customer_id:
            return uow.records.find("customer", task.customer_id, None)
        return None


class Activities:
    """Görüşme ve notlar; üst kayda (lead/müşteri) erişim varsa erişilir (is-kurallari §9)."""

    def __init__(self, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    def _parent(self, uow, actor: Actor, entity_type: str, entity_id: uuid.UUID) -> RelatedRecord:
        actor.require(f"{'leads' if entity_type == 'lead' else 'customers'}.read")
        record = uow.records.find(entity_type, entity_id, actor)
        if record is None:
            raise NotFound()
        return record

    @staticmethod
    def _keys(entity_type: str, entity_id: uuid.UUID) -> dict[str, uuid.UUID]:
        return {"lead_id": entity_id} if entity_type == "lead" else {"customer_id": entity_id}

    def interactions(self, actor: Actor, entity_type: str, entity_id: uuid.UUID, page: PageRequest):
        with self._uow() as uow:
            self._parent(uow, actor, entity_type, entity_id)
            return uow.tasks.interactions(**self._keys(entity_type, entity_id), page=page)

    def add_interaction(
        self,
        actor: Actor,
        entity_type: str,
        entity_id: uuid.UUID,
        type_: InteractionType,
        occurred_at: datetime,
        subject: str,
        summary: str,
    ) -> Interaction:
        actor.require("activities.write")
        now = self._clock.now()
        if occurred_at > now:
            raise ValidationFailed("validation_error", "Görüşme tarihi gelecekte olamaz.")
        if not subject.strip() or not summary.strip():
            raise ValidationFailed("validation_error", "Konu ve özet zorunlu.")
        with self._uow() as uow:
            self._parent(uow, actor, entity_type, entity_id)
            interaction = Interaction(
                id=uuid.uuid4(),
                type=type_,
                occurred_at=occurred_at,
                subject=subject.strip(),
                summary=summary.strip(),
                created_by=actor.user_id,
                created_at=now,
                **self._keys(entity_type, entity_id),
            )
            uow.tasks.add_interaction(interaction)
            uow.commit()
            return interaction

    def notes(self, actor: Actor, entity_type: str, entity_id: uuid.UUID, page: PageRequest):
        with self._uow() as uow:
            self._parent(uow, actor, entity_type, entity_id)
            return uow.tasks.notes(**self._keys(entity_type, entity_id), page=page)

    def add_note(self, actor: Actor, entity_type: str, entity_id: uuid.UUID, body: str) -> Note:
        actor.require("activities.write")
        if not body or not body.strip():
            raise ValidationFailed("validation_error", "Not boş olamaz.")
        now = self._clock.now()
        with self._uow() as uow:
            self._parent(uow, actor, entity_type, entity_id)
            note = Note(
                id=uuid.uuid4(),
                body=body.strip(),
                created_by=actor.user_id,
                created_at=now,
                updated_at=now,
                **self._keys(entity_type, entity_id),
            )
            uow.tasks.add_note(note)
            uow.commit()
            return note


# --- sistem işleri: consumer ve scheduler ------------------------------------------------
def create_first_call_task(
    uow: TasksUnitOfWork, payload: dict[str, Any], message_id: uuid.UUID, now: datetime
) -> Task | None:
    """`LeadAssigned` → atanan temsilciye "İlk arama" görevi (ADR-0022). Lead'in sahibi artık
    event'teki kişi değilse (eski event) veya bu kişiye ait açık ilk arama görevi zaten varsa
    (devirle gelmiş) görev açılmaz; bu durumlar hata değildir."""
    lead_id = uuid.UUID(str(payload["lead_id"]))
    assignee_id = uuid.UUID(str(payload["assigned_to"]["user_id"]))
    lead = uow.records.find("lead", lead_id, None)
    if lead is None or lead.owner_id != assignee_id:
        return None
    if uow.tasks.has_open_first_call(lead_id, assignee_id):
        return None
    assigned_at = datetime.fromisoformat(str(payload["assigned_at"]).replace("Z", "+00:00"))
    task = Task(
        id=uuid.uuid4(),
        title=first_call_title(lead.display_name),
        type=TaskType.CALL,
        priority=TaskPriority.HIGH,
        status=TaskStatus.OPEN,
        due_at=next_business_day_end(assigned_at),
        assignee_id=assignee_id,
        team_id=lead.team_id,
        source=TaskSource.LEAD_ASSIGNED,
        created_at=now,
        updated_at=now,
        lead_id=lead_id,
        source_message_id=message_id,
    )
    uow.tasks.add(task)
    return task


def detect_overdue(uow: TasksUnitOfWork, now: datetime, limit: int = 500) -> int:
    """Gecikmiş ve henüz bildirilmemiş görevleri işaretler; görev başına bir kez `TaskOverdue`."""
    tasks = uow.tasks.overdue_candidates(now, limit)
    for task in tasks:
        task.mark_overdue_notified(now)
        assignee = uow.users.get(task.assignee_id)
        related = Tasks._related(uow, task)
        uow.events.publish(
            DomainEvent(
                event_type="TaskOverdue",
                aggregate_type="task",
                aggregate_id=str(task.id),
                occurred_at=now,
                payload={
                    "task_id": task.id,
                    "title": task.title,
                    "type": str(task.type),
                    "priority": str(task.priority),
                    "due_at": task.due_at,
                    "assignee": assignee.event_ref() if assignee else {"user_id": task.assignee_id},
                    "related": {
                        "entity_type": related.entity_type,
                        "entity_id": related.id,
                        "display_name": related.display_name,
                    }
                    if related
                    else None,
                    "detected_at": now,
                },
            )
        )
    return len(tasks)
