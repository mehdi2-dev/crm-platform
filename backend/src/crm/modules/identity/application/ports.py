"""identity modülünün outbound portları (mimari.md §6.2)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from crm.modules.identity.domain.model import Team, User
from crm.shared.application.pagination import Page, PageRequest
from crm.shared.application.ports import UnitOfWork
from crm.shared.domain.access import AccessScope, Role


@dataclass(frozen=True, slots=True)
class UserFilters:
    role: Role | None = None
    team_id: uuid.UUID | None = None
    is_active: bool | None = None
    q: str | None = None


class UserRepository(Protocol):
    def get(self, user_id: uuid.UUID, *, for_update: bool = False) -> User | None: ...
    def get_by_email(self, email: str) -> User | None: ...
    def email_exists(self, email: str) -> bool: ...
    def add(self, user: User) -> None: ...
    def list(self, scope: AccessScope, filters: UserFilters, page: PageRequest) -> Page[User]: ...
    def count_active_admins(self) -> int: ...
    def count_team_members(self, team_id: uuid.UUID) -> int: ...
    def team_members(self, team_id: uuid.UUID) -> list[User]: ...


class TeamRepository(Protocol):
    def get(self, team_id: uuid.UUID, *, for_update: bool = False) -> Team | None: ...
    def name_exists(self, name: str, exclude_id: uuid.UUID | None = None) -> bool: ...
    def managed_by(self, user_id: uuid.UUID) -> Team | None: ...
    def add(self, team: Team) -> None: ...
    def list(self, scope: AccessScope, page: PageRequest) -> Page[Team]: ...


class RolePermissionRepository(Protocol):
    def permissions_for(self, role: Role) -> frozenset[str]: ...
    def all(self) -> dict[Role, frozenset[str]]: ...
    def replace(self, role: Role, permissions: frozenset[str]) -> None: ...


class SettingsRepository(Protocol):
    def all(self) -> dict[str, Any]: ...
    def set(self, key: str, value: Any, updated_by: uuid.UUID) -> None: ...


@dataclass(slots=True)
class RefreshTokenRecord:
    id: uuid.UUID
    user_id: uuid.UUID
    family_id: uuid.UUID
    expires_at: datetime
    revoked_at: datetime | None


class RefreshTokenStore(Protocol):
    def create(
        self, user_id: uuid.UUID, family_id: uuid.UUID, expires_at: datetime
    ) -> tuple[uuid.UUID, str]:
        """Yeni token kaydı açar; (kayıt id'si, ham token) döner. DB'de yalnızca hash durur."""
        ...

    def find(self, raw_token: str, *, for_update: bool = False) -> RefreshTokenRecord | None: ...
    def mark_replaced(self, token_id: uuid.UUID, replaced_by: uuid.UUID, at: datetime) -> None: ...
    def revoke_family(self, family_id: uuid.UUID, at: datetime) -> None: ...
    def revoke_user(self, user_id: uuid.UUID, at: datetime) -> None: ...


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str: ...
    def verify(self, password: str, password_hash: str | None) -> bool:
        """Hash yoksa da sabit süreli bir doğrulama yapar (kullanıcı varlığı sızmasın)."""
        ...


@dataclass(frozen=True, slots=True)
class AccessToken:
    token: str
    expires_in: int


class TokenIssuer(Protocol):
    def issue(self, user: User) -> AccessToken: ...


class LoginRateLimiter(Protocol):
    def check(self, key: str) -> None:
        """Sınır aşıldıysa `TooManyAttempts` fırlatır."""
        ...

    def record_failure(self, key: str) -> None: ...
    def reset(self, key: str) -> None: ...


class OwnedRecordsTeamMover(Protocol):
    """Kullanıcının ekibi değişince açık kayıtlarının `team_id`'sini taşır (EK-12).
    Diğer modüllerin facade'larıyla bağlanır; aynı transaction'da çalışır."""

    def move(self, uow: UnitOfWork, user_id: uuid.UUID, new_team_id: uuid.UUID | None) -> None: ...


class AuthCache(Protocol):
    """Actor bilgisinin cache'i (ADR-0023). Değişiklikte commit sonrası silinir."""

    def invalidate_user(self, user_id: uuid.UUID) -> None: ...
    def invalidate_role(self, role: Role) -> None: ...
    def invalidate_settings(self) -> None: ...


class IdentityUnitOfWork(UnitOfWork, Protocol):
    users: UserRepository
    teams: TeamRepository
    roles: RolePermissionRepository
    settings: SettingsRepository
    refresh_tokens: RefreshTokenStore
