"""Denetim kaydı kuralları: yalnızca değişen alanlar, hassas alanlar maskeli (ADR-0018)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

MASK = "***"
SENSITIVE_FIELDS = frozenset({"password", "password_hash", "token", "token_hash", "refresh_token"})


def _mask(values: Mapping[str, Any]) -> dict[str, Any]:
    return {k: (MASK if k in SENSITIVE_FIELDS else v) for k, v in values.items()}


def changed_fields(
    before: Mapping[str, Any] | None, after: Mapping[str, Any] | None
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Oluşturmada yalnızca `after`, silmede yalnızca `before`; güncellemede değişen alanlar."""
    if before is None or after is None:
        return (_mask(before) if before else None, _mask(after) if after else None)
    keys = [k for k in after if before.get(k) != after.get(k)]
    keys += [k for k in before if k not in after]
    return (
        _mask({k: before.get(k) for k in keys}),
        _mask({k: after.get(k) for k in keys if k in after}),
    )
