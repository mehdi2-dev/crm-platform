from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Protocol

from crm.modules.reporting_requests.domain.model import ReportRequest, ReportStatus, ReportType
from crm.shared.application.directory import UserDirectory
from crm.shared.application.pagination import Page, PageRequest
from crm.shared.application.ports import UnitOfWork
from crm.shared.domain.access import AccessScope


@dataclass(frozen=True, slots=True)
class ReportFilters:
    status: ReportStatus | None = None
    report_type: ReportType | None = None


class ReportRequestRepository(Protocol):
    def get(self, request_id: uuid.UUID, scope: AccessScope) -> ReportRequest | None: ...
    def by_idempotency_key(self, user_id: uuid.UUID, key: str) -> ReportRequest | None: ...
    def add(self, request: ReportRequest) -> None: ...
    def list(
        self, scope: AccessScope, filters: ReportFilters, page: PageRequest
    ) -> Page[ReportRequest]: ...
    def finish(self, request_id: uuid.UUID, values: dict) -> bool:
        """Yalnızca `queued` talebi günceller (son durum ezilmez); güncellendiyse True."""
        ...


class ReportsUnitOfWork(UnitOfWork, Protocol):
    reports: ReportRequestRepository
    users: UserDirectory
