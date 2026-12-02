"""PDF veritabanı (er.md §3.2): satır varsa dosya hazırdır."""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID

metadata = MetaData(
    naming_convention={
        "ix": "ix_%(table_name)s_%(column_0_N_name)s",
        "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "pk": "pk_%(table_name)s",
    }
)

documents = Table(
    "documents",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("document_type", String(10), nullable=False),
    Column("entity_id", UUID(as_uuid=True), nullable=False),
    Column("version_no", Integer, nullable=False),
    Column("variant", String(10), nullable=False),
    Column("document_number", String(20), nullable=False),
    Column("file_path", String(300), nullable=False),
    Column("file_size", BigInteger, nullable=False),
    Column("sha256", String(64), nullable=False),
    Column("owner_id", UUID(as_uuid=True), nullable=False),
    Column("team_id", UUID(as_uuid=True)),
    Column("source_message_id", UUID(as_uuid=True), nullable=False),
    Column("correlation_id", String(64)),
    Column("generated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("document_type IN ('quote', 'sale')", name="type"),
    CheckConstraint("variant IN ('draft', 'final')", name="variant"),
    CheckConstraint("document_type <> 'sale' OR variant = 'final'", name="sale_final"),
    UniqueConstraint("document_type", "entity_id", "version_no", "variant",
                     name="uq_documents_type_entity_version_variant"),
)  # fmt: skip

processed_messages = Table(
    "processed_messages",
    metadata,
    Column("consumer", String(64), primary_key=True),
    Column("message_id", UUID(as_uuid=True), primary_key=True),
    Column("event_type", String(64), nullable=False),
    Column("processed_at", DateTime(timezone=True), nullable=False, server_default=func.now(),
           index=True),
)  # fmt: skip
