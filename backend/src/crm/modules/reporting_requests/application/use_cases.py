"""Rapor talebi use case'leri (rest.md §2.10, ADR-0014: Asynchronous Request-Reply)."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Any

from crm.modules.reporting_requests.application.ports import ReportFilters, ReportsUnitOfWork
from crm.modules.reporting_requests.domain.model import (
    ReportRequest,
    ReportStatus,
    ReportType,
    check_filter_scope,
    normalize_filters,
    request_hash,
    scope_for,
)
from crm.shared.application.pagination import Page, PageRequest
from crm.shared.application.ports import Clock
from crm.shared.domain.access import Actor
from crm.shared.domain.errors import NotFound, ValidationFailed
from crm.shared.domain.events import DomainEvent

logger = logging.getLogger(__name__)
UowFactory = Callable[[], ReportsUnitOfWork]


class Reports:
    def __init__(self, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    def request(
        self,
        actor: Actor,
        report_type: ReportType,
        raw_filters: dict[str, Any],
        idempotency_key: str | None = None,
    ) -> tuple[ReportRequest, bool]:
        """Talebi `queued` olarak açar ve `ReportRequested` yazar. Aynı kullanıcı + anahtar
        tekrarında mevcut talep döner (created=False)."""
        actor.require("reports.request")
        filters = normalize_filters(report_type, raw_filters)
        digest = request_hash(report_type, filters)
        with self._uow() as uow:
            if idempotency_key:
                existing = uow.reports.by_idempotency_key(actor.user_id, idempotency_key)
                if existing is not None:
                    if existing.request_hash != digest:
                        raise ValidationFailed(
                            "idempotency_key_reused",
                            "Bu Idempotency-Key farklı bir taleple daha önce kullanıldı.",
                        )
                    return existing, False

            def team_of(user_id: uuid.UUID) -> uuid.UUID | None:
                user = uow.users.get(user_id)
                return user.team_id if user else None

            check_filter_scope(actor, filters, team_of)
            requester = uow.users.get(actor.user_id)
            now = self._clock.now()
            request = ReportRequest(
                id=uuid.uuid4(),
                report_type=report_type,
                filters=filters,
                scope=scope_for(actor),
                status=ReportStatus.QUEUED,
                requested_by=actor.user_id,
                team_id=actor.team_id,
                requested_at=now,
                updated_at=now,
                idempotency_key=idempotency_key,
                request_hash=digest if idempotency_key else None,
            )
            uow.reports.add(request)
            uow.events.publish(
                DomainEvent(
                    event_type="ReportRequested",
                    aggregate_type="report_request",
                    aggregate_id=str(request.id),
                    payload={
                        "request_id": request.id,
                        "report_type": str(report_type),
                        "filters": filters,
                        "scope": request.scope,
                        "requested_by": {**requester.event_ref(), "role": str(actor.role)},
                        "requested_at": now,
                    },
                    occurred_at=now,
                )
            )
            uow.commit()
            return request, True

    def list(self, actor: Actor, filters: ReportFilters, page: PageRequest) -> Page[ReportRequest]:
        actor.require("reports.request")
        with self._uow() as uow:
            return uow.reports.list(actor.scope, filters, page)

    def get(self, actor: Actor, request_id: uuid.UUID) -> ReportRequest:
        actor.require("reports.request")
        with self._uow() as uow:
            request = uow.reports.get(request_id, actor.scope)
            if request is None:
                raise NotFound()
            return request


def _when(value: Any) -> datetime | None:
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")) if value else None


def apply_report_result(reports, event_type: str, payload: dict[str, Any]) -> None:
    """crm-consumer: `ReportCompleted`/`ReportFailed` → talebin son durumu. Zaten son durumda
    olan talep değişmez (iş kuralı gereği uygulanamaz → ack, events.md §5.2)."""
    request_id = uuid.UUID(str(payload["request_id"]))
    if event_type == "ReportCompleted":
        values = {
            "status": ReportStatus.COMPLETED,
            "finished_at": _when(payload.get("completed_at")),
            "row_count": payload.get("row_count"),
            "file_name": payload.get("file_name"),
            "file_size": payload.get("file_size"),
        }
    else:
        values = {
            "status": ReportStatus.FAILED,
            "finished_at": _when(payload.get("failed_at")),
            "error_code": payload.get("error_code"),
            "error_message": payload.get("error_message"),
        }
    if not reports.finish(request_id, values):
        logger.info(
            "Rapor talebi zaten son durumda veya yok", extra={"request_id": str(request_id)}
        )
