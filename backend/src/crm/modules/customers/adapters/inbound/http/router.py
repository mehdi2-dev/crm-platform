"""Müşteri ve iletişim kişisi uçları (rest.md §2.4)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from crm.modules.customers.application.ports import CustomerFilters
from crm.modules.customers.application.use_cases import ContactData, CustomerData
from crm.modules.customers.domain.model import CustomerType
from crm.platform.auth import CurrentActor
from crm.shared.application.pagination import PageRequest

router = APIRouter(tags=["customers"])


def use_cases(request: Request):
    return request.app.state.container.customers


UseCases = Annotated[Any, Depends(use_cases)]


class CustomerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    type: CustomerType
    display_name: str
    first_name: str | None
    last_name: str | None
    company_name: str | None
    tax_office: str | None
    tax_number: str | None
    email: str | None
    phone: str | None
    address: str | None
    city: str | None
    owner_id: uuid.UUID
    team_id: uuid.UUID | None
    source_lead_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class ContactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    full_name: str
    title: str | None
    email: str | None
    phone: str | None
    is_primary: bool


class CustomerDetailOut(CustomerOut):
    primary_contact: ContactOut | None
    allowed_actions: list[str]


class CustomerPage(BaseModel):
    items: list[CustomerOut]
    page: int
    page_size: int
    total: int


class CustomerFields(BaseModel):
    first_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    national_id: str | None = Field(default=None, max_length=11)
    company_name: str | None = Field(default=None, max_length=200)
    tax_office: str | None = Field(default=None, max_length=100)
    tax_number: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=32)
    address: str | None = Field(default=None, max_length=1000)
    city: str | None = Field(default=None, max_length=80)


class CustomerIn(CustomerFields):
    type: CustomerType
    owner_id: uuid.UUID | None = None


class CustomerPatch(CustomerFields):
    type: CustomerType | None = None


class AssignIn(BaseModel):
    owner_id: uuid.UUID


class ContactIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    title: str | None = Field(default=None, max_length=100)
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=32)
    is_primary: bool = False


class ContactPatch(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    title: str | None = Field(default=None, max_length=100)
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=32)
    is_primary: bool | None = None


def _detail(customer, contacts, actor) -> CustomerDetailOut:
    primary = next((c for c in contacts if c.is_primary), None)
    actions = [
        a for a, p in (("update", "customers.update"), ("assign", "customers.assign"),
                       ("delete", "customers.delete"), ("create_quote", "quotes.create"))
        if actor.has(p)
    ]  # fmt: skip
    return CustomerDetailOut(
        **CustomerOut.model_validate(customer).model_dump(),
        primary_contact=ContactOut.model_validate(primary) if primary else None,
        allowed_actions=actions,
    )


@router.get("/customers", response_model=CustomerPage)
def list_customers(
    actor: CurrentActor,
    uc: UseCases,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    type: CustomerType | None = None,
    owner_id: uuid.UUID | None = None,
    team_id: uuid.UUID | None = None,
    city: str | None = None,
    q: Annotated[str | None, Query(min_length=2, max_length=100)] = None,
):
    result = uc.list(
        actor, CustomerFilters(type, owner_id, team_id, city, q), PageRequest(page, page_size)
    )
    return CustomerPage(
        items=[CustomerOut.model_validate(c) for c in result.items],
        page=result.page, page_size=result.page_size, total=result.total,
    )  # fmt: skip


@router.post("/customers", response_model=CustomerDetailOut, status_code=201)
def create_customer(body: CustomerIn, actor: CurrentActor, uc: UseCases, response: Response):
    data = CustomerData(**body.model_dump(exclude={"owner_id"}))
    customer = uc.create(actor, data, body.owner_id)
    response.headers["Location"] = f"/api/v1/customers/{customer.id}"
    return _detail(customer, [], actor)


@router.get("/customers/{customer_id}", response_model=CustomerDetailOut)
def get_customer(customer_id: uuid.UUID, actor: CurrentActor, uc: UseCases):
    customer, contacts = uc.get(actor, customer_id)
    return _detail(customer, contacts, actor)


@router.patch("/customers/{customer_id}", response_model=CustomerDetailOut)
def update_customer(customer_id: uuid.UUID, body: CustomerPatch, actor: CurrentActor, uc: UseCases):
    customer = uc.update(actor, customer_id, body.model_dump(exclude_unset=True))
    return _detail(customer, uc.contacts.list(actor, customer_id), actor)


@router.delete("/customers/{customer_id}", status_code=204)
def delete_customer(customer_id: uuid.UUID, actor: CurrentActor, uc: UseCases) -> Response:
    uc.delete(actor, customer_id)
    return Response(status_code=204)


@router.post("/customers/{customer_id}/assign", response_model=CustomerDetailOut)
def assign_customer(customer_id: uuid.UUID, body: AssignIn, actor: CurrentActor, uc: UseCases):
    customer = uc.assign(actor, customer_id, body.owner_id)
    return _detail(customer, uc.contacts.list(actor, customer_id), actor)


@router.get("/customers/{customer_id}/contacts", response_model=list[ContactOut])
def list_contacts(customer_id: uuid.UUID, actor: CurrentActor, uc: UseCases):
    return uc.contacts.list(actor, customer_id)


@router.post("/customers/{customer_id}/contacts", response_model=ContactOut, status_code=201)
def add_contact(customer_id: uuid.UUID, body: ContactIn, actor: CurrentActor, uc: UseCases):
    return uc.contacts.add(actor, customer_id, ContactData(**body.model_dump()))


@router.patch("/customers/{customer_id}/contacts/{contact_id}", response_model=ContactOut)
def update_contact(
    customer_id: uuid.UUID, contact_id: uuid.UUID, body: ContactPatch, actor: CurrentActor,
    uc: UseCases,
):  # fmt: skip
    return uc.contacts.update(actor, customer_id, contact_id, body.model_dump(exclude_unset=True))


@router.delete("/customers/{customer_id}/contacts/{contact_id}", status_code=204)
def delete_contact(
    customer_id: uuid.UUID, contact_id: uuid.UUID, actor: CurrentActor, uc: UseCases
) -> Response:
    uc.contacts.delete(actor, customer_id, contact_id)
    return Response(status_code=204)
