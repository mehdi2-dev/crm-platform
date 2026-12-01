"""Lead aggregate'i ve durum makinesi (is-kurallari §1, ADR-0006)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from crm.shared.domain.errors import Conflict, ValidationFailed


class LeadStatus(StrEnum):
    NEW = "new"
    CONTACTED = "contacted"
    QUALIFIED = "qualified"
    UNQUALIFIED = "unqualified"
    CONVERTED = "converted"


class LeadSource(StrEnum):
    WEBSITE = "website"
    REFERRAL = "referral"
    PHONE = "phone"
    EVENT = "event"
    SOCIAL = "social"
    OTHER = "other"


OPEN_STATUSES = frozenset({LeadStatus.NEW, LeadStatus.CONTACTED, LeadStatus.QUALIFIED})

# Kullanıcının `POST /leads/{id}/status` ile yapabileceği geçişler. `converted` yalnızca
# dönüştürme use case'iyle girilir; `unqualified → contacted` ayrıca `leads.reopen` ister.
_TRANSITIONS: dict[LeadStatus, frozenset[LeadStatus]] = {
    LeadStatus.NEW: frozenset({LeadStatus.CONTACTED, LeadStatus.UNQUALIFIED}),
    LeadStatus.CONTACTED: frozenset({LeadStatus.QUALIFIED, LeadStatus.UNQUALIFIED}),
    LeadStatus.QUALIFIED: frozenset({LeadStatus.UNQUALIFIED}),
    LeadStatus.UNQUALIFIED: frozenset({LeadStatus.CONTACTED}),
    LeadStatus.CONVERTED: frozenset(),
}


def invalid_transition(message: str = "Bu durum geçişine izin verilmiyor.") -> Conflict:
    return Conflict("invalid_state_transition", message)


@dataclass(frozen=True, slots=True)
class StatusChange:
    from_status: LeadStatus | None
    to_status: LeadStatus
    reason: str | None


@dataclass(eq=False)
class Lead:
    id: uuid.UUID
    contact_name: str
    source: LeadSource
    status: LeadStatus
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime
    company_name: str | None = None
    email: str | None = None
    email_normalized: str | None = None
    phone: str | None = None
    phone_normalized: str | None = None
    tax_number: str | None = None
    unqualified_reason: str | None = None
    duplicate_override_reason: str | None = None
    owner_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    converted_customer_id: uuid.UUID | None = None
    converted_at: datetime | None = None
    deleted_at: datetime | None = None
    deleted_by: uuid.UUID | None = None

    @property
    def pending_changes(self) -> list[StatusChange]:
        """Kaydedilmeyi bekleyen durum değişiklikleri (geçmiş tablosu için, kalıcı değil).
        DB'den yüklenen nesnede __init__ çalışmadığı için tembel oluşturulur."""
        return self.__dict__.setdefault("_pending_changes", [])

    @property
    def is_open(self) -> bool:
        return self.status in OPEN_STATUSES

    def ensure_editable(self) -> None:
        if self.status is LeadStatus.CONVERTED:
            raise Conflict("resource_not_editable", "Dönüştürülmüş lead değiştirilemez.")

    def check_contact(self) -> None:
        if not self.contact_name or not self.contact_name.strip():
            raise ValidationFailed("validation_error", "İletişim kişisi adı zorunlu.")
        if self.email_normalized is None and self.phone_normalized is None:
            raise ValidationFailed("validation_error", "E-posta veya telefon zorunlu.")

    def change_status(self, target: LeadStatus, reason: str | None, now: datetime) -> None:
        if target not in _TRANSITIONS[self.status]:
            raise invalid_transition(f"{self.status} → {target} geçişine izin verilmiyor.")
        if self.owner_id is None:
            raise invalid_transition("Havuzdaki lead'in durumu değişmeden önce atanmalı.")
        if target is LeadStatus.UNQUALIFIED:
            if not reason or not reason.strip():
                raise ValidationFailed(
                    "reason_required", "Niteliksiz işaretleme için gerekçe zorunlu."
                )
            self.unqualified_reason = reason.strip()
        elif self.status is LeadStatus.UNQUALIFIED:
            self.unqualified_reason = None
        self._record(target, reason, now)

    def assign(self, owner_id: uuid.UUID, team_id: uuid.UUID | None, now: datetime) -> None:
        if not self.is_open:
            raise invalid_transition("Yalnızca açık lead'ler atanabilir.")
        self.owner_id = owner_id
        self.team_id = team_id
        self.updated_at = now

    def check_convertible(self) -> None:
        if self.status is not LeadStatus.QUALIFIED:
            raise invalid_transition("Yalnızca nitelikli (qualified) lead dönüştürülebilir.")
        if self.owner_id is None:
            raise invalid_transition("Dönüştürmeden önce lead atanmalı.")

    def convert(self, customer_id: uuid.UUID, now: datetime) -> None:
        self.check_convertible()
        self.converted_customer_id = customer_id
        self.converted_at = now
        self._record(LeadStatus.CONVERTED, None, now)

    def delete(self, actor_id: uuid.UUID, now: datetime) -> None:
        if self.status is LeadStatus.CONVERTED:
            raise Conflict("resource_in_use", "Dönüştürülmüş lead silinemez.")
        self.deleted_at = now
        self.deleted_by = actor_id

    def record_creation(self) -> None:
        self.pending_changes.append(StatusChange(None, self.status, None))

    def _record(self, target: LeadStatus, reason: str | None, now: datetime) -> None:
        self.pending_changes.append(StatusChange(self.status, target, reason))
        self.status = target
        self.updated_at = now

    def audit_view(self) -> dict[str, Any]:
        return {
            "contact_name": self.contact_name,
            "company_name": self.company_name,
            "email": self.email,
            "phone": self.phone,
            "tax_number": self.tax_number,
            "source": str(self.source),
            "status": str(self.status),
            "owner_id": self.owner_id,
            "team_id": self.team_id,
            "unqualified_reason": self.unqualified_reason,
            "duplicate_override_reason": self.duplicate_override_reason,
            "converted_customer_id": self.converted_customer_id,
            "deleted_at": self.deleted_at,
        }
