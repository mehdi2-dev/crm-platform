"""Ekip yönetimi use case'leri (rest.md §2.2). Her ekibin en fazla bir yöneticisi vardır."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass

from crm.modules.identity.application.ports import (
    AuthCache,
    IdentityUnitOfWork,
    OwnedRecordsTeamMover,
)
from crm.modules.identity.domain.model import Team, User, normalize_team_name
from crm.shared.application.pagination import Page, PageRequest
from crm.shared.application.ports import Clock
from crm.shared.domain.access import Actor, Role, ScopeKind
from crm.shared.domain.errors import Conflict, NotFound, ValidationFailed

UowFactory = Callable[[], IdentityUnitOfWork]


def _team_visible(actor: Actor, team: Team) -> bool:
    scope = actor.scope
    return scope.kind is ScopeKind.ALL or (scope.team_id is not None and team.id == scope.team_id)


class ListTeams:
    def __init__(self, uow: UowFactory) -> None:
        self._uow = uow

    def __call__(self, actor: Actor, page: PageRequest) -> Page[Team]:
        actor.require("users.read")
        with self._uow() as uow:
            return uow.teams.list(actor.scope, page)


class GetTeam:
    def __init__(self, uow: UowFactory) -> None:
        self._uow = uow

    def __call__(self, actor: Actor, team_id: uuid.UUID) -> tuple[Team, list[User]]:
        actor.require("users.read")
        with self._uow() as uow:
            team = uow.teams.get(team_id)
            if team is None or not _team_visible(actor, team):
                raise NotFound()
            return team, uow.users.team_members(team.id)


class _ManagerAssignment:
    """Yönetici ataması: kullanıcı aktif `manager` olmalı ve başka ekibi yönetmemeli.
    Yönetici yönettiği ekibin üyesi olur; ekibi değişiyorsa açık kayıtları taşınır."""

    def __init__(self, mover: OwnedRecordsTeamMover, cache: AuthCache, clock: Clock) -> None:
        self._mover = mover
        self._cache = cache
        self._clock = clock

    def apply(
        self, uow: IdentityUnitOfWork, actor: Actor, team: Team, manager_id: uuid.UUID
    ) -> None:
        manager = uow.users.get(manager_id, for_update=True)
        if manager is None or not manager.is_active or manager.role is not Role.MANAGER:
            raise ValidationFailed(
                "invalid_assignee", "Yönetici aktif ve 'manager' rolünde olmalı."
            )
        current = uow.teams.managed_by(manager.id)
        if current is not None and current.id != team.id:
            raise Conflict("team_manager_conflict", "Kullanıcı zaten başka bir ekibin yöneticisi.")
        if manager.team_id != team.id:
            before = manager.audit_view()
            manager.team_id = team.id
            manager.updated_at = self._clock.now()
            self._mover.move(uow, manager.id, team.id)
            uow.audit.record(
                actor=actor,
                action="user.updated",
                entity_type="user",
                entity_id=str(manager.id),
                team_id=team.id,
                before=before,
                after=manager.audit_view(),
            )
            uow.after_commit(lambda: self._cache.invalidate_user(manager.id))


@dataclass(frozen=True, slots=True)
class TeamCommand:
    name: str | None = None
    manager_id: uuid.UUID | None = None
    manager_id_set: bool = False


class CreateTeam:
    def __init__(
        self, uow: UowFactory, mover: OwnedRecordsTeamMover, cache: AuthCache, clock: Clock
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._managers = _ManagerAssignment(mover, cache, clock)

    def __call__(self, actor: Actor, cmd: TeamCommand) -> Team:
        actor.require("teams.manage")
        if cmd.name is None:
            raise ValidationFailed("validation_error", "Ekip adı zorunlu.")
        name = normalize_team_name(cmd.name)
        now = self._clock.now()
        with self._uow() as uow:
            if uow.teams.name_exists(name):
                raise Conflict("team_name_taken", "Bu adda bir ekip var.")
            team = Team(id=uuid.uuid4(), name=name, manager_id=None, created_at=now, updated_at=now)
            uow.teams.add(team)
            if cmd.manager_id is not None:
                self._managers.apply(uow, actor, team, cmd.manager_id)
                team.manager_id = cmd.manager_id
            uow.audit.record(
                actor=actor,
                action="team.created",
                entity_type="team",
                entity_id=str(team.id),
                team_id=team.id,
                after=team.audit_view(),
            )
            uow.commit()
            return team


class UpdateTeam:
    def __init__(
        self, uow: UowFactory, mover: OwnedRecordsTeamMover, cache: AuthCache, clock: Clock
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._managers = _ManagerAssignment(mover, cache, clock)

    def __call__(self, actor: Actor, team_id: uuid.UUID, cmd: TeamCommand) -> Team:
        actor.require("teams.manage")
        with self._uow() as uow:
            team = uow.teams.get(team_id, for_update=True)
            if team is None:
                raise NotFound()
            before = team.audit_view()
            if cmd.name is not None:
                name = normalize_team_name(cmd.name)
                if uow.teams.name_exists(name, exclude_id=team.id):
                    raise Conflict("team_name_taken", "Bu adda bir ekip var.")
                team.name = name
            if cmd.manager_id_set and cmd.manager_id != team.manager_id:
                if cmd.manager_id is not None:
                    self._managers.apply(uow, actor, team, cmd.manager_id)
                team.manager_id = cmd.manager_id  # eski yönetici ekipte üye olarak kalır
            team.updated_at = self._clock.now()
            uow.audit.record(
                actor=actor,
                action="team.updated",
                entity_type="team",
                entity_id=str(team.id),
                team_id=team.id,
                before=before,
                after=team.audit_view(),
            )
            uow.commit()
            return team


class DeleteTeam:
    def __init__(self, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    def __call__(self, actor: Actor, team_id: uuid.UUID) -> None:
        actor.require("teams.manage")
        with self._uow() as uow:
            team = uow.teams.get(team_id, for_update=True)
            if team is None:
                raise NotFound()
            if uow.users.count_team_members(team.id) > 0:
                raise Conflict("resource_in_use", "Ekipte kullanıcı var; önce üyeleri taşıyın.")
            before = team.audit_view()
            team.deleted_at = self._clock.now()
            team.deleted_by = actor.user_id
            team.manager_id = None
            uow.audit.record(
                actor=actor,
                action="team.deleted",
                entity_type="team",
                entity_id=str(team.id),
                team_id=team.id,
                before=before,
                after=team.audit_view(),
            )
            uow.commit()
