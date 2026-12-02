"""Raporlama kuralları ve iş yaşam döngüsü (ADR-0014)."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from reporting_service.application.use_cases import (
    ReportNotFound,
    ReportRunner,
    job_from_request,
    open_report,
)
from reporting_service.domain.model import (
    GENERIC_FAILURE,
    JobStatus,
    RepPerformance,
    Scope,
    Viewer,
    day_range,
    file_name,
    percentage,
)

TEAM = uuid.uuid4()
NOW = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)


def test_istanbul_day_range():
    start, end = day_range({"date_from": "2026-11-01", "date_to": "2026-11-30"})
    assert start == datetime(2026, 10, 31, 21, 0, tzinfo=UTC)
    assert end == datetime(2026, 11, 30, 21, 0, tzinfo=UTC)


def test_scope_and_viewer():
    owner = uuid.uuid4()
    assert Scope.from_dict({"type": "owner", "owner_id": str(owner)}) == Scope("owner", owner)
    assert Scope.from_dict({"type": "team", "team_id": None}).team_id is None
    with pytest.raises(ValueError):
        Scope.from_dict({"type": "everyone"})
    assert Viewer(owner, "sales_rep", TEAM).can_download(owner, TEAM)
    assert not Viewer(uuid.uuid4(), "sales_rep", TEAM).can_download(owner, TEAM)
    assert Viewer(uuid.uuid4(), "manager", TEAM).can_download(owner, TEAM)
    assert not Viewer(uuid.uuid4(), "manager", uuid.uuid4()).can_download(owner, TEAM)
    assert Viewer(uuid.uuid4(), "admin", None).can_download(owner, TEAM)


def test_performance_metrics_are_weighted():
    perf = RepPerformance(uuid.uuid4(), "Ayşe", None, 2, Decimal("180000"), Decimal("20000"),
                          Decimal("200000"), 3, 1)  # fmt: skip
    assert perf.average_discount_rate == Decimal("10.00")
    assert perf.conversion_rate == Decimal("33.33")
    assert percentage(0, 0) == Decimal("0.00")


class FakeStore:
    def __init__(self, jobs):
        self.jobs = {j.id: j for j in jobs}
        self.calls: list[tuple] = []

    def claim(self, now):
        for job in self.jobs.values():
            if job.status is JobStatus.QUEUED:
                from dataclasses import replace

                claimed = replace(job, status=JobStatus.RUNNING, attempts=job.attempts + 1)
                self.jobs[job.id] = claimed
                return claimed
        return None

    def heartbeat(self, job_id, now):
        self.calls.append(("heartbeat", job_id))

    def complete(self, job, **kw):
        self.calls.append(("complete", kw))

    def fail(self, job, **kw):
        self.calls.append(("fail", kw))

    def stale(self, older_than):
        return [j for j in self.jobs.values() if j.status is JobStatus.RUNNING]

    def requeue(self, job_id):
        self.calls.append(("requeue", job_id))

    def expired(self, older_than):
        return [j for j in self.jobs.values() if j.file_path]

    def forget_file(self, job_id):
        self.calls.append(("forget", job_id))

    def get(self, request_id):
        return next((j for j in self.jobs.values() if j.request_id == request_id), None)


class FakeStorage:
    def __init__(self):
        self.files: dict[str, bytes] = {}

    @contextmanager
    def atomic(self, path):
        yield path
        self.files[path] = b"xlsx"

    def size(self, path):
        return len(self.files[path])

    def open(self, path):
        if path not in self.files:
            raise FileNotFoundError(path)
        return iter([self.files[path]])

    def delete(self, path):
        self.files.pop(path, None)


class Clock:
    def now(self):
        return NOW


def _runner(store, generator, storage=None):
    @contextmanager
    def stores():
        yield store

    return ReportRunner(stores, generator, storage or FakeStorage(), Clock())


def _job(events, **overrides):
    from dataclasses import replace

    payload = events.request("sales", {"date_from": "2026-11-01", "date_to": "2026-11-30"},
                             {"type": "all"}, uuid.uuid4(), TEAM)  # fmt: skip
    return replace(job_from_request(payload, "corr-1"), **overrides)


def test_successful_job_publishes_completed_event(events):
    job = _job(events)
    store = FakeStore([job])

    class Generator:
        def generate(self, job, target, progress):
            progress()
            return 42

    assert _runner(store, Generator()).run_once() is True
    kind, kw = store.calls[-1]
    assert kind == "complete" and kw["rows"] == 42 and kw["name"] == file_name(job)
    assert kw["event"]["download_path"] == f"/files/reports/{job.request_id}"
    assert kw["event"]["requested_by"]["full_name"] == "Can Demir"
    assert _runner(store, Generator()).run_once() is False


def test_generator_error_publishes_generic_failure(events):
    store = FakeStore([_job(events)])

    class Broken:
        def generate(self, job, target, progress):
            raise RuntimeError("db password=secret")

    _runner(store, Broken()).run_once()
    kind, kw = store.calls[-1]
    assert kind == "fail" and kw["message"] == GENERIC_FAILURE
    assert "secret" not in str(kw["event"])


def test_stale_jobs_retry_three_times_then_fail(events):
    retry = _job(events, status=JobStatus.RUNNING, attempts=2)
    give_up = _job(events, status=JobStatus.RUNNING, attempts=3)
    store = FakeStore([retry, give_up])
    assert _runner(store, None).recover_stale() == 2
    assert ("requeue", retry.id) in store.calls
    assert any(kind == "fail" for kind, _ in store.calls)


def test_expired_files_are_deleted_and_download_is_404(events):
    storage = FakeStorage()
    storage.files["a.xlsx"] = b"x"
    job = _job(events, status=JobStatus.COMPLETED, file_path="a.xlsx")
    store = FakeStore([job])
    viewer = Viewer(job.requested_by, "sales_rep", TEAM)
    assert open_report(store, storage, viewer, job.request_id)[0] == job
    _runner(store, None, storage).purge_expired()
    assert "a.xlsx" not in storage.files and ("forget", job.id) in store.calls
    with pytest.raises(ReportNotFound):
        open_report(store, storage, viewer, job.request_id)
    with pytest.raises(ReportNotFound):
        open_report(store, storage, viewer, uuid.uuid4())


def test_invalid_scope_is_rejected(events):
    payload = events.request("sales", {}, {"type": "bogus"}, uuid.uuid4(), None)
    with pytest.raises(ValueError):
        job_from_request(payload, None)
