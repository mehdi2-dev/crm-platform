"""Excel raporları: filtre + kapsam sorguya uygulanır, openpyxl `write_only` ile akış halinde
yazılır (ADR-0014). Büyük raporda bellek sabit kalır (`yield_per`)."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable
from decimal import Decimal
from typing import Any

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import and_, case, exists, func, select
from sqlalchemy.orm import Session, sessionmaker

from reporting_service.adapters.outbound.models import quote_facts, sale_line_facts, sales_facts
from reporting_service.domain.model import (
    ISTANBUL,
    ReportJob,
    ReportType,
    RepPerformance,
    Scope,
    day_range,
)

MONEY = '#,##0.00 "TL"'
PERCENT = '0.00"%"'
DATE = "dd.mm.yyyy hh:mm"
_HEADER_FONT = Font(bold=True, color="FFFFFF")
_HEADER_FILL = PatternFill("solid", fgColor="0F766E")
_STATUS = {"completed": "Tamamlandı", "cancelled": "İptal edildi"}


def _apply_scope(query, table, scope: Scope):
    if scope.kind == "team":
        return query.where(table.c.team_id == scope.team_id)
    if scope.kind == "owner":
        return query.where(table.c.owner_id == scope.owner_id)
    return query


def _ids(values: Iterable[str]) -> list[uuid.UUID]:
    return [uuid.UUID(v) for v in values]


class _Sheet:
    def __init__(self, workbook: Workbook, title: str, columns: list[tuple[str, int, str | None]]):
        self.ws = workbook.create_sheet(title)
        self.formats = [fmt for _, _, fmt in columns]
        for index, (_, width, _) in enumerate(columns):
            self.ws.column_dimensions[chr(ord("A") + index)].width = width
        self.ws.freeze_panes = "A2"
        header = []
        for name, _, _ in columns:
            cell = WriteOnlyCell(self.ws, value=name)
            cell.font, cell.fill = _HEADER_FONT, _HEADER_FILL
            cell.alignment = Alignment(vertical="center")
            header.append(cell)
        self.ws.append(header)

    def append(self, values: list[Any]) -> None:
        row = []
        for value, fmt in zip(values, self.formats, strict=True):
            if hasattr(value, "tzinfo") and value is not None and value.tzinfo is not None:
                value = value.astimezone(ISTANBUL).replace(tzinfo=None)  # Excel tz bilmez
            cell = WriteOnlyCell(self.ws, value=value)
            if fmt:
                cell.number_format = fmt
            row.append(cell)
        self.ws.append(row)


class ExcelReportGenerator:
    def __init__(self, session_factory: sessionmaker[Session], batch: int = 500) -> None:
        self._session_factory = session_factory
        self._batch = batch

    def generate(self, job: ReportJob, target: str, progress: Callable[[], None]) -> int:
        workbook = Workbook(write_only=True)
        with self._session_factory() as session:
            if job.report_type is ReportType.SALES:
                rows = self._sales(session, workbook, job, progress)
            else:
                rows = self._performance(session, workbook, job)
        workbook.save(target)
        return rows

    # --- satış raporu ------------------------------------------------------------------
    def _sales_query(self, job: ReportJob):
        f, start_end = job.filters, day_range(job.filters)
        query = select(sales_facts).where(
            sales_facts.c.sold_at >= start_end[0], sales_facts.c.sold_at < start_end[1]
        )
        if f.get("status", "completed") != "all":
            query = query.where(sales_facts.c.status == f.get("status", "completed"))
        if f.get("owner_ids"):
            query = query.where(sales_facts.c.owner_id.in_(_ids(f["owner_ids"])))
        if f.get("team_id"):
            query = query.where(sales_facts.c.team_id == uuid.UUID(f["team_id"]))
        if f.get("customer_id"):
            query = query.where(sales_facts.c.customer_id == uuid.UUID(f["customer_id"]))
        line_filter = self._line_filter(f)
        if line_filter is not None:
            query = query.where(exists().where(
                sale_line_facts.c.sale_id == sales_facts.c.sale_id, line_filter))  # fmt: skip
        return _apply_scope(query, sales_facts, Scope.from_dict(job.scope))

    @staticmethod
    def _line_filter(filters: dict[str, Any]):
        conditions = []
        if filters.get("product_id"):
            conditions.append(sale_line_facts.c.product_id == uuid.UUID(filters["product_id"]))
        if filters.get("category_id"):
            conditions.append(sale_line_facts.c.category_id == uuid.UUID(filters["category_id"]))
        return and_(*conditions) if conditions else None

    def _sales(self, session: Session, workbook: Workbook, job: ReportJob, progress) -> int:
        query = self._sales_query(job)
        sales = _Sheet(workbook, "Satışlar", [
            ("Satış no", 18, None), ("Satış tarihi", 18, DATE), ("Durum", 14, None),
            ("İptal tarihi", 18, DATE), ("Temsilci", 22, None), ("Ekip", 20, None),
            ("Müşteri", 32, None), ("Ara toplam", 16, MONEY), ("İndirim", 14, MONEY),
            ("KDV hariç", 16, MONEY), ("KDV", 14, MONEY), ("Genel toplam", 16, MONEY),
            ("Efektif indirim", 14, PERCENT),
        ])  # fmt: skip
        count = 0
        totals = dict.fromkeys(("subtotal", "discount_total", "net_total", "vat_total",
                                "grand_total"), Decimal("0"))  # fmt: skip
        ordered = query.order_by(sales_facts.c.sold_at, sales_facts.c.sale_number)
        for row in session.execute(ordered.execution_options(yield_per=self._batch)):
            sales.append([
                row.sale_number, row.sold_at, _STATUS.get(row.status, row.status),
                row.cancelled_at, row.owner_name, row.team_name, row.customer_name,
                row.subtotal, row.discount_total, row.net_total, row.vat_total, row.grand_total,
                row.effective_discount_rate,
            ])  # fmt: skip
            for key in totals:
                totals[key] += getattr(row, key)
            count += 1
            if count % self._batch == 0:
                progress()
        if count:
            sales.append(["Toplam", None, None, None, None, None, f"{count} satış",
                          *totals.values(), None])  # fmt: skip

        lines = _Sheet(workbook, "Kalemler", [
            ("Satış no", 18, None), ("Satır", 8, None), ("SKU", 16, None), ("Ürün", 36, None),
            ("Kategori", 20, None), ("Miktar", 10, None), ("Birim fiyat", 16, MONEY),
            ("İndirim", 10, PERCENT), ("KDV hariç", 16, MONEY), ("Toplam", 16, MONEY),
        ])  # fmt: skip
        matched = query.with_only_columns(sales_facts.c.sale_id, sales_facts.c.sale_number)
        matched = matched.subquery()
        line_query = (
            select(matched.c.sale_number, sale_line_facts)
            .join(matched, matched.c.sale_id == sale_line_facts.c.sale_id)
            .order_by(matched.c.sale_number, sale_line_facts.c.line_no)
        )
        line_filter = self._line_filter(job.filters)
        if line_filter is not None:
            line_query = line_query.where(line_filter)
        for row in session.execute(line_query.execution_options(yield_per=self._batch)):
            lines.append([
                row.sale_number, row.line_no, row.sku, row.product_name, row.category_name,
                row.quantity, row.unit_price, row.discount_rate, row.line_net, row.line_total,
            ])  # fmt: skip
        return count

    # --- temsilci performansı --------------------------------------------------------------
    def performance_rows(self, session: Session, job: ReportJob) -> list[RepPerformance]:
        f, (start, end) = job.filters, day_range(job.filters)
        scope = Scope.from_dict(job.scope)

        def narrow(query, table):
            if f.get("owner_ids"):
                query = query.where(table.c.owner_id.in_(_ids(f["owner_ids"])))
            if f.get("team_id"):
                query = query.where(table.c.team_id == uuid.UUID(f["team_id"]))
            return _apply_scope(query, table, scope)

        s = sales_facts.c
        sales_q = narrow(
            select(s.owner_id, func.max(s.owner_name).label("owner_name"),
                   func.max(s.team_name).label("team_name"),
                   func.count().label("sales_count"),
                   func.sum(s.net_total).label("net_revenue"),
                   func.sum(s.discount_total).label("discount_total"),
                   func.sum(s.subtotal).label("gross_total"))
            .where(s.status == "completed", s.sold_at >= start, s.sold_at < end)
            .group_by(s.owner_id),
            sales_facts,
        )  # fmt: skip
        q = quote_facts.c
        converted = and_(q.converted_at.is_not(None), q.sale_cancelled_at.is_(None))
        quotes_q = narrow(
            select(q.owner_id, func.max(q.owner_name).label("owner_name"),
                   func.max(q.team_name).label("team_name"),
                   func.count().label("quotes_created"),
                   func.sum(case((converted, 1), else_=0)).label("quotes_converted"))
            .where(q.created_at >= start, q.created_at < end)
            .group_by(q.owner_id),
            quote_facts,
        )  # fmt: skip
        merged: dict[uuid.UUID, dict[str, Any]] = {}
        zero = Decimal("0")
        for row in session.execute(sales_q):
            merged[row.owner_id] = {
                "owner_name": row.owner_name, "team_name": row.team_name,
                "sales_count": row.sales_count, "net_revenue": row.net_revenue or zero,
                "discount_total": row.discount_total or zero,
                "gross_total": row.gross_total or zero,
            }  # fmt: skip
        for row in session.execute(quotes_q):
            entry = merged.setdefault(row.owner_id, {
                "owner_name": row.owner_name, "team_name": row.team_name, "sales_count": 0,
                "net_revenue": zero, "discount_total": zero, "gross_total": zero,
            })  # fmt: skip
            entry["quotes_created"] = row.quotes_created
            entry["quotes_converted"] = int(row.quotes_converted or 0)
        result = [
            RepPerformance(owner_id=owner, quotes_created=v.pop("quotes_created", 0),
                           quotes_converted=v.pop("quotes_converted", 0), **v)
            for owner, v in merged.items()
        ]  # fmt: skip
        return sorted(result, key=lambda r: (-r.net_revenue, r.owner_name))

    def _performance(self, session: Session, workbook: Workbook, job: ReportJob) -> int:
        sheet = _Sheet(workbook, "Temsilci performansı", [
            ("Temsilci", 24, None), ("Ekip", 20, None), ("Satış adedi", 12, None),
            ("Ciro (KDV hariç)", 18, MONEY), ("Ortalama indirim", 16, PERCENT),
            ("Teklif sayısı", 14, None), ("Satışa dönen teklif", 18, None),
            ("Dönüşüm oranı", 16, PERCENT),
        ])  # fmt: skip
        rows = self.performance_rows(session, job)
        for r in rows:
            sheet.append([r.owner_name, r.team_name, r.sales_count, r.net_revenue,
                          r.average_discount_rate, r.quotes_created, r.quotes_converted,
                          r.conversion_rate])  # fmt: skip
        return len(rows)
