"""Lead uçları (rest.md §2.3)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from crm.modules.leads.application.ports import LeadFilters
from crm.modules.leads.application.use_cases import LeadData
from crm.modules.leads.domain.model import LeadSource, LeadStatus
from crm.platform.auth import CurrentActor
from crm.shared.application.pagination import PageRequest

router = APIRouter(tags=["leads"])


def use_cases(request: Request):
    return request.app.state.container.leads


UseCases = Annotated[Any, Depends(use_cases)]


class LeadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    contact_name: str
    company_name: str | None
    email: str | None
    phone: str | None
    phone_normalized: str | None
    tax_number: str | None
    source: LeadSource
    status: LeadStatus
    unqualified_reason: str | None
    duplicate_override_reason: str | None
    owner_id: uuid.UUID | None
    team_id: uuid.UUID | None
    converted_customer_id: uuid.UUID | None
    converted_at: datetime | None
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime


class LeadDetailOut(LeadOut):
    allowed_actions: list[str]


class LeadPage(BaseModel):
    items: list[LeadOut]
    page: int
    page_size: int
    total: int


class LeadIn(BaseModel):
    contact_name: str = Field(min_length=2, max_length=150)
    company_name: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=32)
    tax_number: str | None = Field(default=None, max_length=20)
    source: LeadSource
    owner_id: uuid.UUID | None = None
    duplicate_override_reason: str | None = Field(default=None, max_length=1000)


class LeadPatch(BaseModel):
    contact_name: str | None = Field(default=None, min_length=2, max_length=150)
    company_name: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=32)
    tax_number: str | None = Field(default=None, max_length=20)
    source: LeadSource | None = None
    duplicate_override_reason: str | None = Field(default=None, max_length=1000)


class StatusIn(BaseModel):
    status: LeadStatus
    reason: str | None = Field(default=None, max_length=1000)


class AssignIn(BaseModel):
    owner_id: uuid.UUID


class ConvertIn(BaseModel):
    customer: dict[str, Any] | None = None
    existing_customer_id: uuid.UUID | None = None


class ConvertOut(BaseModel):
    lead: LeadOut
    customer_id: uuid.UUID


class DuplicateCheckIn(BaseModel):
    email: str | None = None
    phone: str | None = None
    tax_number: str | None = None


class HistoryOut(BaseModel):
    kind: Literal["status", "assignment"]
    at: datetime
    by: uuid.UUID | None
    from_value: str | None
    to_value: str | None
    reason: str | None


def allowed_actions(lead, actor) -> list[str]:
    """Arayüz için ipucu; sunucu her isteği yine kendisi doğrular (rest.md §1.1)."""
    actions = []
    status = lead.status
    if status is not LeadStatus.CONVERTED and actor.has("leads.update"):
        actions.append("update")
    if lead.owner_id and actor.has("leads.update"):
        transitions = {
            LeadStatus.NEW: ["mark_contacted", "mark_unqualified"],
            LeadStatus.CONTACTED: ["mark_qualified", "mark_unqualified"],
            LeadStatus.QUALIFIED: ["mark_unqualified"],
        }
        actions += transitions.get(status, [])
    if status is LeadStatus.UNQUALIFIED and actor.has("leads.reopen"):
        actions.append("reopen")
    if status is LeadStatus.QUALIFIED and lead.owner_id and actor.has("leads.convert"):
        actions.append("convert")
    if lead.is_open and actor.has("leads.assign"):
        actions.append("assign")
    if status is not LeadStatus.CONVERTED and actor.has("leads.delete"):
        actions.append("delete")
    return actions


def _detail(lead, actor) -> LeadDetailOut:
    return LeadDetailOut(
        **LeadOut.model_validate(lead).model_dump(), allowed_actions=allowed_actions(lead, actor)
    )


@router.get("/leads", response_model=LeadPage)
def list_leads(
    actor: CurrentActor,
    uc: UseCases,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    status: str | None = None,
    owner_id: uuid.UUID | None = None,
    team_id: uuid.UUID | None = None,
    source: LeadSource | None = None,
    unassigned: bool | None = None,
    q: Annotated[str | None, Query(min_length=2, max_length=100)] = None,
    created_from: datetime | None = None,
    created_to: datetime | None = None,
):
    statuses = frozenset(LeadStatus(s) for s in status.split(",")) if status else None
    filters = LeadFilters(
        statuses, owner_id, team_id, source, unassigned, q, created_from, created_to
    )
    result = uc.list(actor, filters, PageRequest(page, page_size))
    return LeadPage(
        items=[LeadOut.model_validate(i) for i in result.items],
        page=result.page, page_size=result.page_size, total=result.total,
    )  # fmt: skip


@router.post("/leads", response_model=LeadDetailOut, status_code=201)
def create_lead(body: LeadIn, actor: CurrentActor, uc: UseCases, response: Response):
    data = LeadData(
        body.contact_name, body.source, body.company_name, body.email, body.phone,
        body.tax_number,
    )  # fmt: skip
    lead = uc.create(actor, data, body.owner_id, body.duplicate_override_reason)
    response.headers["Location"] = f"/api/v1/leads/{lead.id}"
    return _detail(lead, actor)


@router.post("/leads/duplicate-check")
def duplicate_check(body: DuplicateCheckIn, actor: CurrentActor, uc: UseCases):
    matches = uc.check_duplicates(actor, body.email, body.phone, body.tax_number)
    return {"matches": [m.public() for m in matches]}


@router.get("/leads/{lead_id}", response_model=LeadDetailOut)
def get_lead(lead_id: uuid.UUID, actor: CurrentActor, uc: UseCases):
    return _detail(uc.get(actor, lead_id), actor)


@router.patch("/leads/{lead_id}", response_model=LeadDetailOut)
def update_lead(lead_id: uuid.UUID, body: LeadPatch, actor: CurrentActor, uc: UseCases):
    return _detail(uc.update(actor, lead_id, body.model_dump(exclude_unset=True)), actor)


@router.delete("/leads/{lead_id}", status_code=204)
def delete_lead(lead_id: uuid.UUID, actor: CurrentActor, uc: UseCases) -> Response:
    uc.delete(actor, lead_id)
    return Response(status_code=204)


@router.post("/leads/{lead_id}/status", response_model=LeadDetailOut)
def change_status(lead_id: uuid.UUID, body: StatusIn, actor: CurrentActor, uc: UseCases):
    return _detail(uc.change_status(actor, lead_id, body.status, body.reason), actor)


@router.post("/leads/{lead_id}/assign", response_model=LeadDetailOut)
def assign(lead_id: uuid.UUID, body: AssignIn, actor: CurrentActor, uc: UseCases):
    return _detail(uc.assign(actor, lead_id, body.owner_id), actor)


@router.post("/leads/{lead_id}/convert", response_model=ConvertOut, status_code=201)
def convert(
    lead_id: uuid.UUID, body: ConvertIn, actor: CurrentActor, uc: UseCases, response: Response
):
    lead, customer_id = uc.convert(actor, lead_id, body.customer, body.existing_customer_id)
    response.headers["Location"] = f"/api/v1/customers/{customer_id}"
    return ConvertOut(lead=LeadOut.model_validate(lead), customer_id=customer_id)


@router.get("/leads/{lead_id}/history", response_model=list[HistoryOut])
def history(lead_id: uuid.UUID, actor: CurrentActor, uc: UseCases):
    return [
        HistoryOut.model_validate(e, from_attributes=True) for e in uc.get.history(actor, lead_id)
    ]
