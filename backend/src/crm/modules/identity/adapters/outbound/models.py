"""identity tabloları (er.md §2.1). Domain sınıfları imperatif eşlemeyle tablolara bağlanır;
domain SQLAlchemy'yi bilmez, değişiklikler session tarafından izlenir."""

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
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from crm.modules.identity.domain.model import Team, User
from crm.platform.db import Base
from crm.shared.domain.access import Role

metadata = Base.metadata
role_type = Enum(
    Role, native_enum=False, length=32, values_callable=lambda e: [m.value for m in e],
    validate_strings=True,
)  # fmt: skip

roles = Table(
    "roles",
    metadata,
    Column("code", String(32), primary_key=True),
    Column("name", String(100), nullable=False),
    Column("description", Text),
)
permissions = Table(
    "permissions",
    metadata,
    Column("code", String(64), primary_key=True),
    Column("description", Text, nullable=False),
)
role_permissions = Table(
    "role_permissions",
    metadata,
    Column("role_code", String(32), ForeignKey("roles.code"), primary_key=True),
    Column("permission_code", String(64), ForeignKey("permissions.code"), primary_key=True),
)
teams = Table(
    "teams",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("name", String(100), nullable=False),
    Column("manager_id", UUID(as_uuid=True), ForeignKey("users.id", use_alter=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("deleted_at", DateTime(timezone=True)),
    Column("deleted_by", UUID(as_uuid=True), ForeignKey("users.id", use_alter=True)),
    Index("uq_teams_name", func.lower(text("name")), unique=True,
          postgresql_where=text("deleted_at IS NULL")),
    Index("uq_teams_manager_id", "manager_id", unique=True,
          postgresql_where=text("manager_id IS NOT NULL")),
)  # fmt: skip
users = Table(
    "users",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("email", String(254), nullable=False),
    Column("full_name", String(150), nullable=False),
    Column("password_hash", String(255), nullable=False),
    Column("role", role_type, ForeignKey("roles.code"), nullable=False),
    Column("team_id", UUID(as_uuid=True), ForeignKey("teams.id"), index=True),
    Column("is_active", Boolean, nullable=False, server_default=text("true")),
    Column("last_login_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("role <> 'admin' OR team_id IS NULL", name="admin_no_team"),
    Index("uq_users_email", func.lower(text("email")), unique=True),
)
refresh_tokens = Table(
    "refresh_tokens",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("user_id", UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True),
    Column("token_hash", String(64), nullable=False, unique=True),
    Column("family_id", UUID(as_uuid=True), nullable=False, index=True),
    Column("expires_at", DateTime(timezone=True), nullable=False, index=True),
    Column("revoked_at", DateTime(timezone=True)),
    Column("replaced_by_id", UUID(as_uuid=True), ForeignKey("refresh_tokens.id")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)
system_settings = Table(
    "system_settings",
    metadata,
    Column("key", String(64), primary_key=True),
    Column("value", JSONB, nullable=False),
    Column("description", Text),
    Column("updated_by", UUID(as_uuid=True), ForeignKey("users.id")),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

Base.registry.map_imperatively(User, users)
Base.registry.map_imperatively(Team, teams)
