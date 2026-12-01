"""Teklif tabloları (er.md §2.6)."""

from __future__ import annotations

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    Sequence,
    SmallInteger,
    String,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from crm.modules.quotes.domain.model import Quote, QuoteLine, QuoteStatus, QuoteVersion
from crm.platform.db import Base

quote_number_seq = Sequence("quote_number_seq", metadata=Base.metadata)
_STATUS = Enum(
    QuoteStatus, native_enum=False, length=20, values_callable=lambda e: [m.value for m in e]
)


def _money(name: str) -> Column:
    return Column(name, Numeric(14, 2), nullable=False)


quotes = Table(
    "quotes",
    Base.metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("quote_number", String(20), nullable=False, unique=True),
    Column(
        "customer_id", UUID(as_uuid=True), ForeignKey("customers.id"), nullable=False, index=True
    ),
    Column("owner_id", UUID(as_uuid=True), ForeignKey("users.id"), nullable=False),
    Column("team_id", UUID(as_uuid=True), ForeignKey("teams.id")),
    Column("status", _STATUS, nullable=False),
    Column("current_version_no", Integer, nullable=False),
    Column("created_by", UUID(as_uuid=True), ForeignKey("users.id"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    CheckConstraint(
        "status IN ('draft', 'pending_approval', 'approved', 'rejected', 'expired', 'converted')",
        name="status",
    ),
    Index("ix_quotes_owner_status", "owner_id", "status"),
    Index("ix_quotes_team_status", "team_id", "status"),
    Index("ix_quotes_created_at", text("created_at DESC")),
)

quote_versions = Table(
    "quote_versions",
    Base.metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("quote_id", UUID(as_uuid=True), ForeignKey("quotes.id"), nullable=False),
    Column("version_no", Integer, nullable=False),
    Column("status", _STATUS, nullable=False),
    Column("valid_until", Date, nullable=False),
    Column("currency", String(3), nullable=False, server_default="TRY"),
    Column("header_discount_rate", Numeric(5, 2), nullable=False, server_default="0"),
    _money("subtotal"),
    _money("discount_total"),
    _money("net_total"),
    _money("vat_total"),
    _money("grand_total"),
    Column("effective_discount_rate", Numeric(5, 2), nullable=False),
    Column("notes", Text),
    Column("approval_required", Boolean),
    Column("discount_threshold", Numeric(5, 2)),
    Column("submitted_by", UUID(as_uuid=True), ForeignKey("users.id")),
    Column("submitted_at", DateTime(timezone=True)),
    Column("decided_by", UUID(as_uuid=True), ForeignKey("users.id")),
    Column("decided_at", DateTime(timezone=True)),
    Column("decision_reason", Text),
    Column("created_by", UUID(as_uuid=True), ForeignKey("users.id"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("quote_id", "version_no", name="uq_quote_versions_quote_version"),
    CheckConstraint("version_no >= 1", name="version_no"),
    CheckConstraint("currency = 'TRY'", name="currency"),
    CheckConstraint("header_discount_rate BETWEEN 0 AND 100", name="header_discount"),
    CheckConstraint(
        "subtotal >= 0 AND discount_total >= 0 AND net_total >= 0 AND vat_total >= 0 "
        "AND grand_total >= 0",
        name="totals",
    ),
    CheckConstraint("status <> 'rejected' OR decision_reason IS NOT NULL", name="rejected_reason"),
    Index(
        "ix_quote_versions_expiry",
        "valid_until",
        postgresql_where=text("status IN ('draft', 'pending_approval', 'approved')"),
    ),
)

quote_lines = Table(
    "quote_lines",
    Base.metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("quote_version_id", UUID(as_uuid=True), ForeignKey("quote_versions.id"), nullable=False),
    Column("line_no", SmallInteger, nullable=False),
    Column("product_id", UUID(as_uuid=True), ForeignKey("products.id"), nullable=False, index=True),
    Column("sku", String(40), nullable=False),
    Column("product_name", String(200), nullable=False),
    Column("product_type", String(10), nullable=False),
    Column("category_id", UUID(as_uuid=True), nullable=False),
    Column("category_name", String(100), nullable=False),
    Column("unit_price", Numeric(14, 2), nullable=False),
    Column("vat_rate", Numeric(5, 2), nullable=False),
    Column("quantity", Integer, nullable=False),
    Column("discount_rate", Numeric(5, 2), nullable=False, server_default="0"),
    _money("line_subtotal"),
    _money("line_discount"),
    _money("line_net"),
    _money("line_vat"),
    _money("line_total"),
    UniqueConstraint("quote_version_id", "line_no", name="uq_quote_lines_version_line"),
    CheckConstraint("quantity > 0", name="quantity"),
    CheckConstraint("discount_rate BETWEEN 0 AND 100", name="discount_rate"),
)

# Teklifin güncel versiyonu her zaman var olmalı; versiyon aynı transaction'da eklendiği
# için kontrol commit'e ertelenir (DEFERRABLE INITIALLY DEFERRED).
quotes.append_constraint(
    ForeignKeyConstraint(
        ["id", "current_version_no"],
        ["quote_versions.quote_id", "quote_versions.version_no"],
        name="fk_quotes_current_version",
        deferrable=True,
        initially="DEFERRED",
        use_alter=True,
    )
)

Base.registry.map_imperatively(QuoteLine, quote_lines)
Base.registry.map_imperatively(
    QuoteVersion,
    quote_versions,
    properties={
        "lines": relationship(
            QuoteLine, order_by=quote_lines.c.line_no, lazy="selectin", cascade="all, delete-orphan"
        ),
    },
)
Base.registry.map_imperatively(Quote, quotes)
