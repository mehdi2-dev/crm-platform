"""identity repository'leri (SQLAlchemy)."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, insert, or_, select, update
from sqlalchemy.orm import Session

from crm.modules.identity.adapters.outbound.models import (
    refresh_tokens,
    role_permissions,
    system_settings,
    teams,
    users,
)
from crm.modules.identity.application.ports import RefreshTokenRecord, UserFilters
from crm.modules.identity.domain.model import SETTINGS, Team, User
from crm.shared.application.pagination import Page, PageRequest
from crm.shared.domain.access import AccessScope, Role, ScopeKind


def _page(session: Session, query, page: PageRequest, order) -> tuple[list, int]:
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(query.order_by(*order).offset(page.offset).limit(page.page_size)).all()
    return list(rows), total


class SqlUserRepository:
    def __init__(self, session: Session) -> None:
        self._s = session

    def get(self, user_id: uuid.UUID, *, for_update: bool = False) -> User | None:
        query = select(User).where(users.c.id == user_id)
        if for_update:
            query = query.with_for_update()
        return self._s.scalars(query).first()

    def get_by_email(self, email: str) -> User | None:
        return self._s.scalars(
            select(User).where(func.lower(users.c.email) == email.lower())
        ).first()

    def email_exists(self, email: str) -> bool:
        return self.get_by_email(email) is not None

    def add(self, user: User) -> None:
        self._s.add(user)
        self._s.flush()

    def list(self, scope: AccessScope, filters: UserFilters, page: PageRequest) -> Page[User]:
        query = select(User)
        if scope.kind is ScopeKind.TEAM:
            query = query.where(users.c.team_id == scope.team_id)
        elif scope.kind is ScopeKind.OWNER:
            query = query.where(users.c.id == scope.user_id)
        if filters.role is not None:
            query = query.where(users.c.role == filters.role)
        if filters.team_id is not None:
            query = query.where(users.c.team_id == filters.team_id)
        if filters.is_active is not None:
            query = query.where(users.c.is_active.is_(filters.is_active))
        if filters.q:
            pattern = f"%{filters.q.strip()}%"
            query = query.where(or_(users.c.full_name.ilike(pattern), users.c.email.ilike(pattern)))
        items, total = _page(self._s, query, page, (users.c.full_name, users.c.id))
        return Page(items, page.page, page.page_size, total)

    def count_active_admins(self) -> int:
        query = select(func.count()).where(users.c.role == Role.ADMIN, users.c.is_active.is_(True))
        return self._s.scalar(query) or 0

    def count_team_members(self, team_id: uuid.UUID) -> int:
        return self._s.scalar(select(func.count()).where(users.c.team_id == team_id)) or 0

    def team_members(self, team_id: uuid.UUID) -> list[User]:
        query = select(User).where(users.c.team_id == team_id).order_by(users.c.full_name)
        return list(self._s.scalars(query))


class SqlTeamRepository:
    def __init__(self, session: Session) -> None:
        self._s = session

    def get(self, team_id: uuid.UUID, *, for_update: bool = False) -> Team | None:
        query = select(Team).where(teams.c.id == team_id, teams.c.deleted_at.is_(None))
        if for_update:
            query = query.with_for_update()
        return self._s.scalars(query).first()

    def name_exists(self, name: str, exclude_id: uuid.UUID | None = None) -> bool:
        query = select(teams.c.id).where(
            func.lower(teams.c.name) == name.lower(), teams.c.deleted_at.is_(None)
        )
        if exclude_id is not None:
            query = query.where(teams.c.id != exclude_id)
        return self._s.execute(query).first() is not None

    def managed_by(self, user_id: uuid.UUID) -> Team | None:
        query = select(Team).where(teams.c.manager_id == user_id, teams.c.deleted_at.is_(None))
        return self._s.scalars(query).first()

    def add(self, team: Team) -> None:
        self._s.add(team)
        self._s.flush()

    def list(self, scope: AccessScope, page: PageRequest) -> Page[Team]:
        query = select(Team).where(teams.c.deleted_at.is_(None))
        if scope.kind is not ScopeKind.ALL:
            query = query.where(teams.c.id == scope.team_id)
        items, total = _page(self._s, query, page, (teams.c.name, teams.c.id))
        return Page(items, page.page, page.page_size, total)


class SqlRolePermissionRepository:
    def __init__(self, session: Session) -> None:
        self._s = session

    def permissions_for(self, role: Role) -> frozenset[str]:
        query = select(role_permissions.c.permission_code).where(
            role_permissions.c.role_code == str(role)
        )
        return frozenset(self._s.scalars(query))

    def all(self) -> dict[Role, frozenset[str]]:
        result: dict[Role, set[str]] = {role: set() for role in Role}
        for role_code, permission in self._s.execute(select(role_permissions)):
            result[Role(role_code)].add(permission)
        return {role: frozenset(perms) for role, perms in result.items()}

    def replace(self, role: Role, permissions: frozenset[str]) -> None:
        # role_permissions bir ilişki tablosu; crm_app'in burada DELETE yetkisi var (migration).
        self._s.execute(delete(role_permissions).where(role_permissions.c.role_code == str(role)))
        if permissions:
            self._s.execute(
                insert(role_permissions),
                [{"role_code": str(role), "permission_code": p} for p in sorted(permissions)],
            )


class SqlSettingsRepository:
    def __init__(self, session: Session) -> None:
        self._s = session

    def all(self) -> dict[str, Any]:
        return {
            k: v for k, v in self._s.execute(select(system_settings.c.key, system_settings.c.value))
        }

    def set(self, key: str, value: Any, updated_by: uuid.UUID) -> None:
        self._s.execute(
            update(system_settings)
            .where(system_settings.c.key == key)
            .values(value=value, updated_by=updated_by, updated_at=func.now(),
                    description=SETTINGS[key][0])
        )  # fmt: skip


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


class SqlRefreshTokenStore:
    def __init__(self, session: Session) -> None:
        self._s = session

    def create(
        self, user_id: uuid.UUID, family_id: uuid.UUID, expires_at: datetime
    ) -> tuple[uuid.UUID, str]:
        raw = secrets.token_urlsafe(48)
        token_id = uuid.uuid4()
        self._s.execute(
            insert(refresh_tokens).values(
                id=token_id,
                user_id=user_id,
                token_hash=hash_token(raw),
                family_id=family_id,
                expires_at=expires_at,
            )
        )
        return token_id, raw

    def find(self, raw_token: str, *, for_update: bool = False) -> RefreshTokenRecord | None:
        query = select(
            refresh_tokens.c.id,
            refresh_tokens.c.user_id,
            refresh_tokens.c.family_id,
            refresh_tokens.c.expires_at,
            refresh_tokens.c.revoked_at,
        ).where(refresh_tokens.c.token_hash == hash_token(raw_token))
        if for_update:
            query = query.with_for_update()
        row = self._s.execute(query).first()
        return RefreshTokenRecord(*row) if row else None

    def mark_replaced(self, token_id: uuid.UUID, replaced_by: uuid.UUID, at: datetime) -> None:
        self._s.execute(
            update(refresh_tokens)
            .where(refresh_tokens.c.id == token_id)
            .values(revoked_at=at, replaced_by_id=replaced_by)
        )

    def revoke_family(self, family_id: uuid.UUID, at: datetime) -> None:
        self._s.execute(
            update(refresh_tokens)
            .where(refresh_tokens.c.family_id == family_id, refresh_tokens.c.revoked_at.is_(None))
            .values(revoked_at=at)
        )

    def revoke_user(self, user_id: uuid.UUID, at: datetime) -> None:
        self._s.execute(
            update(refresh_tokens)
            .where(refresh_tokens.c.user_id == user_id, refresh_tokens.c.revoked_at.is_(None))
            .values(revoked_at=at)
        )
