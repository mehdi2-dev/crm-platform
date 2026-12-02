from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from crm.modules.reporting_requests.adapters.outbound.models import report_requests
from crm.modules.reporting_requests.application.ports import ReportFilters
from crm.modules.reporting_requests.domain.model import ReportRequest, ReportStatus
from crm.shared.application.pagination import Page, PageRequest
from crm.shared.domain.access import AccessScope, ScopeKind


def scope_filter(query, scope: AccessScope):
    """Talebin sahibi `requested_by`; ekip `team_id` (talep anındaki ekip)."""
    if scope.kind is ScopeKind.TEAM:
        return query.where(report_requests.c.team_id == scope.team_id)
    if scope.kind is ScopeKind.OWNER:
        return query.where(report_requests.c.requested_by == scope.user_id)
    return query


class SqlReportRequestRepository:
    def __init__(self, session: Session) -> None:
        self._s = session

    def get(self, request_id: uuid.UUID, scope: AccessScope) -> ReportRequest | None:
        query = select(ReportRequest).where(report_requests.c.id == request_id)
        return self._s.scalars(scope_filter(query, scope)).first()

    def by_idempotency_key(self, user_id: uuid.UUID, key: str) -> ReportRequest | None:
        return self._s.scalars(
            select(ReportRequest).where(
                report_requests.c.requested_by == user_id,
                report_requests.c.idempotency_key == key,
            )
        ).first()

    def add(self, request: ReportRequest) -> None:
        self._s.add(request)

    def list(
        self, scope: AccessScope, filters: ReportFilters, page: PageRequest
    ) -> Page[ReportRequest]:
        query = scope_filter(select(ReportRequest), scope)
        if filters.status:
            query = query.where(report_requests.c.status == filters.status)
        if filters.report_type:
            query = query.where(report_requests.c.report_type == filters.report_type)
        total = self._s.scalar(select(func.count()).select_from(query.subquery())) or 0
        rows = self._s.scalars(
            query.order_by(report_requests.c.requested_at.desc())
            .offset(page.offset)
            .limit(page.page_size)
        )
        return Page(list(rows), page.page, page.page_size, total)

    def finish(self, request_id: uuid.UUID, values: dict) -> bool:
        result = self._s.execute(
            update(report_requests)
            .where(
                report_requests.c.id == request_id,
                report_requests.c.status == ReportStatus.QUEUED,
            )
            .values(**values, updated_at=datetime.now(UTC))
        )
        return result.rowcount == 1
