"""Raporlama use case'leri: projeksiyon, iş kuyruğu ve rapor üretimi (ADR-0014)."""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from datetime import datetime, timedelta
from typing import Any, Protocol

from reporting_service.domain.model import (
    GENERIC_FAILURE,
    MAX_ATTEMPTS,
    RETENTION_DAYS,
    STALE_AFTER,
    JobStatus,
    ReportJob,
    ReportType,
    Scope,
    Viewer,
    file_name,
    file_path,
)

logger = logging.getLogger(__name__)
PROJECTED_EVENTS = {"QuoteCreated", "QuoteRevised", "SaleCompleted", "SaleCancelled"}


class Projections(Protocol):
    def upsert_quote(self, payload: dict[str, Any]) -> None: ...
    def upsert_sale(self, payload: dict[str, Any]) -> None: ...
    def cancel_sale(self, payload: dict[str, Any]) -> None: ...


class JobStore(Protocol):
    def enqueue(self, job: ReportJob) -> bool: ...
    def claim(self, now: datetime) -> ReportJob | None: ...
    def heartbeat(self, job_id: uuid.UUID, now: datetime) -> None: ...
    def complete(self, job: ReportJob, *, path: str, name: str, size: int, rows: int,
                 now: datetime, event: dict[str, Any]) -> None: ...  # fmt: skip
    def fail(self, job: ReportJob, *, code: str, message: str, now: datetime,
             event: dict[str, Any]) -> None: ...  # fmt: skip
    def stale(self, older_than: datetime) -> list[ReportJob]: ...
    def requeue(self, job_id: uuid.UUID) -> None: ...
    def expired(self, older_than: datetime) -> list[ReportJob]: ...
    def forget_file(self, job_id: uuid.UUID) -> None: ...
    def get(self, request_id: uuid.UUID) -> ReportJob | None: ...


class ReportGenerator(Protocol):
    def generate(self, job: ReportJob, target: str, progress: Callable[[], None]) -> int:
        """Excel'i `target` yoluna akış halinde yazar; veri satırı sayısını döner."""
        ...


class FileStorage(Protocol):
    def atomic(self, path: str) -> AbstractContextManager[str]:
        """Geçici bir yol verir; blok başarıyla biterse dosya `path`'e taşınır."""
        ...

    def size(self, path: str) -> int: ...
    def open(self, path: str) -> Iterator[bytes]: ...
    def delete(self, path: str) -> None: ...


class Clock(Protocol):
    def now(self) -> datetime: ...


Stores = Callable[[], AbstractContextManager[JobStore]]


class ReportNotFound(Exception):
    """Dosya yok, süresi dolmuş, hazır değil veya kapsam dışı (ayırt edilmez)."""


def project_event(store: Projections, event_type: str, payload: dict[str, Any]) -> None:
    """Event sırası önemsizdir; adaptör upsert'leri monoton yazar (events.md §6)."""
    if event_type in ("QuoteCreated", "QuoteRevised"):
        store.upsert_quote(payload)
    elif event_type == "SaleCompleted":
        store.upsert_sale(payload)
    elif event_type == "SaleCancelled":
        store.cancel_sale(payload)
    else:
        raise ValueError(f"Projeksiyon için bilinmeyen event: {event_type}")


def job_from_request(payload: dict[str, Any], correlation_id: str | None) -> ReportJob:
    Scope.from_dict(payload["scope"])  # geçersiz kapsam kalıcı hatadır
    requester = payload["requested_by"]
    return ReportJob(
        id=uuid.uuid4(),
        request_id=uuid.UUID(str(payload["request_id"])),
        report_type=ReportType(payload["report_type"]),
        filters=dict(payload["filters"]),
        scope=dict(payload["scope"]),
        status=JobStatus.QUEUED,
        attempts=0,
        requested_by=uuid.UUID(str(requester["user_id"])),
        requested_by_name=requester.get("full_name") or "",
        requested_by_email=requester.get("email") or "",
        team_id=uuid.UUID(str(requester["team_id"])) if requester.get("team_id") else None,
        correlation_id=correlation_id,
    )


def completed_event(job: ReportJob, name: str, size: int, rows: int, now: datetime) -> dict:
    return {
        "request_id": str(job.request_id), "report_type": str(job.report_type),
        "requested_by": job.requester_ref, "completed_at": now,
        "row_count": rows, "file_name": name, "file_size": size,
        "download_path": f"/files/reports/{job.request_id}",
    }  # fmt: skip


def failed_event(job: ReportJob, code: str, message: str, now: datetime) -> dict:
    return {
        "request_id": str(job.request_id), "report_type": str(job.report_type),
        "requested_by": job.requester_ref, "failed_at": now,
        "error_code": code, "error_message": message,
    }  # fmt: skip


class ReportRunner:
    """reporting-worker: işi `SKIP LOCKED` ile alır, Excel'i üretir, sonucu ve event'i aynı
    transaction'da yazar. Uzun iş consumer dışında yapılır (ADR-0014)."""

    def __init__(self, stores: Stores, generator: ReportGenerator, storage: FileStorage,
                 clock: Clock, heartbeat_every: float = 10.0) -> None:  # fmt: skip
        self._stores = stores
        self._generator = generator
        self._storage = storage
        self._clock = clock
        self._heartbeat_every = heartbeat_every

    def run_once(self) -> bool:
        """Bir iş işler; iş yoksa False."""
        with self._stores() as store:
            job = store.claim(self._clock.now())
        if job is None:
            return False
        last = time.monotonic()

        def progress() -> None:
            nonlocal last
            if time.monotonic() - last >= self._heartbeat_every:
                last = time.monotonic()
                with self._stores() as store:
                    store.heartbeat(job.id, self._clock.now())

        path, name = file_path(job), file_name(job)
        try:
            with self._storage.atomic(path) as target:
                rows = self._generator.generate(job, target, progress)
            size = self._storage.size(path)
        except Exception:
            logger.exception("Rapor üretilemedi", extra={"request_id": str(job.request_id)})
            now = self._clock.now()
            with self._stores() as store:
                self._fail(store, job, now)
            return True
        now = self._clock.now()
        with self._stores() as store:
            store.complete(job, path=path, name=name, size=size, rows=rows, now=now,
                           event=completed_event(job, name, size, rows, now))  # fmt: skip
        logger.info("Rapor üretildi", extra={"request_id": str(job.request_id), "rows": rows})
        return True

    def recover_stale(self) -> int:
        """Çöken worker'da `running` kalan işler: 3 denemeye kadar kuyruğa geri, sonra failed."""
        now = self._clock.now()
        with self._stores() as store:
            jobs = store.stale(now - STALE_AFTER)
            for job in jobs:
                if job.attempts < MAX_ATTEMPTS:
                    store.requeue(job.id)
                else:
                    self._fail(store, job, now)
        return len(jobs)

    @staticmethod
    def _fail(store: JobStore, job: ReportJob, now: datetime) -> None:
        code = "generation_failed"
        event = failed_event(job, code, GENERIC_FAILURE, now)
        store.fail(job, code=code, message=GENERIC_FAILURE, now=now, event=event)

    def purge_expired(self) -> int:
        """30 günü dolan dosyalar silinir; indirme 404 `report_not_found` döner."""
        with self._stores() as store:
            jobs = store.expired(self._clock.now() - timedelta(days=RETENTION_DAYS))
            for job in jobs:
                if job.file_path:
                    self._storage.delete(job.file_path)
                store.forget_file(job.id)
        return len(jobs)


def open_report(
    store: JobStore, storage: FileStorage, viewer: Viewer, request_id: uuid.UUID
) -> tuple[ReportJob, Iterator[bytes]]:
    job = store.get(request_id)
    if (
        job is None
        or job.status is not JobStatus.COMPLETED
        or not job.file_path
        or not viewer.can_download(job.requested_by, job.team_id)
    ):
        raise ReportNotFound()
    try:
        return job, storage.open(job.file_path)
    except FileNotFoundError as exc:
        raise ReportNotFound() from exc
