"""`report_jobs` + servis içi outbox: sonuç ve event aynı transaction'da (ADR-0011)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from sqlalchemy import and_, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from crm_common.json import to_json
from crm_messaging.topology import ROUTING_KEYS
from reporting_service.adapters.outbound.models import outbox, report_jobs
from reporting_service.domain.model import JobStatus, ReportJob, ReportType

_COLUMNS = (
    "id", "request_id", "report_type", "filters", "scope", "status", "attempts", "requested_by",
    "requested_by_name", "requested_by_email", "team_id", "correlation_id", "file_path",
    "file_name", "file_size", "row_count",
)  # fmt: skip


def _job(row) -> ReportJob:
    data = {name: getattr(row, name) for name in _COLUMNS}
    data["report_type"] = ReportType(data["report_type"])
    data["status"] = JobStatus(data["status"])
    return ReportJob(**data)


class SqlJobStore:
    def __init__(self, session: Session) -> None:
        self._s = session

    def enqueue(self, job: ReportJob) -> bool:
        result = self._s.execute(
            pg_insert(report_jobs)
            .values(
                id=job.id, request_id=job.request_id, report_type=str(job.report_type),
                filters=job.filters, scope=job.scope, status=JobStatus.QUEUED,
                requested_by=job.requested_by, requested_by_name=job.requested_by_name,
                requested_by_email=job.requested_by_email, team_id=job.team_id,
                correlation_id=job.correlation_id,
            )
            .on_conflict_do_nothing(index_elements=["request_id"])
        )  # fmt: skip
        return result.rowcount == 1

    def claim(self, now: datetime) -> ReportJob | None:
        candidate = (
            select(report_jobs.c.id)
            .where(report_jobs.c.status == JobStatus.QUEUED)
            .order_by(report_jobs.c.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
            .scalar_subquery()
        )
        row = self._s.execute(
            update(report_jobs)
            .where(report_jobs.c.id == candidate)
            .values(status=JobStatus.RUNNING, attempts=report_jobs.c.attempts + 1,
                    started_at=now, heartbeat_at=now)
            .returning(*report_jobs.c)
        ).first()  # fmt: skip
        return _job(row) if row else None

    def heartbeat(self, job_id: uuid.UUID, now: datetime) -> None:
        self._s.execute(
            update(report_jobs).where(report_jobs.c.id == job_id).values(heartbeat_at=now)
        )

    def _event(self, event_type: str, job: ReportJob, payload: dict[str, Any], now) -> None:
        self._s.execute(insert(outbox).values(
            id=uuid.uuid4(), event_type=event_type, routing_key=ROUTING_KEYS[event_type],
            aggregate_type="report", aggregate_id=str(job.request_id), payload=to_json(payload),
            correlation_id=job.correlation_id, occurred_at=now,
        ))  # fmt: skip

    def _finish(self, job: ReportJob, values: dict[str, Any]) -> bool:
        result = self._s.execute(
            update(report_jobs)
            .where(report_jobs.c.id == job.id, report_jobs.c.status == JobStatus.RUNNING)
            .values(**values)
        )
        return result.rowcount == 1

    def complete(self, job, *, path, name, size, rows, now, event) -> None:
        values = {"status": JobStatus.COMPLETED, "file_path": path, "file_name": name,
                  "file_size": size, "row_count": rows, "finished_at": now}  # fmt: skip
        if self._finish(job, values):
            self._event("ReportCompleted", job, event, now)

    def fail(self, job, *, code, message, now, event) -> None:
        if self._finish(job, {"status": JobStatus.FAILED, "error_code": code,
                              "error_message": message, "finished_at": now}):  # fmt: skip
            self._event("ReportFailed", job, event, now)

    def stale(self, older_than: datetime) -> list[ReportJob]:
        rows = self._s.execute(
            select(report_jobs)
            .where(report_jobs.c.status == JobStatus.RUNNING,
                   report_jobs.c.heartbeat_at < older_than)
            .with_for_update(skip_locked=True)
        )  # fmt: skip
        return [_job(r) for r in rows]

    def requeue(self, job_id: uuid.UUID) -> None:
        self._s.execute(
            update(report_jobs).where(report_jobs.c.id == job_id).values(status=JobStatus.QUEUED)
        )

    def expired(self, older_than: datetime) -> list[ReportJob]:
        rows = self._s.execute(
            select(report_jobs).where(and_(
                report_jobs.c.status == JobStatus.COMPLETED,
                report_jobs.c.file_path.is_not(None),
                report_jobs.c.finished_at < older_than,
            ))
        )  # fmt: skip
        return [_job(r) for r in rows]

    def forget_file(self, job_id: uuid.UUID) -> None:
        self._s.execute(
            update(report_jobs).where(report_jobs.c.id == job_id).values(file_path=None)
        )

    def get(self, request_id: uuid.UUID) -> ReportJob | None:
        row = self._s.execute(
            select(report_jobs).where(report_jobs.c.request_id == request_id)
        ).first()
        return _job(row) if row else None


def job_stores(session_factory: sessionmaker[Session]):
    """`ReportRunner` için: her çağrı ayrı, commit'lenen bir transaction."""

    @contextmanager
    def open_store() -> Iterator[SqlJobStore]:
        with session_factory.begin() as session:
            yield SqlJobStore(session)

    return open_store
