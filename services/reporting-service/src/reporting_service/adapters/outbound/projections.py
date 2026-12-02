"""Satış ve teklif projeksiyonları: sıradan bağımsız, monoton upsert'ler (events.md §6)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import case, func, literal
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from reporting_service.adapters.outbound.models import quote_facts, sale_line_facts, sales_facts


def _ts(value: Any) -> datetime | None:
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")) if value else None


def _id(value: Any) -> uuid.UUID | None:
    return uuid.UUID(str(value)) if value else None


def _owner(payload: dict[str, Any]) -> dict[str, Any]:
    owner = payload["owner"]
    return {
        "owner_id": _id(owner["user_id"]),
        "owner_name": owner.get("full_name") or "",
        "team_id": _id(owner.get("team_id")),
        "team_name": owner.get("team_name"),
    }


def _totals(payload: dict[str, Any]) -> dict[str, Decimal]:
    totals = payload["totals"]
    names = ("subtotal", "discount_total", "net_total", "vat_total", "grand_total",
             "effective_discount_rate")  # fmt: skip
    return {n: Decimal(str(totals[n])) for n in names}


class SqlProjections:
    def __init__(self, session: Session) -> None:
        self._s = session

    def upsert_quote(self, payload: dict[str, Any]) -> None:
        version = int(payload["version_no"])
        totals = payload.get("totals") or {}
        stmt = insert(quote_facts).values(
            quote_id=_id(payload["quote_id"]),
            quote_number=payload.get("quote_number"),
            customer_id=_id(payload["customer"]["customer_id"]),
            created_at=_ts(payload.get("quote_created_at")),
            latest_version_no=version,
            latest_effective_discount_rate=totals.get("effective_discount_rate"),
            latest_net_total=totals.get("net_total"),
            **_owner(payload),
        )
        ex, cur = stmt.excluded, quote_facts.c
        newer = ex.latest_version_no >= func.coalesce(cur.latest_version_no, 0)
        self._s.execute(stmt.on_conflict_do_update(
            index_elements=[cur.quote_id],
            set_={
                "quote_number": func.coalesce(cur.quote_number, ex.quote_number),
                "created_at": func.coalesce(cur.created_at, ex.created_at),
                "latest_version_no": func.greatest(cur.latest_version_no, ex.latest_version_no),
                "latest_effective_discount_rate": case(
                    (newer, ex.latest_effective_discount_rate),
                    else_=cur.latest_effective_discount_rate),
                "latest_net_total": case((newer, ex.latest_net_total), else_=cur.latest_net_total),
                "updated_at": func.now(),
            },
        ))  # fmt: skip

    def _quote_sale_link(self, payload: dict[str, Any], **values: Any) -> None:
        stmt = insert(quote_facts).values(
            quote_id=_id(payload["quote_id"]),
            quote_number=payload.get("quote_number"),
            customer_id=_id(payload["customer"]["customer_id"]),
            created_at=_ts(payload.get("quote_created_at")),
            sale_id=_id(payload["sale_id"]),
            **_owner(payload),
            **values,
        )
        cur, ex = quote_facts.c, stmt.excluded
        updates = {
            "quote_number": func.coalesce(cur.quote_number, ex.quote_number),
            "created_at": func.coalesce(cur.created_at, ex.created_at),
            "sale_id": func.coalesce(cur.sale_id, ex.sale_id),
            "updated_at": func.now(),
        }
        for name in values:
            updates[name] = func.coalesce(cur[name], ex[name])
        self._s.execute(stmt.on_conflict_do_update(index_elements=[cur.quote_id], set_=updates))

    def _sale_header(self, payload: dict[str, Any], status: str, cancelled_at) -> None:
        stmt = insert(sales_facts).values(
            sale_id=_id(payload["sale_id"]),
            sale_number=payload["sale_number"],
            quote_id=_id(payload["quote_id"]),
            customer_id=_id(payload["customer"]["customer_id"]),
            customer_name=payload["customer"].get("display_name") or "",
            status=status,
            sold_at=_ts(payload["sold_at"]),
            cancelled_at=cancelled_at,
            **_owner(payload),
            **_totals(payload),
        )
        cur, ex = sales_facts.c, stmt.excluded
        # Durum monoton: `cancelled`, sonradan gelen `SaleCompleted` ile ezilmez.
        status_value = case((cur.status == "cancelled", literal("cancelled")), else_=ex.status)
        self._s.execute(stmt.on_conflict_do_update(
            index_elements=[cur.sale_id],
            set_={
                "status": status_value,
                "cancelled_at": func.coalesce(cur.cancelled_at, ex.cancelled_at),
                "updated_at": func.now(),
            },
        ))  # fmt: skip

    def upsert_sale(self, payload: dict[str, Any]) -> None:
        self._sale_header(payload, "completed", None)
        lines = [
            {
                "sale_id": _id(payload["sale_id"]), "line_no": int(line["line_no"]),
                "product_id": _id(line["product_id"]), "sku": line["sku"],
                "product_name": line["product_name"], "category_id": _id(line.get("category_id")),
                "category_name": line.get("category_name"), "quantity": int(line["quantity"]),
                "unit_price": Decimal(str(line["unit_price"])),
                "discount_rate": Decimal(str(line.get("discount_rate") or "0")),
                "line_net": Decimal(str(line["line_net"])),
                "line_total": Decimal(str(line["line_total"])),
            }
            for line in payload.get("lines") or []
        ]  # fmt: skip
        if lines:
            self._s.execute(insert(sale_line_facts).values(lines).on_conflict_do_nothing())
        self._quote_sale_link(payload, converted_at=_ts(payload["sold_at"]))

    def cancel_sale(self, payload: dict[str, Any]) -> None:
        cancelled_at = _ts(payload["cancelled_at"])
        self._sale_header(payload, "cancelled", cancelled_at)
        self._quote_sale_link(
            payload, converted_at=_ts(payload["sold_at"]), sale_cancelled_at=cancelled_at
        )
