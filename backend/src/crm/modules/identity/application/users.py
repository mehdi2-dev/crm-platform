"""Kullanıcı yönetimi use case'leri (rest.md §2.2)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass

from crm.modules.identity.application.ports import (
    AuthCache,
    IdentityUnitOfWork,
    OwnedRecordsTeamMover,
    PasswordHasher,
    UserFilters,
)
from crm.modules.identity.domain.model import PasswordPolicy, User, normalize_email
from crm.shared.application.pagination import Page, PageRequest
from crm.shared.application.ports import Clock
from crm.shared.domain.access import AccessScope, Actor, Role, ScopeKind
from crm.shared.domain.errors import Conflict, NotFound, ValidationFailed

UowFactory = Callable[[], IdentityUnitOfWork]


def _visible(scope: AccessScope, user: User) -> bool:
    """Görünürlük: admin hepsi, yönetici kendi ekibi, temsilci yalnızca kendisi."""
    if scope.kind is ScopeKind.ALL:
        return True
    if scope.kind is ScopeKind.TEAM:
        return scope.team_id is not None and user.team_id == scope.team_id
    return user.id == scope.user_id


def _team_for_role(uow: IdentityUnitOfWork, role: Role, team_id: uuid.UUID | None) -> None:
    if role is Role.ADMIN and team_id is not None:
        raise ValidationFailed("validation_error", "Admin kullanıcı bir ekibe atanamaz.")
    if team_id is not None and uow.teams.get(team_id) is None:
        raise ValidationFailed("validation_error", "Ekip bulunamadı.")


class ListUsers:
    def __init__(self, uow: UowFactory) -> None:
        self._uow = uow

    def __call__(self, actor: Actor, filters: UserFilters, page: PageRequest) -> Page[User]:
        actor.require("users.read")
        with self._uow() as uow:
            return uow.users.list(actor.scope, filters, page)


class GetUser:
    def __init__(self, uow: UowFactory) -> None:
        self._uow = uow

    def __call__(self, actor: Actor, user_id: uuid.UUID) -> User:
        actor.require("users.read")
        with self._uow() as uow:
            user = uow.users.get(user_id)
            if user is None or not _visible(actor.scope, user):
                raise NotFound()
            return user


@dataclass(frozen=True, slots=True)
class CreateUserCommand:
    email: str
    full_name: str
    password: str
    role: Role
    team_id: uuid.UUID | None = None


class CreateUser:
    def __init__(self, uow: UowFactory, hasher: PasswordHasher, clock: Clock) -> None:
        self._uow = uow
        self._hasher = hasher
        self._clock = clock

    def __call__(self, actor: Actor, cmd: CreateUserCommand) -> User:
        actor.require("users.manage")
        email = normalize_email(cmd.email)
        PasswordPolicy.check(cmd.password)
        now = self._clock.now()
        with self._uow() as uow:
            if uow.users.email_exists(email):
                raise Conflict("email_taken", "Bu e-posta adresi kullanılıyor.")
            _team_for_role(uow, cmd.role, cmd.team_id)
            user = User(
                id=uuid.uuid4(),
                email=email,
                full_name=cmd.full_name.strip(),
                password_hash=self._hasher.hash(cmd.password),
                role=cmd.role,
                team_id=cmd.team_id,
                is_active=True,
                created_at=now,
                updated_at=now,
            )
            uow.users.add(user)
            uow.audit.record(
                actor=actor,
                action="user.created",
                entity_type="user",
                entity_id=str(user.id),
                team_id=user.team_id,
                after=user.audit_view(),
            )
            uow.commit()
            return user


@dataclass(frozen=True, slots=True)
class UpdateUserCommand:
    full_name: str | None = None
    role: Role | None = None
    team_id: uuid.UUID | None = None
    team_id_set: bool = False  # team_id'nin açıkça gönderildiğini (null dahil) belirtir


class UpdateUser:
    def __init__(
        self, uow: UowFactory, mover: OwnedRecordsTeamMover, cache: AuthCache, clock: Clock
    ) -> None:
        self._uow = uow
        self._mover = mover
        self._cache = cache
        self._clock = clock

    def __call__(self, actor: Actor, user_id: uuid.UUID, cmd: UpdateUserCommand) -> User:
        actor.require("users.manage")
        with self._uow() as uow:
            user = uow.users.get(user_id, for_update=True)
            if user is None:
                raise NotFound()
            before = user.audit_view()
            role = cmd.role or user.role
            team_id = cmd.team_id if cmd.team_id_set else user.team_id
            if role is Role.ADMIN and not cmd.team_id_set:
                team_id = None
            _team_for_role(uow, role, team_id)

            managed = uow.teams.managed_by(user.id)
            if managed is not None and (role is not Role.MANAGER or team_id != managed.id):
                raise Conflict(
                    "team_manager_conflict",
                    "Kullanıcı bir ekibin yöneticisi; önce ekibe başka yönetici atayın.",
                )
            demoting_admin = user.role is Role.ADMIN and role is not Role.ADMIN and user.is_active
            if demoting_admin and uow.users.count_active_admins() <= 1:
                raise Conflict("admin_lockout", "Son aktif admin'in rolü değiştirilemez.")

            team_changed = team_id != user.team_id
            if cmd.full_name is not None:
                user.full_name = cmd.full_name.strip()
            user.role, user.team_id = role, team_id
            user.updated_at = self._clock.now()
            if team_changed:
                self._mover.move(uow, user.id, team_id)
            uow.audit.record(
                actor=actor,
                action="user.updated",
                entity_type="user",
                entity_id=str(user.id),
                team_id=user.team_id,
                before=before,
                after=user.audit_view(),
            )
            uow.after_commit(lambda: self._cache.invalidate_user(user_id))
            uow.commit()
            return user


class SetUserActive:
    """Pasife alma refresh token'ları iptal eder; erişim token'ı en fazla 15 dk daha geçerlidir
    ama CRM her istekte aktifliği kontrol ettiği için CRM uçları hemen kapanır."""

    def __init__(self, uow: UowFactory, cache: AuthCache, clock: Clock) -> None:
        self._uow = uow
        self._cache = cache
        self._clock = clock

    def __call__(self, actor: Actor, user_id: uuid.UUID, active: bool) -> User:
        actor.require("users.manage")
        now = self._clock.now()
        with self._uow() as uow:
            user = uow.users.get(user_id, for_update=True)
            if user is None:
                raise NotFound()
            if user.is_active == active:
                return user
            if not active:
                if uow.teams.managed_by(user.id) is not None:
                    raise Conflict(
                        "team_manager_conflict",
                        "Ekip yöneticisi pasife alınamaz; önce ekibe başka yönetici atayın.",
                    )
                if user.role is Role.ADMIN and uow.users.count_active_admins() <= 1:
                    raise Conflict("admin_lockout", "Son aktif admin pasife alınamaz.")
                uow.refresh_tokens.revoke_user(user.id, now)
            before = user.audit_view()
            user.is_active = active
            user.updated_at = now
            uow.audit.record(
                actor=actor,
                action="user.activated" if active else "user.deactivated",
                entity_type="user",
                entity_id=str(user.id),
                team_id=user.team_id,
                before=before,
                after=user.audit_view(),
            )
            uow.after_commit(lambda: self._cache.invalidate_user(user_id))
            uow.commit()
            return user
