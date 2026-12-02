"""HTML şablon (Jinja2) + WeasyPrint ile PDF üretimi."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from jinja2 import Environment, FileSystemLoader, select_autoescape
from weasyprint import HTML

from pdf_service.domain.model import DocumentType

TEMPLATES = Path(__file__).resolve().parents[2] / "templates"
ISTANBUL = ZoneInfo("Europe/Istanbul")
# Demo şirketi (ADR-0024); gerçek kurulumda ayardan okunur.
COMPANY = {
    "name": "Demo Endüstriyel Mutfak Ekipmanları A.Ş.",
    "address": "Organize Sanayi Bölgesi 3. Cadde No: 12, İstanbul",
    "tax_number": "1112223334",
    "phone": "+90 216 000 00 00",
    "email": "satis@demo-mutfak.com.tr",
}


def money(value: Any) -> str:
    number = Decimal(str(value or 0)).quantize(Decimal("0.01"))
    whole, _, cents = f"{number:,.2f}".partition(".")
    return f"{whole.replace(',', '.')},{cents} TL"


def rate(value: Any) -> str:
    number = Decimal(str(value or 0)).normalize()
    return f"{number:f}".replace(".", ",")


def turkish_date(value: Any) -> str:
    if not value:
        return ""
    text = str(value).replace("Z", "+00:00")
    if "T" in text:
        return datetime.fromisoformat(text).astimezone(ISTANBUL).strftime("%d.%m.%Y %H:%M")
    year, month, day = text[:10].split("-")
    return f"{day}.{month}.{year}"


class WeasyRenderer:
    def __init__(self) -> None:
        self._env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape())
        self._env.filters.update(money=money, rate=rate)
        self._template = self._env.get_template("document.html")

    def context(
        self, kind: DocumentType, data: dict[str, Any], watermark: str | None
    ) -> dict[str, Any]:
        if kind is DocumentType.QUOTE:
            approved = data.get("decided_at")  # nihai belge: onay tarihi (QuoteDecided)
            extra = {"title": "Fiyat Teklifi", "number": data["quote_number"],
                     "version_no": data.get("version_no"),
                     "date_label": "Onay tarihi" if approved else "Tarih",
                     "date": turkish_date(approved or data.get("version_created_at")),
                     "valid_until": turkish_date(data.get("valid_until"))}  # fmt: skip
        else:
            extra = {"title": "Satış Belgesi", "number": data["sale_number"],
                     "date_label": "Satış tarihi", "date": turkish_date(data.get("sold_at")),
                     "valid_until": None, "quote_number": data.get("quote_number")}  # fmt: skip
        note = (
            "Bu belge bir teklif değildir; yönetici onayı bekliyor olabilir."
            if watermark and "TASLAK" in watermark
            else None
        )
        return {
            "kind": str(kind),
            "company": COMPANY,
            "watermark": watermark,
            "watermark_note": note,
            "customer": data.get("customer") or {},
            "owner": data.get("owner") or {},
            "lines": data.get("lines") or [],
            "totals": data.get("totals") or {},
            "notes": data.get("notes"),
            **extra,
        }

    def html(self, kind: DocumentType, data: dict[str, Any], watermark: str | None) -> str:
        return self._template.render(**self.context(kind, data, watermark))

    def render(self, kind: DocumentType, data: dict[str, Any], watermark: str | None) -> bytes:
        return HTML(string=self.html(kind, data, watermark), base_url=str(TEMPLATES)).write_pdf()
