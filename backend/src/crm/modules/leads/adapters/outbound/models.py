"""leads tabloları (er.md §2.2)."""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Table,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import UUID

from crm.modules.leads.domain.model import Lead, LeadSource, LeadStatus
from crm.platform.db import Base


def _enum(cls, length):
    return Enum(
        cls, native_enum=False, length=length, values_callable=lambda e: [m.value for m in e]
    )


_ACTIVE = text("deleted_at IS NULL")
_OPEN = "status IN ('new', 'contacted', 'qualified') AND deleted_at IS NULL"
leads = Table(
    "leads",
    Base.metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("contact_name", String(150), nullable=False),
    Column("company_name", String(200)),
    Column("email", String(254)),
    Column("email_normalized", String(254)),
    Column("phone", String(32)),
    Column("phone_normalized", String(20)),
    Column("tax_number", String(11)),
    Column("source", _enum(LeadSource, 20), nullable=False),
    Column("status", _enum(LeadStatus, 20), nullable=False, server_default="new"),
    Column("unqualified_reason", Text),
    Column("duplicate_override_reason", Text),
    Column("owner_id", UUID(as_uuid=True), ForeignKey("users.id")),
    Column("team_id", UUID(as_uuid=True), ForeignKey("teams.id")),
    Column("converted_customer_id", UUID(as_uuid=True), ForeignKey("customers.id")),
    Column("converted_at", DateTime(timezone=True)),
    Column("created_by", UUID(as_uuid=True), ForeignKey("users.id"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("deleted_at", DateTime(timezone=True)),
    Column("deleted_by", UUID(as_uuid=True), ForeignKey("users.id")),
    CheckConstraint("email IS NOT NULL OR phone IS NOT NULL", name="contact"),
    CheckConstraint("status <> 'unqualified' OR unqualified_reason IS NOT NULL",
                    name="unqualified_reason"),
    CheckConstraint("(status = 'converted') = (converted_customer_id IS NOT NULL)",
                    name="converted"),
    CheckConstraint("source IN ('website', 'referral', 'phone', 'event', 'social', 'other')",
                    name="source"),
    CheckConstraint("status IN ('new', 'contacted', 'qualified', 'unqualified', 'converted')",
                    name="status"),
    CheckConstraint("tax_number ~ '^[0-9]{10,11}$'", name="tax_number_format"),
    Index("uq_leads_open_email", "email_normalized", unique=True,
          postgresql_where=text(f"{_OPEN} AND email_normalized IS NOT NULL")),
    Index("uq_leads_open_tax_number", "tax_number", unique=True,
          postgresql_where=text(f"{_OPEN} AND tax_number IS NOT NULL")),
    Index("ix_leads_phone_normalized", "phone_normalized",
          postgresql_where=text("deleted_at IS NULL")),
    Index("ix_leads_owner_status", "owner_id", "status", postgresql_where=_ACTIVE),
    Index("ix_leads_team_status", "team_id", "status", postgresql_where=_ACTIVE),
    Index("ix_leads_created_at", text("created_at DESC")),
)  # fmt: skip

lead_status_history = Table(
    "lead_status_history",
    Base.metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("lead_id", UUID(as_uuid=True), ForeignKey("leads.id"), nullable=False),
    Column("from_status", String(20)),
    Column("to_status", String(20), nullable=False),
    Column("reason", Text),
    Column("changed_by", UUID(as_uuid=True), ForeignKey("users.id")),
    Column("changed_at", DateTime(timezone=True), nullable=False),
    Index("ix_lead_status_history_lead_id_changed_at", "lead_id", "changed_at"),
)
lead_assignments = Table(
    "lead_assignments",
    Base.metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("lead_id", UUID(as_uuid=True), ForeignKey("leads.id"), nullable=False),
    Column("from_owner_id", UUID(as_uuid=True), ForeignKey("users.id")),
    Column("to_owner_id", UUID(as_uuid=True), ForeignKey("users.id"), nullable=False),
    Column("assigned_by", UUID(as_uuid=True), ForeignKey("users.id"), nullable=False),
    Column("transferred_task_count", Integer, nullable=False, server_default="0"),
    Column("assigned_at", DateTime(timezone=True), nullable=False),
    Index("ix_lead_assignments_lead_id_assigned_at", "lead_id", "assigned_at"),
)

Base.registry.map_imperatively(Lead, leads)
