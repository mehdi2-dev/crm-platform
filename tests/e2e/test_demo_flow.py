"""AC-01 uçtan uca demo senaryosu: lead → müşteri → teklif → onay → satış ve event zinciri.

API koleksiyonu (02-lead-teklif-satis) senkron cevapları doğrular; bu test ayrıca asenkron
yan etkileri bekler: outbox → RabbitMQ → Notification, PDF ve Reporting servisleri.
"""

from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

import pytest
from e2e_support import API, create_customer, create_quote, eventually, notifications

pytestmark = pytest.mark.e2e

CHAIN = 90  # sn: relay + consumer + PDF üretimi
# Rapor filtresindeki tarihler İstanbul günüdür; CI makinesi UTC'de çalışır ve
# 21:00–24:00 (UTC) arasında iki tarih farklıdır.
ISTANBUL = ZoneInfo("Europe/Istanbul")


def _pdf(user, path: str) -> bool:
    r = user.get(path)
    return r.status_code == 200 and r.headers["content-type"].startswith("application/pdf")


def test_lead_to_sale_with_event_chain(users):
    ayse, can = users["ayse"], users["can"]

    # 1. Lead nitelendirilip müşteriye dönüşür; eşik üstü teklif onaya gider
    customer = create_customer(ayse)
    quote = create_quote(ayse, customer["customer_id"], discount="25")
    submitted = ayse.ok("POST", f"{API}/quotes/{quote['id']}/submit")
    assert submitted["status"] == "pending_approval"

    # 2. Yönetici bildirimi alır (Notification Service)
    eventually(lambda: notifications(can, quote["id"], "quote_approval_requested"), CHAIN)

    # 3. Yönetici onaylar; temsilci karar bildirimini, teklif nihai PDF'ini alır
    approved = can.ok("POST", f"{API}/quotes/{quote['id']}/approve")
    assert approved["status"] == "approved"
    eventually(lambda: notifications(ayse, quote["id"], "quote_decided"), CHAIN)
    eventually(lambda: _pdf(ayse, f"/files/pdf/quotes/{quote['id']}/versions/1"), CHAIN)

    # 4. Satış: stok/tutar kesinleşir; satış PDF'i ve yöneticiye satış bildirimi
    sale = ayse.ok("POST", f"{API}/sales", {"quote_id": quote["id"]}, status=201)
    assert sale["status"] == "completed"
    assert sale["grand_total"] == approved["current_version"]["grand_total"]
    eventually(lambda: _pdf(ayse, f"/files/pdf/sales/{sale['id']}"), CHAIN)
    eventually(lambda: notifications(can, sale["id"], "sale_completed"), CHAIN)

    # 5. Satış raporu (Reporting Service) bu satışı içerir ve indirilebilir
    today = dt.datetime.now(ISTANBUL).date().isoformat()
    report = ayse.ok(
        "POST",
        f"{API}/reports",
        {"report_type": "sales", "filters": {"date_from": today, "date_to": today}},
        status=202,
    )

    def finished():
        body = ayse.ok("GET", f"{API}/reports/{report['id']}")
        return body if body["status"] in ("completed", "failed") else None

    done = eventually(finished, CHAIN, 2)
    assert done["status"] == "completed", done
    assert done["row_count"] >= 1
    download = ayse.get(done["download_url"])
    assert download.status_code == 200
    assert download.content[:2] == b"PK"  # xlsx (zip)
    eventually(lambda: notifications(ayse, report["id"], "report_completed"), CHAIN)
