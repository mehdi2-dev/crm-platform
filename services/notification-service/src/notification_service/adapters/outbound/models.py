"""Notification veritabanı (er.md §3.1)."""

from __future__ import annotations

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    SmallInteger,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

metadata = MetaData(
    naming_convention={
        "ix": "ix_%(table_name)s_%(column_0_N_name)s",
        "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    }
)
TYPES = (
    "lead_assigned",
    "quote_approval_requested",
    "quote_decided",
    "sale_completed",
    "sale_cancelled",
    "report_completed",
    "report_failed",
    "task_overdue",
)

notifications = Table(
    "notifications",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("recipient_user_id", UUID(as_uuid=True), nullable=False),
    Column("type", String(40), nullable=False),
    Column("title", String(200), nullable=False),
    Column("body", Text, nullable=False),
    Column("entity_type", String(40), nullable=False),
    Column("entity_id", String(64), nullable=False),
    Column("data", JSONB),
    Column("source_message_id", UUID(as_uuid=True), nullable=False),
    Column("correlation_id", String(64)),
    Column("read_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("type IN (" + ", ".join(f"'{t}'" for t in TYPES) + ")", name="type"),
    UniqueConstraint(
        "source_message_id", "recipient_user_id", name="uq_notifications_message_recipient"
    ),
    Index("ix_notifications_recipient_created", "recipient_user_id", text("created_at DESC")),
    Index("ix_notifications_unread", "recipient_user_id", postgresql_where=text("read_at IS NULL")),
)

email_deliveries = Table(
    "email_deliveries",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("notification_id", UUID(as_uuid=True), ForeignKey("notifications.id")),
    Column("source_message_id", UUID(as_uuid=True), nullable=False),
    Column("recipient_user_id", UUID(as_uuid=True), nullable=False),
    Column("recipient_email", String(254), nullable=False),
    Column("subject", String(200), nullable=False),
    Column("body_text", Text, nullable=False),
    Column("body_html", Text, nullable=False),
    Column("status", String(10), nullable=False, server_default="pending"),
    Column("attempts", SmallInteger, nullable=False, server_default="0"),
    Column("next_attempt_at", DateTime(timezone=True), nullable=False),
    Column("last_error", Text),
    Column("sent_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("status IN ('pending', 'sent', 'failed')", name="status"),
    UniqueConstraint(
        "source_message_id", "recipient_email", name="uq_email_deliveries_message_recipient"
    ),
    Index(
        "ix_email_deliveries_pending",
        "next_attempt_at",
        postgresql_where=text("status = 'pending'"),
    ),
)

processed_messages = Table(
    "processed_messages",
    metadata,
    Column("consumer", String(64), primary_key=True),
    Column("message_id", UUID(as_uuid=True), primary_key=True),
    Column("event_type", String(64), nullable=False),
    Column(
        "processed_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    ),
)
