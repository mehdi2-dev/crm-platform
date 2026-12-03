import uuid
from datetime import UTC, datetime, timedelta

import pytest

from notification_service.application.use_cases import (
    MAX_EMAIL_ATTEMPTS,
    PendingEmail,
    send_pending_emails,
)
from notification_service.domain.rules import UnknownEvent, _money, _rate, plan

AYSE = {"user_id": str(uuid.uuid4()), "full_name": "Ayşe Yılmaz", "email": "ayse@firma.com"}
CAN = {"user_id": str(uuid.uuid4()), "full_name": "Can Demir", "email": "can@firma.com"}
ADMIN = {"user_id": str(uuid.uuid4()), "full_name": "Sistem Yöneticisi", "email": "admin@firma.com"}


def test_lead_assigned_goes_to_assignee_with_email():
    [n] = plan(
        "LeadAssigned",
        {
            "lead_id": "l1",
            "lead": {"company_name": "Kaya Unlu", "contact_name": "Mehmet"},
            "assigned_to": AYSE,
            "assigned_by": CAN,
        },
    )
    assert n.recipient.user_id == AYSE["user_id"] and n.email is True
    assert n.title == "Yeni lead atandı: Kaya Unlu"


def test_self_assignment_creates_no_notification():
    assert (
        plan(
            "LeadAssigned",
            {
                "lead_id": "l1",
                "lead": {"contact_name": "X"},
                "assigned_to": AYSE,
                "assigned_by": AYSE,
            },
        )
        == []
    )


def test_quote_decided_rules():
    base = {"quote_id": "q1", "quote_number": "TKF-2026-000001", "owner": AYSE, "decided_by": CAN}
    assert plan("QuoteDecided", base | {"decision": "approved", "auto_approved": True}) == []
    [rejected] = plan(
        "QuoteDecided",
        base | {"decision": "rejected", "auto_approved": False, "reason": "İndirim yüksek"},
    )
    assert rejected.type == "quote_decided" and rejected.email is True
    assert "İndirim yüksek" in rejected.body and rejected.data == {"decision": "rejected"}


def test_approval_request_goes_to_all_approvers_once():
    planned = plan(
        "QuoteApprovalRequested",
        {
            "quote_id": "q1",
            "quote_number": "TKF-2026-000002",
            "owner": AYSE,
            "customer": {"display_name": "Grand Otel"},
            "approvers": [CAN, ADMIN, CAN],
            "effective_discount_rate": "18.50",
            "discount_threshold": "15.00",
            "grand_total": "845000.00",
        },
    )
    assert [p.recipient.user_id for p in planned] == [CAN["user_id"], ADMIN["user_id"]]
    assert "845.000,00 TL" in planned[0].body


def test_sale_notifies_owner_and_manager_but_not_actor_and_no_email():
    payload = {
        "sale_id": "s1",
        "sale_number": "STS-2026-000001",
        "owner": AYSE,
        "team_manager": CAN,
        "created_by": AYSE,
        "customer": {"display_name": "Lezzet"},
        "totals": {"grand_total": "321480.00"},
    }
    [n] = plan("SaleCompleted", payload)
    assert n.recipient.user_id == CAN["user_id"] and n.email is False


def test_report_and_task_overdue():
    [done] = plan(
        "ReportCompleted",
        {
            "request_id": "r1",
            "requested_by": AYSE,
            "file_name": "satis.xlsx",
            "row_count": 12,
            "download_path": "/files/reports/r1",
        },
    )
    assert done.email is True and done.data["download_path"] == "/files/reports/r1"
    [failed] = plan(
        "ReportFailed", {"request_id": "r1", "requested_by": AYSE, "error_message": "Veri yok"}
    )
    assert failed.email is False
    [late] = plan(
        "TaskOverdue",
        {
            "task_id": "t1",
            "title": "İlk arama",
            "assignee": AYSE,
            "related": {"display_name": "Kaya Unlu"},
            "due_at": "2026-12-02",
        },
    )
    assert late.email is True and "(Kaya Unlu)" in late.body


def test_unknown_event_is_permanent():
    with pytest.raises(UnknownEvent):
        plan("Nope", {})


@pytest.mark.parametrize(
    "value,text",
    [("321480.00", "321.480,00 TL"), ("0", "0,00 TL"), ("1234567.5", "1.234.567,50 TL")],
)
def test_turkish_money_format(value, text):
    assert _money(value) == text


class FakeStore:
    def __init__(self, attempts):
        self.email = PendingEmail(uuid.uuid4(), "a@b.com", "Konu", "Metin", attempts)
        self.result = None

    def claim_emails(self, now, limit):
        return [self.email]

    def email_sent(self, email_id, now):
        self.result = ("sent", None)

    def email_failed(self, email_id, error, next_attempt_at):
        self.result = ("failed", next_attempt_at)


class BrokenMailer:
    def send(self, to, subject, body):
        raise ConnectionRefusedError("smtp kapalı")


def test_email_retry_with_backoff_then_failed():
    now = datetime(2026, 12, 2, tzinfo=UTC)
    store = FakeStore(attempts=0)
    assert send_pending_emails(store, BrokenMailer(), now) == 0
    assert store.result == ("failed", now + timedelta(seconds=10))  # 1. hata → 10 sn sonra
    store = FakeStore(attempts=MAX_EMAIL_ATTEMPTS - 1)
    send_pending_emails(store, BrokenMailer(), now)
    assert store.result == ("failed", None)  # 5. deneme de başarısız → kalıcı failed


def test_turkish_rate_format():
    assert _rate("18.00") == "%18,00"
    assert _rate("14.125") == "%14,13"
