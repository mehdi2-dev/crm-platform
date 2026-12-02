"""Görev, görüşme ve not (is-kurallari §7, ADR-0022)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from crm.shared.domain.calendar import next_business_day_end
from crm.shared.domain.errors import Conflict, ValidationFailed


class TaskType(StrEnum):
    CALL = "call"
    MEETING = "meeting"
    EMAIL = "email"
    OTHER = "other"


class TaskPriority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class TaskStatus(StrEnum):
    OPEN = "open"
    DONE = "done"
    CANCELLED = "cancelled"


class TaskSource(StrEnum):
    MANUAL = "manual"
    LEAD_ASSIGNED = "lead_assigned"


class InteractionType(StrEnum):
    CALL = "call"
    MEETING = "meeting"
    EMAIL = "email"
    VISIT = "visit"
    OTHER = "other"


def first_call_title(display_name: str) -> str:
    return f"İlk arama: {display_name}"[:200]


@dataclass(eq=False)
class Task:
    id: uuid.UUID
    title: str
    type: TaskType
    priority: TaskPriority
    status: TaskStatus
    due_at: datetime
    assignee_id: uuid.UUID
    team_id: uuid.UUID | None
    source: TaskSource
    created_at: datetime
    updated_at: datetime
    description: str | None = None
    lead_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    source_message_id: uuid.UUID | None = None
    overdue_notified_at: datetime | None = None
    completed_at: datetime | None = None
    completed_by: uuid.UUID | None = None
    cancelled_at: datetime | None = None
    cancelled_by: uuid.UUID | None = None
    created_by: uuid.UUID | None = None

    @property
    def is_open(self) -> bool:
        return TaskStatus(self.status) is TaskStatus.OPEN

    def ensure_open(self, code: str = "resource_not_editable") -> None:
        if not self.is_open:
            raise Conflict(code, "Tamamlanmış veya iptal edilmiş görev değiştirilemez.")

    def is_overdue(self, now: datetime) -> bool:
        return self.is_open and self.due_at < now

    def reschedule(self, due_at: datetime, now: datetime) -> None:
        """Son tarih ileri alınırsa gecikme işareti sıfırlanır (tekrar hatırlatılır)."""
        self.ensure_open()
        if due_at > self.due_at:
            self.overdue_notified_at = None
        self.due_at = due_at
        self.updated_at = now

    def reassign(self, assignee_id: uuid.UUID, team_id: uuid.UUID | None, now: datetime) -> None:
        """Devir kuralı (CRM-68): yeni sahip gecikmiş görevi bildirimsiz devralmasın diye işaret
        sıfırlanır; ilk arama görevine yeni atanma anına göre kendi süresi verilir."""
        self.ensure_open()
        self.assignee_id, self.team_id = assignee_id, team_id
        self.overdue_notified_at = None
        if TaskSource(self.source) is TaskSource.LEAD_ASSIGNED:
            self.due_at = next_business_day_end(now)
        self.updated_at = now

    def complete(self, actor_id: uuid.UUID, now: datetime) -> None:
        self.ensure_open("invalid_state_transition")
        self.status = TaskStatus.DONE
        self.completed_at, self.completed_by, self.updated_at = now, actor_id, now

    def cancel(self, actor_id: uuid.UUID, now: datetime) -> None:
        self.ensure_open("invalid_state_transition")
        self.status = TaskStatus.CANCELLED
        self.cancelled_at, self.cancelled_by, self.updated_at = now, actor_id, now

    def mark_overdue_notified(self, now: datetime) -> None:
        self.overdue_notified_at = now

    def audit_view(self) -> dict[str, Any]:
        return {
            "title": self.title, "status": str(self.status), "assignee_id": self.assignee_id,
            "team_id": self.team_id, "due_at": self.due_at, "lead_id": self.lead_id,
            "customer_id": self.customer_id,
        }  # fmt: skip


def validate_title(title: str) -> str:
    value = (title or "").strip()
    if not 2 <= len(value) <= 200:
        raise ValidationFailed("validation_error", "Başlık 2-200 karakter olmalı.")
    return value


@dataclass(eq=False)
class Interaction:
    id: uuid.UUID
    type: InteractionType
    occurred_at: datetime
    subject: str
    summary: str
    created_by: uuid.UUID
    created_at: datetime
    lead_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None


@dataclass(eq=False)
class Note:
    id: uuid.UUID
    body: str
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime
    lead_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    deleted_at: datetime | None = None
    deleted_by: uuid.UUID | None = None
