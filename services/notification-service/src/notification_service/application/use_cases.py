"""Bildirim use case'leri: event işleme, listeleme, okundu işaretleme, e-posta gönderimi."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol

from notification_service.domain.rules import PlannedNotification, plan

MAX_EMAIL_ATTEMPTS = 5


@dataclass(frozen=True, slots=True)
class StoredNotification:
    id: uuid.UUID
    recipient_user_id: uuid.UUID
    type: str
    title: str
    body: str
    entity_type: str
    entity_id: str
    data: dict[str, Any] | None
    read_at: datetime | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class PendingEmail:
    id: uuid.UUID
    recipient_email: str
    subject: str
    body_text: str
    attempts: int


class NotificationStore(Protocol):
    def add(
        self,
        planned: PlannedNotification,
        *,
        message_id: uuid.UUID,
        correlation_id: str | None,
        now: datetime,
    ) -> StoredNotification | None:
        """Kaydeder; aynı (mesaj, alıcı) daha önce yazıldıysa None döner (idempotent)."""
        ...

    def add_email(
        self,
        notification: StoredNotification,
        planned: PlannedNotification,
        *,
        message_id: uuid.UUID,
        now: datetime,
    ) -> None: ...
    def list(
        self, user_id: uuid.UUID, unread_only: bool, page: int, page_size: int
    ) -> tuple[list[StoredNotification], int]: ...
    def unread_count(self, user_id: uuid.UUID) -> int: ...
    def mark_read(self, user_id: uuid.UUID, notification_id: uuid.UUID, now: datetime) -> bool: ...
    def mark_all_read(self, user_id: uuid.UUID, now: datetime) -> int: ...
    def claim_emails(self, now: datetime, limit: int) -> list[PendingEmail]: ...
    def email_sent(self, email_id: uuid.UUID, now: datetime) -> None: ...
    def email_failed(
        self, email_id: uuid.UUID, error: str, next_attempt_at: datetime | None
    ) -> None: ...


class Pusher(Protocol):
    def push(self, user_id: uuid.UUID, message: dict[str, Any]) -> None:
        """En iyi çaba: anlık iletim (WebSocket). Hata yutulur; doğruluk kaynağı DB'dir."""
        ...


class Mailer(Protocol):
    def send(self, to: str, subject: str, body: str) -> None: ...


def as_message(n: StoredNotification) -> dict[str, Any]:
    return {
        "id": str(n.id),
        "type": n.type,
        "title": n.title,
        "body": n.body,
        "entity_type": n.entity_type,
        "entity_id": n.entity_id,
        "data": n.data or {},
        "read_at": n.read_at.isoformat() if n.read_at else None,
        "created_at": n.created_at.isoformat(),
    }


def handle_event(
    store: NotificationStore,
    *,
    event_type: str,
    payload: dict[str, Any],
    message_id: uuid.UUID,
    correlation_id: str | None,
    now: datetime,
    after_commit: Callable[[Callable[[], None]], None],
    pusher: Pusher,
) -> int:
    """Event'ten bildirimleri ve bekleyen e-postaları yazar (consumer'ın transaction'ında).
    WebSocket push'u commit'ten sonraya bırakılır: commit olmayan bildirim gösterilmez."""
    created = 0
    for planned in plan(event_type, payload):
        stored = store.add(planned, message_id=message_id, correlation_id=correlation_id, now=now)
        if stored is None:
            continue
        created += 1
        if planned.email and planned.recipient.email:
            store.add_email(stored, planned, message_id=message_id, now=now)
        message = {"type": "notification", "data": as_message(stored)}
        after_commit(lambda s=stored, m=message: pusher.push(s.recipient_user_id, m))
    return created


def send_pending_emails(
    store: NotificationStore, mailer: Mailer, now: datetime, limit: int = 20
) -> int:
    """SMTP hatasında üstel bekleme ile en fazla 5 deneme, sonra `failed` (events.md §5.2).
    Gönderim ile `sent` işaretlemesi arasında çökme olursa e-posta bir kez daha gidebilir."""
    sent = 0
    for email in store.claim_emails(now, limit):
        try:
            mailer.send(email.recipient_email, email.subject, email.body_text)
        except Exception as exc:  # noqa: BLE001 - her hata bir deneme sayılır
            attempts = email.attempts + 1
            retry = (
                now + timedelta(seconds=min(300, 2**attempts * 5))
                if attempts < MAX_EMAIL_ATTEMPTS
                else None
            )
            store.email_failed(email.id, f"{type(exc).__name__}: {exc}"[:1000], retry)
            continue
        store.email_sent(email.id, now)
        sent += 1
    return sent
