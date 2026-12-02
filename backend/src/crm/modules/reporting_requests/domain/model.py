"""Rapor talebi: filtre doğrulama ve kapsam kuralı (rest.md §2.10, ADR-0014).

Yetki kararı burada verilir; Reporting Service talepteki `scope`'u yalnızca uygular.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from crm.shared.domain.access import Actor, Role
from crm.shared.domain.errors import ValidationFailed

MAX_RANGE_DAYS = 366


class ReportType(StrEnum):
    SALES = "sales"
    REP_PERFORMANCE = "rep_performance"


class ReportStatus(StrEnum):
    QUEUED = "queued"
    COMPLETED = "completed"
    FAILED = "failed"


_ALLOWED_FILTERS = {
    ReportType.SALES: {"date_from", "date_to", "owner_ids", "team_id", "customer_id",
                       "product_id", "category_id", "status"},
    ReportType.REP_PERFORMANCE: {"date_from", "date_to", "owner_ids", "team_id"},
}  # fmt: skip
_SALE_STATUSES = {"completed", "cancelled", "all"}


@dataclass
class ReportRequest:
    id: uuid.UUID
    report_type: ReportType
    filters: dict[str, Any]
    scope: dict[str, Any]
    status: ReportStatus
    requested_by: uuid.UUID
    team_id: uuid.UUID | None
    requested_at: datetime
    updated_at: datetime
    idempotency_key: str | None = None
    request_hash: str | None = None
    finished_at: datetime | None = None
    row_count: int | None = None
    file_name: str | None = None
    file_size: int | None = None
    error_code: str | None = None
    error_message: str | None = None

    @property
    def download_url(self) -> str | None:
        return f"/files/reports/{self.id}" if self.status is ReportStatus.COMPLETED else None


def _invalid(message: str) -> ValidationFailed:
    return ValidationFailed("validation_error", message)


def _date(value: Any, name: str) -> date:
    if not value:
        raise _invalid(f"`{name}` zorunludur (YYYY-MM-DD).")
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise _invalid(f"`{name}` geçerli bir tarih değil (YYYY-MM-DD).") from exc


def _uuid(value: Any, name: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except ValueError as exc:
        raise _invalid(f"`{name}` geçerli bir kimlik değil.") from exc


def normalize_filters(report_type: ReportType, raw: dict[str, Any]) -> dict[str, Any]:
    """Bilinmeyen alanları reddeder, tarih aralığını (≤ 366 gün) ve kimlikleri doğrular.
    Sonuç JSON'a hazırdır (tarihler ve kimlikler string)."""
    unknown = set(raw) - _ALLOWED_FILTERS[report_type]
    if unknown:
        raise _invalid(f"Bu rapor türünde geçersiz filtre: {', '.join(sorted(unknown))}.")
    date_from, date_to = (
        _date(raw.get("date_from"), "date_from"),
        _date(raw.get("date_to"), "date_to"),
    )
    if date_from > date_to:
        raise _invalid("`date_from`, `date_to`'dan sonra olamaz.")
    if (date_to - date_from).days >= MAX_RANGE_DAYS:
        raise _invalid(f"Tarih aralığı en fazla {MAX_RANGE_DAYS} gün olabilir.")
    result: dict[str, Any] = {"date_from": date_from.isoformat(), "date_to": date_to.isoformat()}
    owner_ids = raw.get("owner_ids") or []
    if not isinstance(owner_ids, list):
        raise _invalid("`owner_ids` bir liste olmalı.")
    if owner_ids:
        result["owner_ids"] = sorted({str(_uuid(v, "owner_ids")) for v in owner_ids})
    for name in ("team_id", "customer_id", "product_id", "category_id"):
        if raw.get(name):
            result[name] = str(_uuid(raw[name], name))
    if report_type is ReportType.SALES:
        status = raw.get("status") or "completed"
        if status not in _SALE_STATUSES:
            raise _invalid("`status` completed, cancelled veya all olmalı.")
        result["status"] = status
    return result


def _out_of_scope() -> ValidationFailed:
    return ValidationFailed("filter_out_of_scope", "Rapor filtresi yetki kapsamınızın dışında.")


def check_filter_scope(
    actor: Actor, filters: dict[str, Any], team_of: Callable[[uuid.UUID], uuid.UUID | None]
) -> None:
    """Temsilci yalnızca kendi verisini, yönetici yalnızca kendi ekibini isteyebilir; aksi
    422 (rapor sessizce eksik üretilmemeli, rest.md §1.3)."""
    if actor.role is Role.ADMIN:
        return
    owner_ids = [uuid.UUID(v) for v in filters.get("owner_ids", [])]
    team_id = uuid.UUID(filters["team_id"]) if "team_id" in filters else None
    if actor.role is Role.SALES_REP:
        if any(o != actor.user_id for o in owner_ids) or (team_id and team_id != actor.team_id):
            raise _out_of_scope()
        return
    if actor.team_id is None or (team_id and team_id != actor.team_id):
        raise _out_of_scope()
    if any(team_of(o) != actor.team_id for o in owner_ids):
        raise _out_of_scope()


def scope_for(actor: Actor) -> dict[str, Any]:
    """Event'e ve talebe eklenen kapsam; Reporting sorguya ayrıca uygular."""
    if actor.role is Role.ADMIN:
        return {"type": "all"}
    if actor.role is Role.MANAGER:
        return {"type": "team", "team_id": str(actor.team_id) if actor.team_id else None}
    return {"type": "owner", "owner_id": str(actor.user_id)}


def request_hash(report_type: ReportType, filters: dict[str, Any]) -> str:
    canonical = json.dumps({"report_type": str(report_type), "filters": filters}, sort_keys=True)
    return hashlib.sha256(canonical.encode()).hexdigest()
