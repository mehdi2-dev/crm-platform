"""Kesinti, tekrar mesaj ve DLQ senaryoları (AC-06…AC-08, ADR-0020).

Container durdurup başlatır; yalnızca `E2E_OUTAGE=1` iken çalışır. Her senaryo durdurduğu
servisi hata olsa da yeniden başlatır (`Compose.down`).
"""

from __future__ import annotations

import time
import uuid

import pytest
from e2e_support import (
    API,
    create_customer,
    create_quote,
    eventually,
    notifications,
    publish,
    queue_state,
    system_status,
    take_from_dlq,
)

pytestmark = pytest.mark.e2e

APPROVAL_QUEUE = "notification.quote-approval-requested"
APPROVAL_EVENT = ("QuoteApprovalRequested", "quote.approval_requested")
RECOVERY = 180  # broker/consumer yeniden bağlanma süresi dahil


def _quote_for_approval(users) -> dict:
    """Eşik (%15) üstü indirimli teklif: onaya gönderilince yöneticiye bildirim gider."""
    ayse = users["ayse"]
    customer = create_customer(ayse)
    return create_quote(ayse, customer["customer_id"], discount="25")


def test_rabbitmq_down_operations_wait_in_outbox(users, compose):
    """Broker kapalıyken işlem başarılı olur, event outbox'ta bekler; açılınca yayınlanır."""
    ayse, can, admin = users["ayse"], users["can"], users["admin"]
    quote = _quote_for_approval(users)

    with compose.down("rabbitmq"):
        submitted = ayse.ok("POST", f"{API}/quotes/{quote['id']}/submit")
        assert submitted["status"] == "pending_approval"
        status = system_status(admin)
        assert status["broker"]["status"] == "down"
        time.sleep(3)
        assert not notifications(can, quote["id"], "quote_approval_requested")

    found = eventually(
        lambda: notifications(can, quote["id"], "quote_approval_requested"), RECOVERY, 2
    )
    assert len(found) == 1


def test_notification_service_down_message_waits_in_queue(users, compose):
    """Bildirim servisi kapalıyken CRM çalışır; mesaj kuyrukta bekler, açılınca işlenir."""
    ayse, can, admin = users["ayse"], users["can"], users["admin"]
    quote = _quote_for_approval(users)

    with compose.down("notification-worker"):
        ayse.ok("POST", f"{API}/quotes/{quote['id']}/submit")
        waiting = eventually(
            lambda: (q := queue_state(system_status(admin), APPROVAL_QUEUE))["messages"] >= 1 and q,
            30,
        )
        assert waiting["consumers"] == 0

    found = eventually(
        lambda: notifications(can, quote["id"], "quote_approval_requested"), RECOVERY, 2
    )
    assert len(found) == 1


def test_pdf_service_down(users, compose):
    """PDF kapalı: önizleme 503, teklif ve satış çalışır; PDF event'i kuyrukta bekler."""
    ayse, admin = users["ayse"], users["admin"]
    customer = create_customer(ayse)

    with compose.down("pdf-rpc", "pdf-worker"):
        quote = create_quote(ayse, customer["customer_id"])  # 201: önizlemeye bağlı değil
        preview = ayse.post(f"{API}/quotes/{quote['id']}/versions/1/preview")
        assert preview.status_code == 503, preview.text
        assert preview.json()["code"] == "pdf_preview_unavailable"
        ayse.ok("POST", f"{API}/quotes/{quote['id']}/submit")  # eşik altı: otomatik onay
        sale = ayse.ok("POST", f"{API}/sales", {"quote_id": quote["id"]}, status=201)
        eventually(
            lambda: queue_state(system_status(admin), "pdf.sale-completed")["messages"] >= 1, 30
        )
        assert ayse.get(f"/files/pdf/sales/{sale['id']}").status_code == 404

    def pdf_ready():
        r = ayse.get(f"/files/pdf/sales/{sale['id']}")
        return r.status_code == 200 and r.headers["content-type"].startswith("application/pdf")

    eventually(pdf_ready, RECOVERY, 2)


def test_system_status_shows_down_service(users, compose):
    admin = users["admin"]
    with compose.down("reporting-api"):
        services = {s["name"]: s["status"] for s in system_status(admin)["services"]}
        assert services["reporting-api"] == "down"
        assert services["crm-api"] == "up"
        assert services["notification-api"] == "up"


def _approval_payload(users, quote_id: str, **overrides) -> dict:
    can, ayse = users["can"], users["ayse"]
    # Outbox'taki gerçek QuoteApprovalRequested payload'ının biçimi (events.md)
    payload = {
        "quote_id": quote_id,
        "quote_number": "TKF-E2E-000001",
        "version_no": 1,
        "valid_until": "2030-12-31",
        "effective_discount_rate": "25.00",
        "discount_threshold": "15.00",
        "grand_total": "21600.00",
        "requested_at": "2026-12-04T09:00:00Z",
        "requested_by": {"user_id": ayse.id, "full_name": "Ayşe Yılmaz"},
        "owner": {
            "user_id": ayse.id,
            "email": ayse.email,
            "full_name": "Ayşe Yılmaz",
            "team_id": ayse.team_id,
        },
        "customer": {"customer_id": str(uuid.uuid4()), "display_name": "E2E Müşteri"},
        "approvers": [
            {
                "user_id": can.id,
                "email": can.email,
                "full_name": "Can Demir",
                "team_id": can.team_id,
            }
        ],
    }
    payload.update(overrides)
    return payload


def test_duplicate_message_is_processed_once(users, compose):
    """Aynı message_id ile iki kez gelen event tek bildirim üretir (idempotent consumer)."""
    can = users["can"]
    quote_id = str(uuid.uuid4())
    publish(
        *APPROVAL_EVENT,
        _approval_payload(users, quote_id),
        message_id=uuid.uuid4(),
        times=2,
    )
    eventually(lambda: notifications(can, quote_id), 60)
    time.sleep(5)  # ikinci kopyaya da işlenme fırsatı ver
    assert len(notifications(can, quote_id)) == 1


@pytest.mark.slow
def test_failing_handler_goes_to_dlq_after_three_attempts(users, compose):
    """Her seferinde hata veren mesaj 3 denemeden sonra DLQ'ya düşer; sistem durumu sayar."""
    admin = users["admin"]
    message_id = uuid.uuid4()
    # Alıcı kimliği UUID değil: bildirim kaydı her denemede veritabanı hatası verir. Bu hata
    # geçici sayılır (eksik alan/KeyError ise kalıcıdır ve doğrudan DLQ'ya gider).
    payload = _approval_payload(
        users,
        str(uuid.uuid4()),
        approvers=[{"user_id": "gecersiz-kimlik", "email": "x@ornek.com", "full_name": "X"}],
    )

    publish(*APPROVAL_EVENT, payload, message_id=message_id)
    eventually(
        lambda: queue_state(system_status(admin), APPROVAL_QUEUE)["dlq_messages"] >= 1, 90, 2
    )
    headers = take_from_dlq(APPROVAL_QUEUE, message_id)
    assert headers is not None, "Mesaj DLQ'da bulunamadı"
    assert headers["x-attempts"] == 3
    assert headers["x-error-type"] == "retries_exhausted"
    assert headers["x-original-queue"] == APPROVAL_QUEUE


def test_malformed_envelope_goes_to_dlq_without_retry(users, compose):
    """Okunamayan zarf kalıcı hatadır: yeniden denenmeden DLQ'ya gider."""
    import pika
    from e2e_support import blocking_connection

    from crm_messaging.topology import EVENTS_EXCHANGE

    message_id = uuid.uuid4()
    connection = blocking_connection()
    try:
        channel = connection.channel()
        channel.confirm_delivery()
        channel.basic_publish(
            EVENTS_EXCHANGE,
            "quote.approval_requested",
            b'{"bozuk": ',
            pika.BasicProperties(message_id=str(message_id), content_type="application/json"),
        )
    finally:
        connection.close()

    headers = eventually(lambda: take_from_dlq(APPROVAL_QUEUE, message_id), 30)
    assert headers["x-error-type"] == "permanent"
    assert headers["x-attempts"] == 1
