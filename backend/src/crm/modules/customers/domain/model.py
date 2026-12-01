"""Müşteri ve iletişim kişisi (er.md §2.3)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from crm.shared.domain.errors import ValidationFailed


class CustomerType(StrEnum):
    INDIVIDUAL = "individual"
    CORPORATE = "corporate"


@dataclass(eq=False)
class Customer:
    id: uuid.UUID
    type: CustomerType
    display_name: str
    owner_id: uuid.UUID
    team_id: uuid.UUID | None
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime
    first_name: str | None = None
    last_name: str | None = None
    national_id: str | None = None
    company_name: str | None = None
    tax_office: str | None = None
    tax_number: str | None = None
    email: str | None = None
    email_normalized: str | None = None
    phone: str | None = None
    phone_normalized: str | None = None
    address: str | None = None
    city: str | None = None
    source_lead_id: uuid.UUID | None = None
    deleted_at: datetime | None = None
    deleted_by: uuid.UUID | None = None

    def validate(self) -> None:
        """Tipe göre zorunlu alanlar; görünen ad bunlardan türetilir."""
        self.type = CustomerType(self.type)
        if self.type is CustomerType.INDIVIDUAL:
            if not (self.first_name and self.last_name):
                raise ValidationFailed(
                    "validation_error", "Bireysel müşteride ad ve soyad zorunlu."
                )
            self.display_name = f"{self.first_name.strip()} {self.last_name.strip()}"
        else:
            if not (self.company_name and self.tax_office and self.tax_number):
                raise ValidationFailed(
                    "validation_error",
                    "Kurumsal müşteride unvan, vergi dairesi ve vergi no zorunlu.",
                )
            self.display_name = self.company_name.strip()
        if self.national_id is not None and (
            len(self.national_id) != 11 or not self.national_id.isdigit()
        ):
            raise ValidationFailed("validation_error", "TC kimlik no 11 haneli olmalı.")

    def audit_view(self) -> dict[str, Any]:
        return {
            "type": str(self.type),
            "display_name": self.display_name,
            "company_name": self.company_name,
            "tax_office": self.tax_office,
            "tax_number": self.tax_number,
            "national_id": "***" if self.national_id else None,  # TCKN maskelenir
            "email": self.email,
            "phone": self.phone,
            "address": self.address,
            "city": self.city,
            "owner_id": self.owner_id,
            "team_id": self.team_id,
            "deleted_at": self.deleted_at,
        }


@dataclass(eq=False)
class Contact:
    id: uuid.UUID
    customer_id: uuid.UUID
    full_name: str
    is_primary: bool
    created_at: datetime
    updated_at: datetime
    title: str | None = None
    email: str | None = None
    email_normalized: str | None = None
    phone: str | None = None
    phone_normalized: str | None = None
    deleted_at: datetime | None = None
    deleted_by: uuid.UUID | None = None
