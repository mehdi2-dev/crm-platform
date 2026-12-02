"""Reporting veritabanı (er.md §3.3): projeksiyonlar, rapor işleri, outbox."""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    Numeric,
    SmallInteger,
    String,
    Table,
    Text,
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


def _uuid(name, **kw):
    return Column(name, UUID(as_uuid=True), **kw)


def _money(name, **kw):
    return Column(name, Numeric(14, 2), **kw)


def _updated():
    return Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now())


sales_facts = Table(
    "sales_facts",
    metadata,
    _uuid("sale_id", primary_key=True),
    Column("sale_number", String(20), nullable=False),
    _uuid("quote_id", nullable=False),
    _uuid("owner_id", nullable=False),
    Column("owner_name", String(150), nullable=False),
    _uuid("team_id"),
    Column("team_name", String(100)),
    _uuid("customer_id", nullable=False),
    Column("customer_name", String(200), nullable=False),
    Column("status", String(10), nullable=False),
    Column("sold_at", DateTime(timezone=True), nullable=False),
    Column("cancelled_at", DateTime(timezone=True)),
    *(_money(n, nullable=False) for n in
      ("subtotal", "discount_total", "net_total", "vat_total", "grand_total")),
    Column("effective_discount_rate", Numeric(5, 2), nullable=False),
    _updated(),
    CheckConstraint("status IN ('completed', 'cancelled')", name="status"),
    Index("ix_sales_facts_sold_at", "sold_at"),
    Index("ix_sales_facts_owner_sold_at", "owner_id", "sold_at"),
    Index("ix_sales_facts_team_sold_at", "team_id", "sold_at"),
    Index("ix_sales_facts_customer_id", "customer_id"),
)  # fmt: skip

sale_line_facts = Table(
    "sale_line_facts",
    metadata,
    _uuid("sale_id", primary_key=True),
    Column("line_no", SmallInteger, primary_key=True),
    _uuid("product_id", nullable=False),
    Column("sku", String(40), nullable=False),
    Column("product_name", String(200), nullable=False),
    _uuid("category_id"),
    Column("category_name", String(100)),
    Column("quantity", Integer, nullable=False),
    Column("unit_price", Numeric(14, 2), nullable=False),
    Column("discount_rate", Numeric(5, 2), nullable=False),
    _money("line_net", nullable=False),
    _money("line_total", nullable=False),
    ForeignKeyConstraint(["sale_id"], ["sales_facts.sale_id"]),
    Index("ix_sale_line_facts_product_id", "product_id"),
    Index("ix_sale_line_facts_category_id", "category_id"),
)

quote_facts = Table(
    "quote_facts",
    metadata,
    _uuid("quote_id", primary_key=True),
    Column("quote_number", String(20)),
    _uuid("owner_id", nullable=False),
    Column("owner_name", String(150), nullable=False),
    _uuid("team_id"),
    Column("team_name", String(100)),
    _uuid("customer_id", nullable=False),
    Column("created_at", DateTime(timezone=True)),
    Column("latest_version_no", Integer),
    Column("latest_effective_discount_rate", Numeric(5, 2)),
    _money("latest_net_total"),
    Column("converted_at", DateTime(timezone=True)),
    _uuid("sale_id"),
    Column("sale_cancelled_at", DateTime(timezone=True)),
    _updated(),
    Index("ix_quote_facts_owner_created", "owner_id", "created_at"),
    Index("ix_quote_facts_team_created", "team_id", "created_at"),
)

report_jobs = Table(
    "report_jobs",
    metadata,
    _uuid("id", primary_key=True),
    _uuid("request_id", nullable=False, unique=True),
    Column("report_type", String(30), nullable=False),
    Column("filters", JSONB, nullable=False),
    Column("scope", JSONB, nullable=False),
    Column("status", String(10), nullable=False, server_default="queued"),
    Column("attempts", SmallInteger, nullable=False, server_default="0"),
    _uuid("requested_by", nullable=False),
    Column("requested_by_name", String(150), nullable=False),
    Column("requested_by_email", String(254), nullable=False),
    _uuid("team_id"),
    Column("file_path", String(300)),
    Column("file_name", String(200)),
    Column("file_size", BigInteger),
    Column("row_count", Integer),
    Column("error_code", String(50)),
    Column("error_message", Text),
    Column("correlation_id", String(64)),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("started_at", DateTime(timezone=True)),
    Column("finished_at", DateTime(timezone=True)),
    Column("heartbeat_at", DateTime(timezone=True)),
    CheckConstraint("report_type IN ('sales', 'rep_performance')", name="report_type"),
    CheckConstraint("status IN ('queued', 'running', 'completed', 'failed')", name="status"),
    Index("ix_report_jobs_runnable", "status", "created_at",
          postgresql_where=text("status IN ('queued', 'running')")),
)  # fmt: skip

# CRM `outbox` ile aynı yapı: ortak relay (crm_messaging.relay) iki veritabanında da çalışır.
outbox = Table(
    "outbox",
    metadata,
    _uuid("id", primary_key=True),
    Column("event_type", String(64), nullable=False),
    Column("event_version", SmallInteger, nullable=False, server_default=text("1")),
    Column("routing_key", String(64), nullable=False),
    Column("aggregate_type", String(40), nullable=False),
    Column("aggregate_id", String(64), nullable=False),
    Column("payload", JSONB, nullable=False),
    Column("correlation_id", String(64)),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("published_at", DateTime(timezone=True)),
    Column("attempts", Integer, nullable=False, server_default=text("0")),
    Column("next_attempt_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("last_error", Text),
    Index("ix_outbox_pending", "next_attempt_at", "created_at",
          postgresql_where=text("published_at IS NULL")),
    Index("ix_outbox_published_at", "published_at",
          postgresql_where=text("published_at IS NOT NULL")),
)  # fmt: skip

processed_messages = Table(
    "processed_messages",
    metadata,
    Column("consumer", String(64), primary_key=True),
    _uuid("message_id", primary_key=True),
    Column("event_type", String(64), nullable=False),
    Column("processed_at", DateTime(timezone=True), nullable=False, server_default=func.now(),
           index=True),
)  # fmt: skip
