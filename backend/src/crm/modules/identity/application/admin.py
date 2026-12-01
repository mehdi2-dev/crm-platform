"""Rol izinleri ve sistem ayarları (rest.md §2.2)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from crm.modules.identity.application.ports import AuthCache, IdentityUnitOfWork
from crm.modules.identity.domain.model import (
    PERMISSIONS,
    SETTINGS,
    validate_role_permissions,
)
from crm.shared.domain.access import Actor, Role
from crm.shared.domain.errors import NotFound

UowFactory = Callable[[], IdentityUnitOfWork]


class ListRoles:
    def __init__(self, uow: UowFactory) -> None:
        self._uow = uow

    def __call__(self, actor: Actor) -> dict[Role, frozenset[str]]:
        actor.require("roles.manage")
        with self._uow() as uow:
            return uow.roles.all()


class ListPermissions:
    def __call__(self, actor: Actor) -> dict[str, str]:
        actor.require("roles.manage")
        return dict(PERMISSIONS)


class SetRolePermissions:
    def __init__(self, uow: UowFactory, cache: AuthCache) -> None:
        self._uow = uow
        self._cache = cache

    def __call__(self, actor: Actor, role: Role, permissions: set[str]) -> frozenset[str]:
        actor.require("roles.manage")
        new = validate_role_permissions(role, permissions)
        with self._uow() as uow:
            old = uow.roles.permissions_for(role)
            if old == new:
                return new
            uow.roles.replace(role, new)
            uow.audit.record(
                actor=actor,
                action="role.permissions_changed",
                entity_type="role",
                entity_id=str(role),
                before={"permissions": sorted(old)},
                after={"permissions": sorted(new)},
            )
            uow.after_commit(lambda: self._cache.invalidate_role(role))
            uow.commit()
            return new


class ListSettings:
    def __init__(self, uow: UowFactory) -> None:
        self._uow = uow

    def __call__(self, actor: Actor) -> dict[str, Any]:
        actor.require("settings.manage")
        with self._uow() as uow:
            return uow.settings.all()


class UpdateSetting:
    def __init__(self, uow: UowFactory, cache: AuthCache) -> None:
        self._uow = uow
        self._cache = cache

    def __call__(self, actor: Actor, key: str, value: Any) -> Any:
        actor.require("settings.manage")
        if key not in SETTINGS:
            raise NotFound()
        normalized = SETTINGS[key][1](value)
        with self._uow() as uow:
            old = uow.settings.all().get(key)
            uow.settings.set(key, normalized, actor.user_id)
            uow.audit.record(
                actor=actor,
                action="setting.updated",
                entity_type="setting",
                entity_id=key,
                before={"value": old},
                after={"value": normalized},
            )
            uow.after_commit(self._cache.invalidate_settings)
            uow.commit()
            return normalized
