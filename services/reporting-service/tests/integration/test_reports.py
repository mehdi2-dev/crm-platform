"""Projeksiyon → iş → Excel → indirme, gerçek PostgreSQL ile (ADR-0014)."""

from __future__ import annotations

import io
import uuid

import pytest
from openpyxl import load_workbook
from sqlalchemy import text

from crm_messaging.consumer import PermanentError
from crm_messaging.envelope import Envelope
from crm_messaging.idempotency import IdempotentExecutor
from reporting_service.entrypoints.consumer import handle

TEAM, OTHER_TEAM = uuid.uuid4(), uuid.uuid4()
AYSE, MERT, ZEYNEP, CAN = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
NOVEMBER = {"date_from": "2026-11-01", "date_to": "2026-11-30"}


def deliver(container, event_type, payload, message_id=None):
    envelope = Envelope(event_type, payload, "crm", message_id=message_id or uuid.uuid4())
    return IdempotentExecutor(container.session_factory, "reporting.test").run(envelope, handle)


def request(container, events, report_type, filters, scope, requester=CAN, team=TEAM):
    payload = events.request(report_type, filters, scope, requester, team)
    deliver(container, "ReportRequested", payload)
    container.runner.run_once()
    return payload["request_id"]


def rows(content: bytes, sheet: str) -> list[tuple]:
    return list(load_workbook(io.BytesIO(content))[sheet].iter_rows(values_only=True))[1:]


def scalar(container, sql):
    with container.engine.connect() as conn:
        return conn.execute(text(sql)).scalar()


def test_projections_are_order_independent(container, events):
    sale = events.sale(AYSE, TEAM)
    deliver(container, "SaleCancelled", events.cancel(sale))  # iptal önce gelir
    deliver(container, "SaleCompleted", sale)
    assert scalar(container, "SELECT status FROM sales_facts") == "cancelled"
    assert scalar(container, "SELECT count(*) FROM sale_line_facts") == 1

    quote_id = uuid.uuid4()
    deliver(
        container,
        "QuoteRevised",
        events.quote(AYSE, TEAM, quote_id=quote_id, version=2, discount="20000.00"),
    )
    deliver(container, "QuoteCreated", events.quote(AYSE, TEAM, quote_id=quote_id, version=1))
    with container.engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT latest_version_no, latest_effective_discount_rate "
                f"FROM quote_facts WHERE quote_id = '{quote_id}'"
            )
        ).one()
    assert (row[0], str(row[1])) == (2, "20.00")


def test_sales_report_applies_filters_and_scope(container, client, token, events):
    product = uuid.uuid4()
    deliver(container, "SaleCompleted", events.sale(AYSE, TEAM, product_id=product))
    deliver(container, "SaleCompleted", events.sale(MERT, TEAM))
    deliver(container, "SaleCompleted", events.sale(ZEYNEP, OTHER_TEAM))
    deliver(container, "SaleCompleted", events.sale(AYSE, TEAM, sold_at="2026-10-31T20:59:00Z"))
    cancelled = events.sale(AYSE, TEAM)
    deliver(container, "SaleCompleted", cancelled)
    deliver(container, "SaleCancelled", events.cancel(cancelled))

    team_report = request(
        container,
        events,
        "sales",
        {**NOVEMBER, "status": "completed"},
        {"type": "team", "team_id": str(TEAM)},
    )
    auth = {"Authorization": f"Bearer {token(CAN, 'manager', TEAM)}"}
    response = client.get(f"/files/reports/{team_report}", headers=auth)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/vnd.openxmlformats")
    sales = rows(response.content, "Satışlar")
    assert len(sales) == 3  # 2 satış + toplam satırı
    assert sales[-1][0] == "Toplam" and sales[-1][6] == "2 satış"  # Zeynep ve Ekim hariç

    product_report = request(
        container,
        events,
        "sales",
        {**NOVEMBER, "status": "all", "product_id": str(product)},
        {"type": "all"},
    )
    admin = {"Authorization": f"Bearer {token(uuid.uuid4(), 'admin')}"}
    assert (
        rows(client.get(f"/files/reports/{product_report}", headers=admin).content, "Satışlar")[-1][
            6
        ]
        == "1 satış"
    )

    all_statuses = request(
        container,
        events,
        "sales",
        {**NOVEMBER, "status": "all"},
        {"type": "owner", "owner_id": str(AYSE)},
        requester=AYSE,
    )
    mine = {"Authorization": f"Bearer {token(AYSE, 'sales_rep', TEAM)}"}
    statuses = [
        r[2]
        for r in rows(
            client.get(f"/files/reports/{all_statuses}", headers=mine).content, "Satışlar"
        )[:-1]
    ]
    assert sorted(statuses) == ["Tamamlandı", "İptal edildi"]


def test_rep_performance_excludes_cancelled_from_conversion(container, client, token, events):
    q1, q2, q3 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    for q in (q1, q2, q3):
        deliver(container, "QuoteCreated", events.quote(AYSE, TEAM, quote_id=q))
    deliver(container, "SaleCompleted", events.sale(AYSE, TEAM, quote_id=q1, discount="10000.00"))
    second = events.sale(AYSE, TEAM, quote_id=q2, subtotal="300000.00", discount="0.00")
    deliver(container, "SaleCompleted", second)
    deliver(container, "SaleCancelled", events.cancel(second))

    report = request(container, events, "rep_performance", NOVEMBER, {"type": "all"})
    auth = {"Authorization": f"Bearer {token(uuid.uuid4(), 'admin')}"}
    ((name, _team, count, revenue, discount, quotes, converted, rate),) = rows(
        client.get(f"/files/reports/{report}", headers=auth).content, "Temsilci performansı"
    )
    assert (name, count, quotes, converted) == ("Ayşe Yılmaz", 1, 3, 1)
    assert (float(revenue), float(discount), float(rate)) == (90000.0, 10.0, 33.33)


def test_completion_event_and_download_scope(container, client, token, events):
    report = request(
        container,
        events,
        "sales",
        NOVEMBER,
        {"type": "owner", "owner_id": str(AYSE)},
        requester=AYSE,
    )
    with container.engine.connect() as conn:
        event_type, payload = conn.execute(text("SELECT event_type, payload FROM outbox")).one()
    assert event_type == "ReportCompleted"
    assert payload["request_id"] == report and payload["row_count"] == 0
    assert payload["download_path"] == f"/files/reports/{report}"

    url = f"/files/reports/{report}"
    cases = [
        (token(AYSE, "sales_rep", TEAM), 200),
        (token(MERT, "sales_rep", TEAM), 404),
        (token(CAN, "manager", TEAM), 200),
        (token(CAN, "manager", OTHER_TEAM), 404),
    ]
    for jwt_token, expected in cases:
        assert (
            client.get(url, headers={"Authorization": f"Bearer {jwt_token}"}).status_code
            == expected
        )
    assert client.get(url).status_code == 401
    missing = client.get(
        f"/files/reports/{uuid.uuid4()}",
        headers={"Authorization": f"Bearer {token(AYSE, 'sales_rep', TEAM)}"},
    )
    assert missing.status_code == 404 and missing.json()["code"] == "report_not_found"


def test_duplicate_request_and_bad_events(container, events):
    payload = events.request("sales", NOVEMBER, {"type": "all"}, CAN, TEAM)
    deliver(container, "ReportRequested", payload)
    deliver(container, "ReportRequested", payload)  # farklı message_id, aynı talep
    assert scalar(container, "SELECT count(*) FROM report_jobs") == 1
    with pytest.raises(PermanentError):
        deliver(
            container,
            "ReportRequested",
            {**payload, "request_id": str(uuid.uuid4()), "scope": {"type": "bogus"}},
        )
    with pytest.raises(PermanentError):
        deliver(container, "LeadCreated", {})


def test_failed_generation_publishes_report_failed(container, events, monkeypatch):
    def boom(*_args, **_kwargs):
        raise RuntimeError("bozuk")

    monkeypatch.setattr(container.generator, "generate", boom)
    request(container, events, "sales", NOVEMBER, {"type": "all"})
    assert scalar(container, "SELECT status FROM report_jobs") == "failed"
    assert scalar(container, "SELECT event_type FROM outbox") == "ReportFailed"
