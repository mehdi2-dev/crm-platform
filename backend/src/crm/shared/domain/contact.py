"""İletişim bilgisi normalizasyonu (is-kurallari §3): e-posta `trim + lower`, telefon E.164
(varsayılan bölge TR), vergi no yalnızca rakam. Mükerrer kontrolü normalize değerle yapılır."""

from __future__ import annotations

import re

from crm.shared.domain.errors import ValidationFailed

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    email = value.strip().lower()
    if len(email) > 254 or not _EMAIL.match(email):
        raise ValidationFailed("validation_error", "Geçerli bir e-posta adresi girin.")
    return email


def normalize_phone(value: str | None) -> str | None:
    """`0532 111 22 33`, `532 111 22 33`, `+90 532 …`, `90532…` → `+905321112233`.
    Uluslararası numaralar `+` ile girilmelidir (8-15 rakam)."""
    if value is None or not value.strip():
        return None
    raw = value.strip()
    digits = re.sub(r"\D", "", raw)
    if raw.startswith("+"):
        result = digits
    elif raw.startswith("00"):
        result = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        result = "90" + digits[1:]
    elif len(digits) == 10:
        result = "90" + digits
    elif len(digits) == 12 and digits.startswith("90"):
        result = digits
    else:
        result = ""
    if not 8 <= len(result) <= 15 or (result.startswith("90") and len(result) != 12):
        raise ValidationFailed("validation_error", "Geçerli bir telefon numarası girin.")
    return "+" + result


def normalize_tax_number(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    digits = re.sub(r"\D", "", value)
    if not 10 <= len(digits) <= 11:
        raise ValidationFailed("validation_error", "Vergi/TC kimlik no 10 veya 11 haneli olmalı.")
    return digits
