"""Event → bildirim planı (events.md §4 kanal matrisi). Saf kurallar; IO yok.

Her event için alıcılar, bildirim metni ve e-posta gidip gitmeyeceği belirlenir. İşlemi yapan
kişi kendi işleminin bildirimini almaz; otomatik onaylanan teklif için bildirim gönderilmez
(işlemi sahibi yapmıştır, ADR-0027).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any


@dataclass(frozen=True, slots=True)
class Recipient:
    user_id: str
    email: str | None
    full_name: str | None = None


@dataclass(frozen=True, slots=True)
class PlannedNotification:
    recipient: Recipient
    type: str
    title: str
    body: str
    entity_type: str
    entity_id: str
    email: bool
    data: dict[str, Any] = field(default_factory=dict)


class UnknownEvent(ValueError):
    """Bu servisin işlemediği event tipi (kalıcı hata)."""


def _recipient(ref: dict | None) -> Recipient | None:
    if not ref or not ref.get("user_id"):
        return None
    return Recipient(str(ref["user_id"]), ref.get("email"), ref.get("full_name"))


def _money(value: Any) -> str:
    """Türkçe para biçimi: 321480.00 → 321.480,00 TL"""
    number = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    whole, _, cents = f"{number:,.2f}".partition(".")
    return f"{whole.replace(',', '.')},{cents} TL"


def _rate(value: Any) -> str:
    """Türkçe oran biçimi: 18.00 → %18,00"""
    number = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"%{str(number).replace('.', ',')}"


def _unique(recipients: list[Recipient | None], exclude: set[str]) -> list[Recipient]:
    seen, result = set(exclude), []
    for item in recipients:
        if item and item.user_id not in seen:
            seen.add(item.user_id)
            result.append(item)
    return result


def plan(event_type: str, payload: dict[str, Any]) -> list[PlannedNotification]:
    try:
        builder = _BUILDERS[event_type]
    except KeyError as exc:
        raise UnknownEvent(event_type) from exc
    return builder(payload)


def _lead_assigned(p: dict) -> list[PlannedNotification]:
    lead = p.get("lead") or {}
    name = lead.get("company_name") or lead.get("contact_name") or "Lead"
    actor = str((p.get("assigned_by") or {}).get("user_id"))
    return [
        PlannedNotification(
            r,
            "lead_assigned",
            f"Yeni lead atandı: {name}",
            f"{name} size atandı. İlk aramayı bir sonraki iş günü 18:00'e kadar yapın.",
            "lead",
            str(p["lead_id"]),
            email=True,
        )
        for r in _unique([_recipient(p.get("assigned_to"))], {actor})
    ]


def _approval_requested(p: dict) -> list[PlannedNotification]:
    owner = (p.get("owner") or {}).get("full_name") or "Bir temsilci"
    customer = (p.get("customer") or {}).get("display_name") or ""
    body = (
        f"{owner}, {customer} için {p['quote_number']} numaralı teklifi onaya gönderdi. "
        f"İndirim {_rate(p['effective_discount_rate'])} (eşik {_rate(p['discount_threshold'])}), "
        f"toplam {_money(p['grand_total'])}."
    )
    return [
        PlannedNotification(
            r,
            "quote_approval_requested",
            f"Onay bekleyen teklif: {p['quote_number']}",
            body,
            "quote",
            str(p["quote_id"]),
            email=True,
        )
        for r in _unique([_recipient(a) for a in p.get("approvers") or []], set())
    ]


def _quote_decided(p: dict) -> list[PlannedNotification]:
    if p.get("auto_approved"):
        return []
    approved = p["decision"] == "approved"
    actor = str((p.get("decided_by") or {}).get("user_id"))
    who = (p.get("decided_by") or {}).get("full_name") or "Yönetici"
    if approved:
        title = f"Teklif onaylandı: {p['quote_number']}"
        body = f"{who}, {p['quote_number']} numaralı teklifinizi onayladı. Satışa çevirebilirsiniz."
    else:
        title = f"Teklif reddedildi: {p['quote_number']}"
        body = (
            f"{who}, {p['quote_number']} numaralı teklifinizi reddetti. Gerekçe: {p.get('reason')}"
        )
    return [
        PlannedNotification(
            r,
            "quote_decided",
            title,
            body,
            "quote",
            str(p["quote_id"]),
            email=True,
            data={"decision": p["decision"]},
        )
        for r in _unique([_recipient(p.get("owner"))], {actor})
    ]


def _sale(kind: str):
    def build(p: dict) -> list[PlannedNotification]:
        actor_field = "created_by" if kind == "sale_completed" else "cancelled_by"
        actor = str((p.get(actor_field) or {}).get("user_id"))
        customer = (p.get("customer") or {}).get("display_name") or ""
        total = _money((p.get("totals") or {}).get("grand_total", 0))
        if kind == "sale_completed":
            title = f"Satış tamamlandı: {p['sale_number']}"
            body = f"{customer} için {total} tutarında satış yapıldı."
        else:
            title = f"Satış iptal edildi: {p['sale_number']}"
            body = f"{customer} satışı iptal edildi ({total}). Gerekçe: {p.get('reason')}"
        return [
            PlannedNotification(r, kind, title, body, "sale", str(p["sale_id"]), email=False)
            for r in _unique(
                [_recipient(p.get("owner")), _recipient(p.get("team_manager"))], {actor}
            )
        ]

    return build


def _report(kind: str):
    def build(p: dict) -> list[PlannedNotification]:
        if kind == "report_completed":
            title, body = (
                "Raporunuz hazır",
                f"{p.get('file_name')} indirilmeye hazır ({p.get('row_count')} satır).",
            )
            data = {"download_path": p.get("download_path")}
        else:
            title, body, data = "Rapor oluşturulamadı", str(p.get("error_message") or ""), {}
        return [
            PlannedNotification(
                r,
                kind,
                title,
                body,
                "report",
                str(p["request_id"]),
                email=kind == "report_completed",
                data=data,
            )
            for r in _unique([_recipient(p.get("requested_by"))], set())
        ]

    return build


def _task_overdue(p: dict) -> list[PlannedNotification]:
    related = p.get("related") or {}
    suffix = f" ({related['display_name']})" if related.get("display_name") else ""
    return [
        PlannedNotification(
            r,
            "task_overdue",
            f"Geciken görev: {p['title']}",
            f'"{p["title"]}"{suffix} görevinin son tarihi geçti.',
            "task",
            str(p["task_id"]),
            email=True,
            data={"due_at": p.get("due_at")},
        )
        for r in _unique([_recipient(p.get("assignee"))], set())
    ]


_BUILDERS = {
    "LeadAssigned": _lead_assigned,
    "QuoteApprovalRequested": _approval_requested,
    "QuoteDecided": _quote_decided,
    "SaleCompleted": _sale("sale_completed"),
    "SaleCancelled": _sale("sale_cancelled"),
    "ReportCompleted": _report("report_completed"),
    "ReportFailed": _report("report_failed"),
    "TaskOverdue": _task_overdue,
}
