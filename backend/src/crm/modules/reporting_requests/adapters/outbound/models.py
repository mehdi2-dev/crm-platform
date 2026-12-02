"""`report_requests` tablosu (er.md §2.8)."""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from crm.modules.reporting_requests.domain.model import ReportRequest, ReportStatus, ReportType
from crm.platform.db import Base


def _enum(cls, length):
    return Enum(
        cls, native_enum=False, length=length, values_callable=lambda e: [m.value for m in e]
    )


report_requests = Table(
    "report_requests",
    Base.metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("report_type", _enum(ReportType, 30), nullable=False),
    Column("filters", JSONB, nullable=False),
    Column("scope", JSONB, nullable=False),
    Column("status", _enum(ReportStatus, 10), nullable=False, server_default="queued"),
    Column("requested_by", UUID(as_uuid=True), ForeignKey("users.id"), nullable=False),
    Column("team_id", UUID(as_uuid=True), ForeignKey("teams.id")),
    Column("requested_at", DateTime(timezone=True), nullable=False),
    Column("finished_at", DateTime(timezone=True)),
    Column("row_count", Integer),
    Column("file_name", String(200)),
    Column("file_size", BigInteger),
    Column("error_code", String(50)),
    Column("error_message", Text),
    Column("idempotency_key", String(64)),
    Column("request_hash", String(64)),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    CheckConstraint(
        "report_type IN ('sales', 'rep_performance')", name="report_type_valid"
    ),
    CheckConstraint("status IN ('queued', 'completed', 'failed')", name="status_valid"),
    Index(
        "uq_report_requests_idempotency", "requested_by", "idempotency_key", unique=True,
        postgresql_where=text("idempotency_key IS NOT NULL"),
    ),
    Index("ix_report_requests_requested_by", "requested_by", text("requested_at DESC")),
    Index("ix_report_requests_team", "team_id", text("requested_at DESC")),
)  # fmt: skip

Base.registry.map_imperatively(ReportRequest, report_requests)
