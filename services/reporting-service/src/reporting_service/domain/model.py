"""Raporlama alan kuralları (ADR-0014, rest.md §2.10).

Yetki kararı CRM'de verilir; burada yalnızca talepteki `scope` sorguya uygulanır ve dosya,
talep edenin sahip/ekip snapshot'ına göre indirilir.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Any
from zoneinfo import ZoneInfo

ISTANBUL = ZoneInfo("Europe/Istanbul")
MAX_ATTEMPTS = 3
RETENTION_DAYS = 30
STALE_AFTER = timedelta(minutes=2)
GENERIC_FAILURE = "Rapor üretilemedi, lütfen tekrar deneyin."


class ReportType(StrEnum):
    SALES = "sales"
    REP_PERFORMANCE = "rep_performance"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class Scope:
    kind: str  # all | team | owner
    owner_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Scope:
        kind = data.get("type")
        if kind == "all":
            return cls("all")
        if kind == "team":
            team = data.get("team_id")
            return cls("team", team_id=uuid.UUID(str(team)) if team else None)
        if kind == "owner":
            return cls("owner", owner_id=uuid.UUID(str(data["owner_id"])))
        raise ValueError(f"Bilinmeyen kapsam: {kind!r}")


@dataclass(frozen=True, slots=True)
class Viewer:
    user_id: uuid.UUID
    role: str
    team_id: uuid.UUID | None

    def can_download(self, requested_by: uuid.UUID, team_id: uuid.UUID | None) -> bool:
        """is-kurallari §9: admin hepsi, yönetici kendi ekibi, temsilci yalnızca kendisi."""
        if self.role == "admin":
            return True
        if self.role == "manager":
            return self.team_id is not None and team_id == self.team_id
        return requested_by == self.user_id


@dataclass(frozen=True, slots=True)
class ReportJob:
    id: uuid.UUID
    request_id: uuid.UUID
    report_type: ReportType
    filters: dict[str, Any]
    scope: dict[str, Any]
    status: JobStatus
    attempts: int
    requested_by: uuid.UUID
    requested_by_name: str
    requested_by_email: str
    team_id: uuid.UUID | None
    correlation_id: str | None = None
    file_path: str | None = None
    file_name: str | None = None
    file_size: int | None = None
    row_count: int | None = None

    @property
    def requester_ref(self) -> dict[str, Any]:
        return {
            "user_id": str(self.requested_by),
            "full_name": self.requested_by_name,
            "email": self.requested_by_email,
            "team_id": str(self.team_id) if self.team_id else None,
        }


def day_range(filters: dict[str, Any]) -> tuple[datetime, datetime]:
    """`date_from`/`date_to` İstanbul günü olarak yorumlanır (rest.md §1): [başlangıç, bitiş)."""
    start = date.fromisoformat(filters["date_from"])
    end = date.fromisoformat(filters["date_to"]) + timedelta(days=1)
    return (
        datetime.combine(start, time(), ISTANBUL).astimezone(UTC),
        datetime.combine(end, time(), ISTANBUL).astimezone(UTC),
    )


def file_name(job: ReportJob) -> str:
    prefix = "satis-raporu" if job.report_type is ReportType.SALES else "temsilci-performansi"
    return f"{prefix}-{job.filters['date_from']}_{job.filters['date_to']}.xlsx"


def file_path(job: ReportJob) -> str:
    return f"{job.request_id}.xlsx"


def percentage(numerator: Decimal | int, denominator: Decimal | int) -> Decimal:
    """İki ondalıklı yüzde; payda 0 ise 0 (ör. hiç teklifi olmayan temsilci)."""
    if not denominator:
        return Decimal("0.00")
    value = Decimal(numerator) * 100 / Decimal(denominator)
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True, slots=True)
class RepPerformance:
    """Temsilci başına metrikler (ADR-0014). İptal edilen satış ne satış adedine ne cirosuna
    ne de dönüşüme sayılır; ortalama indirim Σ indirim / Σ brüt (ağırlıklı)."""

    owner_id: uuid.UUID
    owner_name: str
    team_name: str | None
    sales_count: int
    net_revenue: Decimal
    discount_total: Decimal
    gross_total: Decimal
    quotes_created: int
    quotes_converted: int

    @property
    def average_discount_rate(self) -> Decimal:
        return percentage(self.discount_total, self.gross_total)

    @property
    def conversion_rate(self) -> Decimal:
        return percentage(self.quotes_converted, self.quotes_created)
