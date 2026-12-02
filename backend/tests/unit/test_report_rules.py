"""Rapor talebi kuralları: filtre doğrulama ve kapsam (rest.md §2.10)."""

from __future__ import annotations

import uuid

import pytest

from crm.modules.reporting_requests.domain.model import (
    ReportType,
    check_filter_scope,
    normalize_filters,
    request_hash,
    scope_for,
)
from crm.shared.domain.access import Actor, Role
from crm.shared.domain.errors import ValidationFailed

TEAM, OTHER_TEAM = uuid.uuid4(), uuid.uuid4()
REP = Actor(uuid.uuid4(), Role.SALES_REP, TEAM)
MANAGER = Actor(uuid.uuid4(), Role.MANAGER, TEAM)
ADMIN = Actor(uuid.uuid4(), Role.ADMIN, None)
RANGE = {"date_from": "2026-11-01", "date_to": "2026-11-30"}


def _code(exc_info) -> str:
    return exc_info.value.code


def test_normalizes_and_defaults_status():
    owner = uuid.uuid4()
    filters = normalize_filters(ReportType.SALES, {**RANGE, "owner_ids": [str(owner), str(owner)]})
    assert filters == {**RANGE, "owner_ids": [str(owner)], "status": "completed"}
    assert "status" not in normalize_filters(ReportType.REP_PERFORMANCE, RANGE)


@pytest.mark.parametrize(
    ("report_type", "raw"),
    [
        (ReportType.SALES, {"date_from": "2026-11-01"}),
        (ReportType.SALES, {"date_from": "2026-12-01", "date_to": "2026-11-01"}),
        (ReportType.SALES, {"date_from": "2025-01-01", "date_to": "2026-01-02"}),
        (ReportType.SALES, {**RANGE, "status": "open"}),
        (ReportType.SALES, {**RANGE, "customer_id": "abc"}),
        (ReportType.REP_PERFORMANCE, {**RANGE, "product_id": str(uuid.uuid4())}),
        (ReportType.SALES, {**RANGE, "owner_ids": "x"}),
    ],
)
def test_invalid_filters(report_type, raw):
    with pytest.raises(ValidationFailed) as exc:
        normalize_filters(report_type, raw)
    assert _code(exc) == "validation_error"


def test_366_day_range_is_allowed():
    assert normalize_filters(ReportType.SALES, {"date_from": "2026-01-01", "date_to": "2026-12-31"})


def test_rep_scope():
    check_filter_scope(REP, {**RANGE, "owner_ids": [str(REP.user_id)]}, lambda _: None)
    for filters in ({"owner_ids": [str(uuid.uuid4())]}, {"team_id": str(OTHER_TEAM)}):
        with pytest.raises(ValidationFailed) as exc:
            check_filter_scope(REP, {**RANGE, **filters}, lambda _: None)
        assert _code(exc) == "filter_out_of_scope"


def test_manager_scope_checks_team_membership():
    member, outsider = uuid.uuid4(), uuid.uuid4()
    teams = {member: TEAM, outsider: OTHER_TEAM}
    check_filter_scope(MANAGER, {**RANGE, "owner_ids": [str(member)], "team_id": str(TEAM)},
                       teams.get)  # fmt: skip
    for filters in ({"owner_ids": [str(outsider)]}, {"team_id": str(OTHER_TEAM)}):
        with pytest.raises(ValidationFailed):
            check_filter_scope(MANAGER, {**RANGE, **filters}, teams.get)
    check_filter_scope(ADMIN, {**RANGE, "team_id": str(OTHER_TEAM)}, teams.get)


def test_scope_payload_and_hash():
    assert scope_for(ADMIN) == {"type": "all"}
    assert scope_for(MANAGER) == {"type": "team", "team_id": str(TEAM)}
    assert scope_for(REP) == {"type": "owner", "owner_id": str(REP.user_id)}
    assert request_hash(ReportType.SALES, RANGE) == request_hash(ReportType.SALES, dict(RANGE))
    assert request_hash(ReportType.SALES, RANGE) != request_hash(ReportType.REP_PERFORMANCE, RANGE)
