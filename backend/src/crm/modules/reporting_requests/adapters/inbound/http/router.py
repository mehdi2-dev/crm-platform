"""Rapor talebi uçları (rest.md §2.10): Asynchronous Request-Reply (ADR-0014)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from crm.modules.reporting_requests.application.ports import ReportFilters
from crm.modules.reporting_requests.domain.model import ReportStatus, ReportType
from crm.platform.auth import CurrentActor
from crm.shared.application.pagination import PageRequest

router = APIRouter(tags=["reports"])
RETRY_AFTER = "5"


def use_cases(request: Request):
    return request.app.state.container.reports


UseCases = Annotated[Any, Depends(use_cases)]


class ReportIn(BaseModel):
    report_type: ReportType
    filters: dict[str, Any] = Field(default_factory=dict)


class ReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    report_type: ReportType
    filters: dict[str, Any]
    scope: dict[str, Any]
    status: ReportStatus
    requested_by: uuid.UUID
    requested_at: datetime
    finished_at: datetime | None
    row_count: int | None
    file_name: str | None
    file_size: int | None
    error_code: str | None
    error_message: str | None
    download_url: str | None


class ReportPage(BaseModel):
    items: list[ReportOut]
    page: int
    page_size: int
    total: int


def _location(report_id: uuid.UUID) -> str:
    return f"/api/v1/reports/{report_id}"


@router.post("/reports", response_model=ReportOut, status_code=202)
def request_report(
    body: ReportIn,
    response: Response,
    actor: CurrentActor,
    uc: UseCases,
    idempotency_key: Annotated[str | None, Header(max_length=64)] = None,
):
    report, _created = uc.request(actor, body.report_type, body.filters, idempotency_key)
    response.headers["Location"] = _location(report.id)
    response.headers["Retry-After"] = RETRY_AFTER
    return report


@router.get("/reports", response_model=ReportPage)
def list_reports(
    actor: CurrentActor,
    uc: UseCases,
    status: ReportStatus | None = None,
    report_type: ReportType | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    result = uc.list(actor, ReportFilters(status, report_type), PageRequest(page, page_size))
    return ReportPage(items=result.items, page=result.page, page_size=result.page_size,
                      total=result.total)  # fmt: skip


@router.get("/reports/{report_id}", response_model=ReportOut)
def get_report(report_id: uuid.UUID, response: Response, actor: CurrentActor, uc: UseCases):
    report = uc.get(actor, report_id)
    if report.status is ReportStatus.QUEUED:
        response.headers["Retry-After"] = RETRY_AFTER
    return report
