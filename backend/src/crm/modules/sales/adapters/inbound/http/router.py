"""Satış uçları (rest.md §2.7)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from crm.modules.sales.application.use_cases import SaleFilters
from crm.modules.sales.domain.model import SaleStatus
from crm.platform.auth import CurrentActor
from crm.shared.application.pagination import PageRequest

router = APIRouter(tags=["sales"])


def use_cases(request: Request):
    return request.app.state.container.sales


UseCases = Annotated[Any, Depends(use_cases)]


class SaleIn(BaseModel):
    quote_id: uuid.UUID
    version_no: int | None = None


class CancelIn(BaseModel):
    reason: str | None = Field(default=None, max_length=2000)


class SaleLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    line_no: int
    product_id: uuid.UUID
    sku: str
    product_name: str
    product_type: str
    quantity: int
    unit_price: Decimal
    vat_rate: Decimal
    discount_rate: Decimal
    line_net: Decimal
    line_vat: Decimal
    line_total: Decimal


class SaleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    sale_number: str
    quote_id: uuid.UUID
    customer_id: uuid.UUID
    owner_id: uuid.UUID
    team_id: uuid.UUID | None
    status: SaleStatus
    currency: str
    subtotal: Decimal
    discount_total: Decimal
    net_total: Decimal
    vat_total: Decimal
    grand_total: Decimal
    effective_discount_rate: Decimal
    sold_at: datetime
    cancelled_at: datetime | None
    cancel_reason: str | None


class SaleDetailOut(SaleOut):
    lines: list[SaleLineOut]
    pdf_url: str
    allowed_actions: list[str]


class SalePage(BaseModel):
    items: list[SaleOut]
    page: int
    page_size: int
    total: int


def _detail(sale, actor, now: datetime) -> SaleDetailOut:
    actions = []
    if (
        sale.status == SaleStatus.COMPLETED
        and actor.has("sales.cancel")
        and (sale.within_cancel_window(now) or actor.has("sales.cancel_late"))
    ):
        actions.append("cancel")
    return SaleDetailOut(
        **SaleOut.model_validate(sale).model_dump(),
        lines=[SaleLineOut.model_validate(li) for li in sale.lines],
        pdf_url=f"/files/pdf/sales/{sale.id}",
        allowed_actions=actions,
    )


@router.get("/sales", response_model=SalePage)
def list_sales(
    actor: CurrentActor,
    uc: UseCases,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    status: SaleStatus | None = None,
    owner_id: uuid.UUID | None = None,
    team_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
    sold_from: datetime | None = None,
    sold_to: datetime | None = None,
):
    filters = SaleFilters(status, owner_id, team_id, customer_id, sold_from, sold_to)
    result = uc.list(actor, filters, PageRequest(page, page_size))
    return SalePage(
        items=[SaleOut.model_validate(s) for s in result.items],
        page=result.page,
        page_size=result.page_size,
        total=result.total,
    )


@router.post("/sales", response_model=SaleDetailOut, status_code=201)
def create_sale(
    body: SaleIn, request: Request, actor: CurrentActor, uc: UseCases, response: Response
):
    sale = uc.create(actor, body.quote_id, body.version_no)
    response.headers["Location"] = f"/api/v1/sales/{sale.id}"
    return _detail(sale, actor, request.app.state.container.clock.now())


@router.get("/sales/{sale_id}", response_model=SaleDetailOut)
def get_sale(sale_id: uuid.UUID, request: Request, actor: CurrentActor, uc: UseCases):
    return _detail(uc.get(actor, sale_id), actor, request.app.state.container.clock.now())


@router.post("/sales/{sale_id}/cancel", response_model=SaleDetailOut)
def cancel_sale(
    sale_id: uuid.UUID, body: CancelIn, request: Request, actor: CurrentActor, uc: UseCases
):
    sale = uc.cancel(actor, sale_id, body.reason)
    return _detail(sale, actor, request.app.state.container.clock.now())
