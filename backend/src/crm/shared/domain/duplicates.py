"""Mükerrer lead kuralı (is-kurallari §3): e-posta/vergi no eşleşmesi engel, telefon uyarı."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from crm.shared.domain.errors import Conflict


@dataclass(frozen=True, slots=True)
class DuplicateMatch:
    match_field: str  # email | tax_number | phone
    entity_type: str  # lead | customer | customer_contact
    id: uuid.UUID | None = None  # yalnızca kayıt istekte bulunanın kapsamındaysa doldurulur
    display_name: str | None = None

    def public(self) -> dict:
        data = {"match_field": self.match_field, "entity_type": self.entity_type}
        if self.id is not None:
            data |= {"id": str(self.id), "display_name": self.display_name}
        return data


BLOCKING_FIELDS = frozenset({"email", "tax_number"})


def enforce(
    matches: list[DuplicateMatch],
    *,
    override_reason: str | None,
    can_override: bool,
    blocking_code: str = "duplicate_lead",
) -> str | None:
    """Engelleyen eşleşme varsa 409 fırlatır. Yalnızca telefon eşleşiyorsa gerekçe + izinle
    devam edilir; döndürülen değer kayda yazılacak override gerekçesidir."""
    blocking = [m for m in matches if m.match_field in BLOCKING_FIELDS]
    if blocking:
        raise Conflict(
            blocking_code,
            "Aynı e-posta veya vergi numarasıyla açık bir kayıt var.",
            matches=[m.public() for m in blocking],
        )
    if not matches:
        return None
    reason = (override_reason or "").strip()
    if can_override and reason:
        return reason
    raise Conflict(
        "possible_duplicate",
        "Aynı telefon numarasıyla bir kayıt var.",
        matches=[m.public() for m in matches],
        can_override=can_override,
    )
