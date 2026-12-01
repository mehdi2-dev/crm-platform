"""İsteği yapan kişi (`Actor`) ve kayıt görünürlüğü (`AccessScope`), ADR-0005.

Kapsamlı kayıt döndüren her repository metodu bir `AccessScope` alır ve filtreyi merkezi
olarak uygular. Kapsam dışı kayıt her zaman 404 olarak görünür; izin eksikliği 403'tür.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import StrEnum

from crm.shared.domain.errors import PermissionDenied


class Role(StrEnum):
    ADMIN = "admin"
    MANAGER = "manager"
    SALES_REP = "sales_rep"


class ScopeKind(StrEnum):
    ALL = "all"
    TEAM = "team"
    OWNER = "owner"


@dataclass(frozen=True, slots=True)
class Actor:
    user_id: uuid.UUID
    role: Role
    team_id: uuid.UUID | None
    permissions: frozenset[str] = field(default_factory=frozenset)

    def has(self, permission: str) -> bool:
        return permission in self.permissions

    def require(self, permission: str) -> None:
        if permission not in self.permissions:
            raise PermissionDenied(permission)

    @property
    def scope(self) -> AccessScope:
        return AccessScope.for_actor(self)


@dataclass(frozen=True, slots=True)
class AccessScope:
    kind: ScopeKind
    user_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None

    @classmethod
    def for_actor(cls, actor: Actor) -> AccessScope:
        if actor.role is Role.ADMIN:
            return cls(ScopeKind.ALL)
        if actor.role is Role.MANAGER:
            # Ekibi olmayan yönetici hiçbir ekip kaydını görmez (NULL hiçbir şeyle eşleşmez).
            return cls(ScopeKind.TEAM, user_id=actor.user_id, team_id=actor.team_id)
        return cls(ScopeKind.OWNER, user_id=actor.user_id, team_id=actor.team_id)

    @classmethod
    def system(cls) -> AccessScope:
        """Yalnızca sistem process'leri (consumer, scheduler) için."""
        return cls(ScopeKind.ALL)

    def allows(self, owner_id: uuid.UUID | None, team_id: uuid.UUID | None) -> bool:
        if self.kind is ScopeKind.ALL:
            return True
        if self.kind is ScopeKind.TEAM:
            return self.team_id is not None and team_id == self.team_id
        return owner_id is not None and owner_id == self.user_id
