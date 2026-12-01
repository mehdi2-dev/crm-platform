"""identity HTTP uçları (rest.md §2.1–2.2)."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response, status

from crm.modules.identity.adapters.inbound.http.schemas import (
    ChangePasswordIn,
    LoginIn,
    LoginOut,
    MeOut,
    PageOut,
    PermissionOut,
    RoleOut,
    RolePermissionsIn,
    SettingIn,
    SettingOut,
    TeamDetailOut,
    TeamIn,
    TeamOut,
    UserCreateIn,
    UserOut,
    UserUpdateIn,
)
from crm.modules.identity.application.auth import Session
from crm.modules.identity.application.ports import UserFilters
from crm.modules.identity.application.teams import TeamCommand
from crm.modules.identity.application.users import CreateUserCommand, UpdateUserCommand
from crm.platform.auth import CurrentActor
from crm.shared.application.pagination import PageRequest
from crm.shared.domain.access import Role

REFRESH_COOKIE = "crm_refresh"
COOKIE_PATH = "/api/v1/auth"

router = APIRouter()


def use_cases(request: Request):
    return request.app.state.container.identity


UseCases = Annotated[Any, Depends(use_cases)]


def page_params(
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> PageRequest:
    return PageRequest(page, page_size)


Paging = Annotated[PageRequest, Depends(page_params)]


def _me(user, permissions) -> MeOut:
    return MeOut(**UserOut.model_validate(user).model_dump(), permissions=sorted(permissions))


def _session_response(session: Session, request: Request, response: Response) -> LoginOut:
    secure = request.app.state.container.settings.cookie_secure
    response.set_cookie(
        REFRESH_COOKIE,
        session.refresh_token,
        expires=session.refresh_expires_at,
        path=COOKIE_PATH,
        httponly=True,
        secure=secure,
        samesite="strict",
    )
    response.headers["Cache-Control"] = "no-store"
    return LoginOut(
        access_token=session.access.token,
        expires_in=session.access.expires_in,
        user=_me(session.user, session.permissions),
    )


# --- oturum ---------------------------------------------------------------------------
@router.post("/auth/login", response_model=LoginOut, tags=["auth"])
def login(body: LoginIn, request: Request, response: Response, uc: UseCases) -> LoginOut:
    client_ip = request.client.host if request.client else "unknown"
    session = uc.login(body.email, body.password, client_ip)
    return _session_response(session, request, response)


@router.post("/auth/refresh", response_model=LoginOut, tags=["auth"])
def refresh(request: Request, response: Response, uc: UseCases) -> LoginOut:
    session = uc.refresh(request.cookies.get(REFRESH_COOKIE))
    return _session_response(session, request, response)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT, tags=["auth"])
def logout(request: Request, actor: CurrentActor, uc: UseCases) -> Response:
    uc.logout(request.cookies.get(REFRESH_COOKIE))
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(REFRESH_COOKIE, path=COOKIE_PATH)
    return response


@router.get("/auth/me", response_model=MeOut, tags=["auth"])
def me(actor: CurrentActor, uc: UseCases) -> MeOut:
    user, permissions = uc.get_me(actor)
    return _me(user, permissions)


@router.put("/auth/me/password", status_code=status.HTTP_204_NO_CONTENT, tags=["auth"])
def change_password(body: ChangePasswordIn, actor: CurrentActor, uc: UseCases) -> Response:
    uc.change_password(actor, body.current_password, body.new_password)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(REFRESH_COOKIE, path=COOKIE_PATH)
    return response


# --- kullanıcılar ---------------------------------------------------------------------
@router.get("/users", response_model=PageOut[UserOut], tags=["users"])
def list_users(
    actor: CurrentActor,
    uc: UseCases,
    paging: Paging,
    role: Role | None = None,
    team_id: uuid.UUID | None = None,
    is_active: bool | None = None,
    q: Annotated[str | None, Query(min_length=2, max_length=100)] = None,
):
    result = uc.list_users(actor, UserFilters(role, team_id, is_active, q), paging)
    return PageOut[UserOut](
        items=[UserOut.model_validate(u) for u in result.items],
        page=result.page,
        page_size=result.page_size,
        total=result.total,
    )


@router.post("/users", response_model=UserOut, status_code=201, tags=["users"])
def create_user(body: UserCreateIn, actor: CurrentActor, uc: UseCases, response: Response):
    user = uc.create_user(actor, CreateUserCommand(**body.model_dump()))
    response.headers["Location"] = f"/api/v1/users/{user.id}"
    return user


@router.get("/users/{user_id}", response_model=UserOut, tags=["users"])
def get_user(user_id: uuid.UUID, actor: CurrentActor, uc: UseCases):
    return uc.get_user(actor, user_id)


@router.patch("/users/{user_id}", response_model=UserOut, tags=["users"])
def update_user(user_id: uuid.UUID, body: UserUpdateIn, actor: CurrentActor, uc: UseCases):
    command = UpdateUserCommand(
        full_name=body.full_name,
        role=body.role,
        team_id=body.team_id,
        team_id_set="team_id" in body.model_fields_set,
    )
    return uc.update_user(actor, user_id, command)


@router.post("/users/{user_id}/deactivate", response_model=UserOut, tags=["users"])
def deactivate_user(user_id: uuid.UUID, actor: CurrentActor, uc: UseCases):
    return uc.set_user_active(actor, user_id, False)


@router.post("/users/{user_id}/activate", response_model=UserOut, tags=["users"])
def activate_user(user_id: uuid.UUID, actor: CurrentActor, uc: UseCases):
    return uc.set_user_active(actor, user_id, True)


# --- ekipler --------------------------------------------------------------------------
@router.get("/teams", response_model=PageOut[TeamOut], tags=["teams"])
def list_teams(actor: CurrentActor, uc: UseCases, paging: Paging):
    result = uc.list_teams(actor, paging)
    return PageOut[TeamOut](
        items=[TeamOut.model_validate(t) for t in result.items],
        page=result.page,
        page_size=result.page_size,
        total=result.total,
    )


@router.post("/teams", response_model=TeamOut, status_code=201, tags=["teams"])
def create_team(body: TeamIn, actor: CurrentActor, uc: UseCases, response: Response):
    team = uc.create_team(actor, TeamCommand(body.name, body.manager_id, True))
    response.headers["Location"] = f"/api/v1/teams/{team.id}"
    return team


@router.get("/teams/{team_id}", response_model=TeamDetailOut, tags=["teams"])
def get_team(team_id: uuid.UUID, actor: CurrentActor, uc: UseCases):
    team, members = uc.get_team(actor, team_id)
    return TeamDetailOut(
        **TeamOut.model_validate(team).model_dump(),
        members=[UserOut.model_validate(m) for m in members],
    )


@router.patch("/teams/{team_id}", response_model=TeamOut, tags=["teams"])
def update_team(team_id: uuid.UUID, body: TeamIn, actor: CurrentActor, uc: UseCases):
    command = TeamCommand(body.name, body.manager_id, "manager_id" in body.model_fields_set)
    return uc.update_team(actor, team_id, command)


@router.delete("/teams/{team_id}", status_code=204, tags=["teams"])
def delete_team(team_id: uuid.UUID, actor: CurrentActor, uc: UseCases) -> Response:
    uc.delete_team(actor, team_id)
    return Response(status_code=204)


# --- roller, izinler, ayarlar ---------------------------------------------------------
@router.get("/roles", response_model=list[RoleOut], tags=["roles"])
def list_roles(actor: CurrentActor, uc: UseCases):
    return [RoleOut(code=r, permissions=sorted(p)) for r, p in uc.list_roles(actor).items()]


@router.get("/permissions", response_model=list[PermissionOut], tags=["roles"])
def list_permissions(actor: CurrentActor, uc: UseCases):
    return [PermissionOut(code=c, description=d) for c, d in uc.list_permissions(actor).items()]


@router.put("/roles/{code}/permissions", response_model=RoleOut, tags=["roles"])
def set_role_permissions(code: Role, body: RolePermissionsIn, actor: CurrentActor, uc: UseCases):
    permissions = uc.set_role_permissions(actor, code, set(body.permissions))
    return RoleOut(code=code, permissions=sorted(permissions))


@router.get("/settings", response_model=list[SettingOut], tags=["settings"])
def list_settings(actor: CurrentActor, uc: UseCases):
    return [SettingOut(key=k, value=v) for k, v in sorted(uc.list_settings(actor).items())]


@router.put("/settings/{key}", response_model=SettingOut, tags=["settings"])
def update_setting(key: str, body: SettingIn, actor: CurrentActor, uc: UseCases):
    return SettingOut(key=key, value=uc.update_setting(actor, key, body.value))
