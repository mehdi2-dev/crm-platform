"""Ortak test verisi: CRM event içerikleri (events.md §3)."""

from __future__ import annotations

import uuid
from typing import Any

import pytest


def owner_ref(user_id: uuid.UUID, team_id: uuid.UUID | None, name: str = "Ayşe Yılmaz") -> dict:
    return {"user_id": str(user_id), "full_name": name, "email": "x@crm.test",
            "team_id": str(team_id) if team_id else None, "team_name": "Kurumsal"}  # fmt: skip


def totals(subtotal: str, discount: str) -> dict[str, str]:
    from decimal import Decimal

    s, d = Decimal(subtotal), Decimal(discount)
    net = s - d
    return {"subtotal": str(s), "discount_total": str(d), "net_total": str(net),
            "vat_total": str(net / 5), "grand_total": str(net * 6 / 5),
            "effective_discount_rate": str((d * 100 / s).quantize(Decimal("0.01"))),
            "header_discount_rate": "0.00"}  # fmt: skip


def quote_event(owner, team, *, quote_id=None, created_at="2026-11-10T09:00:00Z", version=1,
                subtotal="100000.00", discount="10000.00") -> dict[str, Any]:  # fmt: skip
    return {
        "quote_id": str(quote_id or uuid.uuid4()), "quote_number": "TKF-2026-000001",
        "version_no": version,
        "customer": {"customer_id": str(uuid.uuid4()), "display_name": "Müşteri"},
        "owner": owner_ref(owner, team), "totals": totals(subtotal, discount),
        "quote_created_at": created_at, "version_created_at": created_at,
    }  # fmt: skip


def sale_event(owner, team, *, quote_id=None, sale_id=None, sold_at="2026-11-15T10:00:00Z",
               subtotal="100000.00", discount="10000.00", product_id=None) -> dict:  # fmt: skip
    t = totals(subtotal, discount)
    return {
        "sale_id": str(sale_id or uuid.uuid4()), "sale_number": f"STS-{uuid.uuid4().hex[:6]}",
        "quote_id": str(quote_id or uuid.uuid4()), "quote_number": "TKF-2026-000001",
        "quote_version_no": 1, "quote_created_at": "2026-11-10T09:00:00Z", "sold_at": sold_at,
        "customer": {"customer_id": str(uuid.uuid4()), "display_name": "Lezzet A.Ş."},
        "owner": owner_ref(owner, team), "totals": t,
        "lines": [{"line_no": 1, "product_id": str(product_id or uuid.uuid4()), "sku": "FRN-1",
                   "product_name": "Fırın", "category_id": str(uuid.uuid4()),
                   "category_name": "Fırınlar", "quantity": 1, "unit_price": subtotal,
                   "discount_rate": t["effective_discount_rate"], "line_net": t["net_total"],
                   "line_total": t["grand_total"]}],
    }  # fmt: skip


def cancel_event(sale: dict[str, Any], cancelled_at="2026-11-20T10:00:00Z") -> dict[str, Any]:
    keys = ("sale_id", "sale_number", "quote_id", "quote_number", "sold_at", "customer", "owner",
            "totals")  # fmt: skip
    return {**{k: sale[k] for k in keys}, "cancelled_at": cancelled_at, "reason": "Erteleme"}


def report_request(report_type: str, filters: dict, scope: dict, requester: uuid.UUID,
                   team: uuid.UUID | None) -> dict[str, Any]:  # fmt: skip
    return {
        "request_id": str(uuid.uuid4()), "report_type": report_type, "filters": filters,
        "scope": scope, "requested_by": {**owner_ref(requester, team, "Can Demir"),
                                         "role": "manager"},
        "requested_at": "2026-12-01T08:00:00Z",
    }  # fmt: skip


@pytest.fixture
def events():
    from types import SimpleNamespace

    return SimpleNamespace(quote=quote_event, sale=sale_event, cancel=cancel_event,
                           request=report_request)  # fmt: skip
