"""identity use case'lerinin bağlanması. `Container.identity` olarak erişilir."""

from __future__ import annotations

from dataclasses import dataclass

from crm.modules.identity.application.admin import (
    ListPermissions,
    ListRoles,
    ListSettings,
    SetRolePermissions,
    UpdateSetting,
)
from crm.modules.identity.application.auth import (
    ChangeOwnPassword,
    GetMe,
    Login,
    Logout,
    RefreshSession,
)
from crm.modules.identity.application.ports import (
    AuthCache,
    LoginRateLimiter,
    OwnedRecordsTeamMover,
    PasswordHasher,
    TokenIssuer,
)
from crm.modules.identity.application.teams import (
    CreateTeam,
    DeleteTeam,
    GetTeam,
    ListTeams,
    UpdateTeam,
)
from crm.modules.identity.application.users import (
    CreateUser,
    GetUser,
    ListUsers,
    SetUserActive,
    UpdateUser,
)
from crm.shared.application.ports import Clock


@dataclass
class IdentityUseCases:
    login: Login
    refresh: RefreshSession
    logout: Logout
    get_me: GetMe
    change_password: ChangeOwnPassword
    list_users: ListUsers
    get_user: GetUser
    create_user: CreateUser
    update_user: UpdateUser
    set_user_active: SetUserActive
    list_teams: ListTeams
    get_team: GetTeam
    create_team: CreateTeam
    update_team: UpdateTeam
    delete_team: DeleteTeam
    list_roles: ListRoles
    list_permissions: ListPermissions
    set_role_permissions: SetRolePermissions
    list_settings: ListSettings
    update_setting: UpdateSetting


def build_identity(
    uow,
    *,
    hasher: PasswordHasher,
    tokens: TokenIssuer,
    limiter: LoginRateLimiter,
    cache: AuthCache,
    mover: OwnedRecordsTeamMover,
    clock: Clock,
) -> IdentityUseCases:
    return IdentityUseCases(
        login=Login(uow, hasher, tokens, limiter, clock),
        refresh=RefreshSession(uow, tokens, clock),
        logout=Logout(uow, clock),
        get_me=GetMe(uow),
        change_password=ChangeOwnPassword(uow, hasher, cache, clock),
        list_users=ListUsers(uow),
        get_user=GetUser(uow),
        create_user=CreateUser(uow, hasher, clock),
        update_user=UpdateUser(uow, mover, cache, clock),
        set_user_active=SetUserActive(uow, cache, clock),
        list_teams=ListTeams(uow),
        get_team=GetTeam(uow),
        create_team=CreateTeam(uow, mover, cache, clock),
        update_team=UpdateTeam(uow, mover, cache, clock),
        delete_team=DeleteTeam(uow, clock),
        list_roles=ListRoles(uow),
        list_permissions=ListPermissions(),
        set_role_permissions=SetRolePermissions(uow, cache),
        list_settings=ListSettings(uow),
        update_setting=UpdateSetting(uow, cache),
    )
