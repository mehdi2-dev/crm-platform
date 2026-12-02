"""Şablon: Türkçe biçimler, filigran ve gerçek WeasyPrint çıktısı."""

from __future__ import annotations

import uuid

from pdf_service.adapters.outbound.rendering import WeasyRenderer, money, turkish_date
from pdf_service.domain.model import DocumentType


def test_turkish_formats(make_quote, make_sale):
    assert money("321480") == "321.480,00 TL"
    assert money("1234.5") == "1.234,50 TL"
    assert turkish_date("2026-12-31") == "31.12.2026"


def test_html_contains_watermark_only_when_given(make_quote, make_sale):
    renderer = WeasyRenderer()
    payload = make_quote(uuid.uuid4())
    draft = renderer.html(DocumentType.QUOTE, payload, "TASLAK – ONAYLANMAMIŞTIR")
    final = renderer.html(DocumentType.QUOTE, payload, None)
    assert "TASLAK – ONAYLANMAMIŞTIR" in draft
    assert "TASLAK" not in final
    assert "TKF-2026-000042" in final and "Örnek Şirket A.Ş." in final
    assert "57.000,00 TL" in final


def test_renders_real_pdf_for_quote_and_sale(make_quote, make_sale):
    renderer = WeasyRenderer()
    quote = renderer.render(DocumentType.QUOTE, make_quote(uuid.uuid4()), "ÖNİZLEME")
    sale = renderer.render(DocumentType.SALE, make_sale(uuid.uuid4()), None)
    assert quote.startswith(b"%PDF") and sale.startswith(b"%PDF")
    assert len(quote) < 5 * 1024 * 1024


def test_final_quote_shows_approval_date(make_quote, make_sale):
    data = {**make_quote(uuid.uuid4()), "decided_at": "2026-12-05T14:30:00+03:00"}
    del data["version_created_at"]
    html = WeasyRenderer().html(DocumentType.QUOTE, data, None)
    assert "Onay tarihi" in html and "05.12.2026" in html
