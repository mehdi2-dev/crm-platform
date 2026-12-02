"""Görev, görüşme ve not tabloları (er.md §2.4)."""

from __future__ import annotations

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    Table,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import UUID

from crm.modules.tasks.domain.model import (
    Interaction,
    InteractionType,
    Note,
    Task,
    TaskPriority,
    TaskSource,
    TaskStatus,
    TaskType,
)
from crm.platform.db import Base


def _enum(cls, length):
    return Enum(
        cls, native_enum=False, length=length, values_callable=lambda e: [m.value for m in e]
    )


def _uuid(name, fk=None, **kw):
    args = [ForeignKey(fk)] if fk else []
    return Column(name, UUID(as_uuid=True), *args, **kw)


tasks = Table(
    "tasks",
    Base.metadata,
    _uuid("id", primary_key=True),
    Column("title", String(200), nullable=False),
    Column("description", Text),
    Column("type", _enum(TaskType, 20), nullable=False),
    Column("priority", _enum(TaskPriority, 10), nullable=False, server_default="medium"),
    Column("status", _enum(TaskStatus, 10), nullable=False, server_default="open"),
    Column("due_at", DateTime(timezone=True), nullable=False),
    _uuid("assignee_id", "users.id", nullable=False),
    _uuid("team_id", "teams.id"),
    _uuid("lead_id", "leads.id"),
    _uuid("customer_id", "customers.id"),
    Column("source", _enum(TaskSource, 20), nullable=False, server_default="manual"),
    _uuid("source_message_id", unique=True),
    Column("overdue_notified_at", DateTime(timezone=True)),
    Column("completed_at", DateTime(timezone=True)),
    _uuid("completed_by", "users.id"),
    Column("cancelled_at", DateTime(timezone=True)),
    _uuid("cancelled_by", "users.id"),
    _uuid("created_by", "users.id"),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("type IN ('call', 'meeting', 'email', 'other')", name="type"),
    CheckConstraint("priority IN ('low', 'medium', 'high')", name="priority"),
    CheckConstraint("status IN ('open', 'done', 'cancelled')", name="status"),
    CheckConstraint("(status = 'done') = (completed_at IS NOT NULL)", name="done"),
    CheckConstraint("(status = 'cancelled') = (cancelled_at IS NOT NULL)", name="cancelled"),
    CheckConstraint(
        "source <> 'lead_assigned' OR (source_message_id IS NOT NULL AND lead_id IS NOT NULL)",
        name="source",
    ),
    Index("ix_tasks_assignee_status_due", "assignee_id", "status", "due_at"),
    Index("ix_tasks_team_status_due", "team_id", "status", "due_at"),
    Index(
        "ix_tasks_overdue_candidates",
        "due_at",
        postgresql_where=text("status = 'open' AND overdue_notified_at IS NULL"),
    ),
    Index("ix_tasks_open_lead", "lead_id", postgresql_where=text("status = 'open'")),
    Index("ix_tasks_open_customer", "customer_id", postgresql_where=text("status = 'open'")),
)

interactions = Table(
    "interactions",
    Base.metadata,
    _uuid("id", primary_key=True),
    _uuid("lead_id", "leads.id"),
    _uuid("customer_id", "customers.id"),
    Column("type", _enum(InteractionType, 20), nullable=False),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
    Column("subject", String(200), nullable=False),
    Column("summary", Text, nullable=False),
    _uuid("created_by", "users.id", nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("lead_id IS NOT NULL OR customer_id IS NOT NULL", name="parent"),
    CheckConstraint("type IN ('call', 'meeting', 'email', 'visit', 'other')", name="type"),
    Index("ix_interactions_customer_occurred", "customer_id", text("occurred_at DESC")),
    Index("ix_interactions_lead_occurred", "lead_id", text("occurred_at DESC")),
)

notes = Table(
    "notes",
    Base.metadata,
    _uuid("id", primary_key=True),
    _uuid("lead_id", "leads.id"),
    _uuid("customer_id", "customers.id"),
    Column("body", Text, nullable=False),
    _uuid("created_by", "users.id", nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("deleted_at", DateTime(timezone=True)),
    _uuid("deleted_by", "users.id"),
    CheckConstraint("lead_id IS NOT NULL OR customer_id IS NOT NULL", name="parent"),
    Index("ix_notes_lead_created", "lead_id", text("created_at DESC")),
    Index("ix_notes_customer_created", "customer_id", text("created_at DESC")),
)

Base.registry.map_imperatively(Task, tasks)
Base.registry.map_imperatively(Interaction, interactions)
Base.registry.map_imperatively(Note, notes)
