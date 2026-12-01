"""customers tabloları (er.md §2.3); domain sınıfları imperatif eşlenir."""

from __future__ import annotations

from sqlalchemy import (
    Boolean,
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

from crm.modules.customers.domain.model import Contact, Customer, CustomerType
from crm.platform.db import Base

_ACTIVE = text("deleted_at IS NULL")
customer_type = Enum(
    CustomerType, native_enum=False, length=20, values_callable=lambda e: [m.value for m in e]
)

customers = Table(
    "customers",
    Base.metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("type", customer_type, nullable=False),
    Column("display_name", String(200), nullable=False),
    Column("first_name", String(100)),
    Column("last_name", String(100)),
    Column("national_id", String(11)),
    Column("company_name", String(200)),
    Column("tax_office", String(100)),
    Column("tax_number", String(11)),
    Column("email", String(254)),
    Column("email_normalized", String(254)),
    Column("phone", String(32)),
    Column("phone_normalized", String(20)),
    Column("address", Text),
    Column("city", String(80)),
    Column("owner_id", UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True),
    Column("team_id", UUID(as_uuid=True), ForeignKey("teams.id"), index=True),
    Column("source_lead_id", UUID(as_uuid=True), ForeignKey("leads.id", use_alter=True),
           unique=True),
    Column("created_by", UUID(as_uuid=True), ForeignKey("users.id"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("deleted_at", DateTime(timezone=True)),
    Column("deleted_by", UUID(as_uuid=True), ForeignKey("users.id")),
    CheckConstraint("type IN ('individual', 'corporate')", name="type"),
    CheckConstraint("type <> 'individual' OR (first_name IS NOT NULL AND last_name IS NOT NULL)",
                    name="individual"),
    CheckConstraint("type <> 'corporate' OR (company_name IS NOT NULL AND tax_office IS NOT NULL "
                    "AND tax_number IS NOT NULL)", name="corporate"),
    CheckConstraint("tax_number ~ '^[0-9]{10,11}$'", name="tax_number_format"),
    Index("uq_customers_tax_number", "tax_number", unique=True,
          postgresql_where=text("deleted_at IS NULL AND tax_number IS NOT NULL")),
    Index("uq_customers_email", "email_normalized", unique=True,
          postgresql_where=text("deleted_at IS NULL AND email_normalized IS NOT NULL")),
    Index("ix_customers_phone_normalized", "phone_normalized", postgresql_where=_ACTIVE),
    Index("ix_customers_display_name_trgm", "display_name", postgresql_using="gin",
          postgresql_ops={"display_name": "gin_trgm_ops"}),
)  # fmt: skip

customer_contacts = Table(
    "customer_contacts",
    Base.metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("customer_id", UUID(as_uuid=True), ForeignKey("customers.id"), nullable=False,
           index=True),
    Column("full_name", String(150), nullable=False),
    Column("title", String(100)),
    Column("email", String(254)),
    Column("email_normalized", String(254), index=True),
    Column("phone", String(32)),
    Column("phone_normalized", String(20), index=True),
    Column("is_primary", Boolean, nullable=False, server_default=text("false")),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("deleted_at", DateTime(timezone=True)),
    Column("deleted_by", UUID(as_uuid=True), ForeignKey("users.id")),
    Index("uq_customer_contacts_primary", "customer_id", unique=True,
          postgresql_where=text("is_primary AND deleted_at IS NULL")),
)  # fmt: skip

Base.registry.map_imperatively(Customer, customers)
Base.registry.map_imperatively(Contact, customer_contacts)
