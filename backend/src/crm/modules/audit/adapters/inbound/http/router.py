"""Denetim kayıtları (rest.md §2.9). Değiştirme/silme ucu yoktur."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict

from crm.modules.audit.application.queries import AuditFilters
from crm.platform.auth import CurrentActor
from crm.shared.application.pagination import PageRequest

router = APIRouter(tags=["audit"])


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_type: str
    actor_id: uuid.UUID | None
    actor_role: str | None
    action: str
    entity_type: str
    entity_id: str
    team_id: uuid.UUID | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    correlation_id: str | None
    created_at: datetime


class AuditPage(BaseModel):
    items: list[AuditOut]
    page: int
    page_size: int
    total: int


@router.get("/audit-logs", response_model=AuditPage)
def list_audit_logs(
    request: Request,
    actor: CurrentActor,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    entity_type: str | None = None,
    entity_id: str | None = None,
    actor_id: uuid.UUID | None = None,
    action: str | None = None,
    created_from: datetime | None = None,
    created_to: datetime | None = None,
):
    list_logs = request.app.state.container.list_audit_logs
    result = list_logs(
        actor,
        AuditFilters(entity_type, entity_id, actor_id, action, created_from, created_to),
        PageRequest(page, page_size),
    )
    return AuditPage(
        items=[AuditOut.model_validate(i) for i in result.items],
        page=result.page,
        page_size=result.page_size,
        total=result.total,
    )
