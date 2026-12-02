"""Ortak test verisi: örnek teklif/satış event içeriği (events.md §3.2 biçimi)."""

from __future__ import annotations

import uuid
from typing import Any

import pytest


def quote_payload(owner_id: uuid.UUID, team_id: uuid.UUID | None = None, **extra) -> dict[str, Any]:
    payload = {
        "quote_id": str(uuid.uuid4()),
        "quote_number": "TKF-2026-000042",
        "version_no": 1,
        "status": "pending_approval",
        "valid_until": "2026-12-31",
        "currency": "TRY",
        "customer": {"display_name": "Örnek Şirket A.Ş.", "tax_number": "1234567890",
                     "tax_office": "Kadıköy", "city": "İstanbul", "email": "satin@ornek.test"},
        "owner": {"user_id": str(owner_id), "team_id": str(team_id) if team_id else None,
                  "full_name": "Ayşe Yılmaz", "email": "ayse@crm.test", "team_name": "Satış 1"},
        "lines": [{"line_no": 1, "sku": "OFS-KNV-01", "product_name": "Çalışma Masası",
                   "category_name": "Ofis", "quantity": 4, "unit_price": "12500.00",
                   "discount_rate": "5.00", "vat_rate": "20.00", "line_total": "47500.00"}],
        "totals": {"subtotal": "50000.00", "discount_total": "2500.00", "net_total": "47500.00",
                   "vat_total": "9500.00", "grand_total": "57000.00",
                   "header_discount_rate": "0.00"},
        "notes": "Teslim 10 iş günü.",
        "version_created_at": "2026-12-02T09:00:00+03:00",
    }  # fmt: skip
    payload.update(extra)
    return payload


def sale_payload(owner_id: uuid.UUID, team_id: uuid.UUID | None = None) -> dict[str, Any]:
    base = quote_payload(owner_id, team_id)
    return {**base, "sale_id": str(uuid.uuid4()), "sale_number": "STS-2026-000007",
            "sold_at": "2026-12-02T10:00:00+03:00"}  # fmt: skip


@pytest.fixture
def make_quote():
    return quote_payload


@pytest.fixture
def make_sale():
    return sale_payload
