from __future__ import annotations

from typing import Self

from crm.modules.identity.adapters.outbound.sql import (
    SqlRefreshTokenStore,
    SqlRolePermissionRepository,
    SqlSettingsRepository,
    SqlTeamRepository,
    SqlUserRepository,
)
from crm.platform.uow import SqlAlchemyUnitOfWork


class SqlIdentityUnitOfWork(SqlAlchemyUnitOfWork):
    def __enter__(self) -> Self:
        super().__enter__()
        session = self.session
        self.users = SqlUserRepository(session)
        self.teams = SqlTeamRepository(session)
        self.roles = SqlRolePermissionRepository(session)
        self.settings = SqlSettingsRepository(session)
        self.refresh_tokens = SqlRefreshTokenStore(session)
        return self
