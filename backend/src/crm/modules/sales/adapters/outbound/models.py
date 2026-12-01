"""Satış tabloları (er.md §2.7)."""

from __future__ import annotations

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    ForeignKey,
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

from crm.modules.sales.domain.model import Sale, SaleLine, SaleStatus
from crm.platform.db import Base

sale_number_seq = Sequence("sale_number_seq", metadata=Base.metadata)


def _money(name: str) -> Column:
    return Column(name, Numeric(14, 2), nullable=False)


sales = Table(
    "sales",
    Base.metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("sale_number", String(20), nullable=False, unique=True),
    Column("quote_id", UUID(as_uuid=True), ForeignKey("quotes.id"), nullable=False),
    Column("quote_version_id", UUID(as_uuid=True), ForeignKey("quote_versions.id"), nullable=False),
    Column(
        "customer_id", UUID(as_uuid=True), ForeignKey("customers.id"), nullable=False, index=True
    ),
    Column("owner_id", UUID(as_uuid=True), ForeignKey("users.id"), nullable=False),
    Column("team_id", UUID(as_uuid=True), ForeignKey("teams.id")),
    Column(
        "status",
        Enum(
            SaleStatus, native_enum=False, length=10, values_callable=lambda e: [m.value for m in e]
        ),
        nullable=False,
    ),
    Column("currency", String(3), nullable=False, server_default="TRY"),
    Column("header_discount_rate", Numeric(5, 2), nullable=False),
    _money("subtotal"),
    _money("discount_total"),
    _money("net_total"),
    _money("vat_total"),
    _money("grand_total"),
    Column("effective_discount_rate", Numeric(5, 2), nullable=False),
    Column("sold_at", DateTime(timezone=True), nullable=False),
    Column("created_by", UUID(as_uuid=True), ForeignKey("users.id"), nullable=False),
    Column("cancelled_at", DateTime(timezone=True)),
    Column("cancelled_by", UUID(as_uuid=True), ForeignKey("users.id")),
    Column("cancel_reason", Text),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("quote_id", name="uq_sales_quote_id"),
    CheckConstraint("status IN ('completed', 'cancelled')", name="status"),
    CheckConstraint(
        "(status = 'cancelled') = (cancelled_at IS NOT NULL AND cancel_reason IS NOT NULL)",
        name="cancelled",
    ),
    Index("ix_sales_owner_sold_at", "owner_id", text("sold_at DESC")),
    Index("ix_sales_team_sold_at", "team_id", text("sold_at DESC")),
    Index("ix_sales_status_sold_at", "status", text("sold_at DESC")),
)

sale_lines = Table(
    "sale_lines",
    Base.metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("sale_id", UUID(as_uuid=True), ForeignKey("sales.id"), nullable=False),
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
    Column("discount_rate", Numeric(5, 2), nullable=False),
    _money("line_subtotal"),
    _money("line_discount"),
    _money("line_net"),
    _money("line_vat"),
    _money("line_total"),
    UniqueConstraint("sale_id", "line_no", name="uq_sale_lines_sale_line"),
)

Base.registry.map_imperatively(SaleLine, sale_lines)
Base.registry.map_imperatively(
    Sale,
    sales,
    properties={
        "lines": relationship(
            SaleLine, order_by=sale_lines.c.line_no, lazy="selectin", cascade="all, delete-orphan"
        )
    },
)
