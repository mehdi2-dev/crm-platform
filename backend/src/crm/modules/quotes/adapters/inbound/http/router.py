"""Teklif uçları (rest.md §2.6). PDF önizleme (RPC) PDF Service modülüyle gelecek."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from crm.modules.quotes.application.ports import QuoteFilters
from crm.modules.quotes.application.use_cases import LineInput, QuoteContent
from crm.modules.quotes.domain.model import QuoteStatus
from crm.platform.auth import CurrentActor
from crm.shared.application.pagination import PageRequest

router = APIRouter(tags=["quotes"])


def use_cases(request: Request):
    return request.app.state.container.quotes


UseCases = Annotated[Any, Depends(use_cases)]


class LineIn(BaseModel):
    product_id: uuid.UUID
    quantity: int = Field(gt=0, le=1_000_000)
    discount_rate: Decimal = Decimal(0)


class ContentIn(BaseModel):
    valid_until: date
    header_discount_rate: Decimal = Decimal(0)
    notes: str | None = Field(default=None, max_length=4000)
    lines: list[LineIn] = Field(min_length=1, max_length=200)

    def content(self) -> QuoteContent:
        return QuoteContent(
            valid_until=self.valid_until,
            lines=[LineInput(li.product_id, li.quantity, li.discount_rate) for li in self.lines],
            header_discount_rate=self.header_discount_rate,
            notes=self.notes,
        )


class QuoteIn(ContentIn):
    customer_id: uuid.UUID


class RejectIn(BaseModel):
    reason: str | None = Field(default=None, max_length=2000)


class LineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    line_no: int
    product_id: uuid.UUID
    sku: str
    product_name: str
    product_type: str
    category_name: str
    quantity: int
    unit_price: Decimal
    vat_rate: Decimal
    discount_rate: Decimal
    line_subtotal: Decimal
    line_discount: Decimal
    line_net: Decimal
    line_vat: Decimal
    line_total: Decimal


class VersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    version_no: int
    status: QuoteStatus
    valid_until: date
    currency: str
    header_discount_rate: Decimal
    subtotal: Decimal
    discount_total: Decimal
    net_total: Decimal
    vat_total: Decimal
    grand_total: Decimal
    effective_discount_rate: Decimal
    notes: str | None
    approval_required: bool | None
    discount_threshold: Decimal | None
    decided_by: uuid.UUID | None
    decided_at: datetime | None
    decision_reason: str | None
    created_by: uuid.UUID
    created_at: datetime


class VersionDetailOut(VersionOut):
    lines: list[LineOut]


class QuoteSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    quote_number: str
    customer_id: uuid.UUID
    owner_id: uuid.UUID
    team_id: uuid.UUID | None
    status: QuoteStatus
    current_version_no: int
    created_at: datetime
    updated_at: datetime


class QuoteDetailOut(QuoteSummaryOut):
    current_version: VersionDetailOut
    pdf_url: str
    allowed_actions: list[str]


class QuotePage(BaseModel):
    items: list[QuoteSummaryOut]
    page: int
    page_size: int
    total: int


def allowed_actions(quote, version, actor) -> list[str]:
    status = QuoteStatus(version.status)
    actions = []
    if status in (QuoteStatus.DRAFT, QuoteStatus.APPROVED, QuoteStatus.REJECTED) and actor.has(
        "quotes.update"
    ):
        actions.append("revise")
    if status is QuoteStatus.DRAFT and actor.has("quotes.submit"):
        actions.append("submit")
    if (
        status is QuoteStatus.PENDING_APPROVAL
        and actor.has("quotes.approve")
        and actor.user_id != quote.owner_id
    ):
        actions += ["approve", "reject"]
    if status is QuoteStatus.APPROVED and actor.has("sales.create"):
        actions.append("create_sale")
    return actions


def _detail(quote, version, actor) -> QuoteDetailOut:
    return QuoteDetailOut(
        **QuoteSummaryOut.model_validate(quote).model_dump(),
        current_version=VersionDetailOut.model_validate(version),
        pdf_url=f"/files/pdf/quotes/{quote.id}/versions/{version.version_no}",
        allowed_actions=allowed_actions(quote, version, actor),
    )


@router.get("/quotes", response_model=QuotePage)
def list_quotes(
    actor: CurrentActor,
    uc: UseCases,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    status: str | None = None,
    customer_id: uuid.UUID | None = None,
    owner_id: uuid.UUID | None = None,
    team_id: uuid.UUID | None = None,
    valid_until_from: date | None = None,
    valid_until_to: date | None = None,
    q: Annotated[str | None, Query(min_length=2, max_length=40)] = None,
):
    statuses = frozenset(QuoteStatus(s) for s in status.split(",")) if status else None
    filters = QuoteFilters(
        statuses, customer_id, owner_id, team_id, valid_until_from, valid_until_to, q
    )
    result = uc.list(actor, filters, PageRequest(page, page_size))
    return QuotePage(
        items=[QuoteSummaryOut.model_validate(x) for x in result.items],
        page=result.page,
        page_size=result.page_size,
        total=result.total,
    )


@router.post("/quotes", response_model=QuoteDetailOut, status_code=201)
def create_quote(body: QuoteIn, actor: CurrentActor, uc: UseCases, response: Response):
    quote, version = uc.create(actor, body.customer_id, body.content())
    response.headers["Location"] = f"/api/v1/quotes/{quote.id}"
    return _detail(quote, version, actor)


@router.get("/quotes/{quote_id}", response_model=QuoteDetailOut)
def get_quote(quote_id: uuid.UUID, actor: CurrentActor, uc: UseCases):
    return _detail(*uc.get(actor, quote_id), actor)


@router.get("/quotes/{quote_id}/versions", response_model=list[VersionOut])
def list_versions(quote_id: uuid.UUID, actor: CurrentActor, uc: UseCases):
    return uc.versions(actor, quote_id)


@router.get("/quotes/{quote_id}/versions/{version_no}", response_model=VersionDetailOut)
def get_version(quote_id: uuid.UUID, version_no: int, actor: CurrentActor, uc: UseCases):
    return uc.get(actor, quote_id, version_no)[1]


@router.post("/quotes/{quote_id}/revisions", response_model=QuoteDetailOut, status_code=201)
def revise(quote_id: uuid.UUID, body: ContentIn, actor: CurrentActor, uc: UseCases):
    return _detail(*uc.revise(actor, quote_id, body.content()), actor)


@router.post("/quotes/{quote_id}/submit", response_model=QuoteDetailOut)
def submit(quote_id: uuid.UUID, actor: CurrentActor, uc: UseCases):
    return _detail(*uc.submit(actor, quote_id), actor)


@router.post("/quotes/{quote_id}/approve", response_model=QuoteDetailOut)
def approve(quote_id: uuid.UUID, actor: CurrentActor, uc: UseCases):
    return _detail(*uc.decide(actor, quote_id, True), actor)


@router.post("/quotes/{quote_id}/reject", response_model=QuoteDetailOut)
def reject(quote_id: uuid.UUID, body: RejectIn, actor: CurrentActor, uc: UseCases):
    return _detail(*uc.decide(actor, quote_id, False, body.reason), actor)


@router.post("/quotes/{quote_id}/versions/{version_no}/preview")
def preview(quote_id: uuid.UUID, version_no: int, actor: CurrentActor, uc: UseCases) -> Response:
    """Anında PDF önizleme (senkron RabbitMQ RPC, en fazla 5 sn; ADR-0026). Saklanmaz."""
    from crm_common.context import get_correlation_id

    content = uc.preview(actor, quote_id, version_no, get_correlation_id())
    return Response(content, media_type="application/pdf", headers={
        "Content-Disposition": f'inline; filename="onizleme-{quote_id}-v{version_no}.pdf"',
        "Cache-Control": "no-store",
    })  # fmt: skip
