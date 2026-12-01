"""Modüllerin kullanıcı bilgisine eriştiği port (identity facade'ı ile bağlanır)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Protocol

from crm.shared.domain.access import Actor, Role
from crm.shared.domain.errors import ValidationFailed


@dataclass(frozen=True, slots=True)
class UserRef:
    user_id: uuid.UUID
    full_name: str
    email: str
    role: Role
    team_id: uuid.UUID | None
    is_active: bool

    def event_ref(self) -> dict:
        return {
            "user_id": self.user_id,
            "full_name": self.full_name,
            "email": self.email,
            "team_id": self.team_id,
        }


class UserDirectory(Protocol):
    def get(self, user_id: uuid.UUID) -> UserRef | None: ...


def check_assignee(actor: Actor, assignee: UserRef | None) -> UserRef:
    """Kayıt sahibi olabilecek kişi: aktif temsilci veya yönetici; yönetici yalnızca kendi
    ekibine atar (rest.md §1.5 `invalid_assignee`)."""
    if (
        assignee is None
        or not assignee.is_active
        or assignee.role not in (Role.SALES_REP, Role.MANAGER)
        or (actor.role is Role.MANAGER and assignee.team_id != actor.team_id)
    ):
        raise ValidationFailed(
            "invalid_assignee", "Atanan kişi aktif olmalı, uygun rolde ve ekibinizde olmalı."
        )
    return assignee


class DuplicateLookup(Protocol):
    """Açık lead'ler ve müşteriler arasında e-posta/vergi no/telefon eşleşmesi arar."""

    def find(
        self,
        *,
        email: str | None,
        phone: str | None,
        tax_number: str | None,
        viewer: Actor,
        exclude_lead_id: uuid.UUID | None = None,
        exclude_customer_id: uuid.UUID | None = None,
    ) -> list: ...


class OpenWorkTransfer(Protocol):
    """tasks modülü: açık görevleri yeni sahibe aktarır, dönüştürmede müşteriye bağlar."""

    def transfer(
        self,
        *,
        lead_id: uuid.UUID | None = None,
        customer_id: uuid.UUID | None = None,
        new_owner_id: uuid.UUID,
        new_team_id: uuid.UUID | None,
    ) -> int: ...

    def relink_to_customer(self, lead_id: uuid.UUID, customer_id: uuid.UUID) -> None: ...
