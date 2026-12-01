"""`identity` modülünün diğer modüllere ve platforma açılan tek girişi (mimari.md §3)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from crm.modules.identity.adapters.outbound.models import (
    role_permissions,
    system_settings,
    teams,
    users,
)
from crm.shared.application.directory import UserRef
from crm.shared.application.ports import Cache
from crm.shared.domain.access import Actor, Role

USER_TTL = 60
ROLE_TTL = 600


def make_actor_provider(
    session_factory: sessionmaker[Session], cache: Cache
) -> Callable[[uuid.UUID], Actor | None]:
    """Token'daki kullanıcı için güncel `Actor`'ı döner; pasif veya yoksa `None`.
    Kullanıcı durumu 60 sn, rol izinleri 10 dk cache'lenir (ADR-0023)."""

    def user_state(user_id: uuid.UUID) -> dict | None:
        key = f"crm:user:{user_id}"
        cached = cache.get(key)
        if cached is not None:
            return cached
        with session_factory() as session:
            row = session.execute(
                select(users.c.role, users.c.team_id, users.c.is_active).where(
                    users.c.id == user_id
                )
            ).first()
        if row is None:
            return None
        state = {
            "role": str(row.role),
            "team_id": str(row.team_id) if row.team_id else None,
            "is_active": row.is_active,
        }
        cache.set(key, state, USER_TTL)
        return state

    def role_permissions_of(role: str) -> list[str]:
        key = f"crm:role_perms:{role}"
        cached = cache.get(key)
        if cached is not None:
            return cached
        with session_factory() as session:
            perms = sorted(
                session.scalars(
                    select(role_permissions.c.permission_code).where(
                        role_permissions.c.role_code == role
                    )
                )
            )
        cache.set(key, perms, ROLE_TTL)
        return perms

    def provide(user_id: uuid.UUID) -> Actor | None:
        state = user_state(user_id)
        if state is None or not state["is_active"]:
            return None
        return Actor(
            user_id=user_id,
            role=Role(state["role"]),
            team_id=uuid.UUID(state["team_id"]) if state["team_id"] else None,
            permissions=frozenset(role_permissions_of(state["role"])),
        )

    return provide


class SqlUserDirectory:
    """`UserDirectory` portu: diğer modüller kullanıcı bilgisini çağıranın session'ından okur."""

    def __init__(self, session: Session) -> None:
        self._s = session

    def get(self, user_id: uuid.UUID) -> UserRef | None:
        row = self._s.execute(
            select(
                users.c.id, users.c.full_name, users.c.email, users.c.role, users.c.team_id,
                users.c.is_active,
            ).where(users.c.id == user_id)
        ).first()  # fmt: skip
        if row is None:
            return None
        return UserRef(row.id, row.full_name, row.email, Role(row.role), row.team_id, row.is_active)

    def team_name(self, team_id: uuid.UUID) -> str | None:
        return self._s.scalar(select(teams.c.name).where(teams.c.id == team_id))

    def team_manager(self, team_id: uuid.UUID | None) -> UserRef | None:
        if team_id is None:
            return None
        manager_id = self._s.scalar(
            select(teams.c.manager_id).where(teams.c.id == team_id, teams.c.deleted_at.is_(None))
        )
        return self.get(manager_id) if manager_id else None

    def approvers(self, team_id: uuid.UUID | None, owner_id: uuid.UUID) -> list[UserRef]:
        """Ekip yöneticisi (teklif sahibi değilse) + aktif admin'ler."""
        result = []
        manager = self.team_manager(team_id)
        if manager and manager.is_active and manager.user_id != owner_id:
            result.append(manager)
        admin_ids = self._s.scalars(
            select(users.c.id).where(users.c.role == Role.ADMIN, users.c.is_active.is_(True))
        )
        result += [ref for uid in admin_ids if uid != owner_id and (ref := self.get(uid))]
        return result

    def discount_threshold(self) -> Decimal:
        value = self._s.scalar(
            select(system_settings.c.value).where(
                system_settings.c.key == "discount_approval_threshold"
            )
        )
        return Decimal(str(value if value is not None else "15.00"))
