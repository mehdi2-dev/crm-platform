from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from crm.shared.domain.access import Role


class PageOut[T](BaseModel):
    items: list[T]
    page: int
    page_size: int
    total: int


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    role: Role
    team_id: uuid.UUID | None
    is_active: bool
    last_login_at: datetime | None
    created_at: datetime
    updated_at: datetime


class MeOut(UserOut):
    permissions: list[str]


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


class LoginOut(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    expires_in: int
    user: MeOut


class ChangePasswordIn(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


class UserCreateIn(BaseModel):
    email: str = Field(max_length=254)
    full_name: str = Field(min_length=2, max_length=150)
    password: str = Field(max_length=200)
    role: Role
    team_id: uuid.UUID | None = None


class UserUpdateIn(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    role: Role | None = None
    team_id: uuid.UUID | None = None


class TeamOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    manager_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class TeamDetailOut(TeamOut):
    members: list[UserOut]


class TeamIn(BaseModel):
    name: str | None = Field(default=None, max_length=100)
    manager_id: uuid.UUID | None = None


class RoleOut(BaseModel):
    code: Role
    permissions: list[str]


class PermissionOut(BaseModel):
    code: str
    description: str


class RolePermissionsIn(BaseModel):
    permissions: list[str]


class SettingOut(BaseModel):
    key: str
    value: Any


class SettingIn(BaseModel):
    value: Any
