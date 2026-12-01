"""`identity` modülünün diğer modüllere ve platforma açılan tek girişi (mimari.md §3)."""

from __future__ import annotations

import uuid
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from crm.modules.identity.adapters.outbound.models import role_permissions, users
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
