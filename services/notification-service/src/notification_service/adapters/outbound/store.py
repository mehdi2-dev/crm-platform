from __future__ import annotations

import html
import uuid
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from notification_service.adapters.outbound.models import email_deliveries, notifications
from notification_service.application.use_cases import PendingEmail, StoredNotification
from notification_service.domain.rules import PlannedNotification


def _stored(row) -> StoredNotification:
    return StoredNotification(
        row.id,
        row.recipient_user_id,
        row.type,
        row.title,
        row.body,
        row.entity_type,
        row.entity_id,
        row.data,
        row.read_at,
        row.created_at,
    )


class SqlNotificationStore:
    def __init__(self, session: Session) -> None:
        self._s = session

    def add(
        self, planned: PlannedNotification, *, message_id, correlation_id, now
    ) -> StoredNotification | None:
        row = self._s.execute(
            insert(notifications)
            .values(
                id=uuid.uuid4(),
                recipient_user_id=uuid.UUID(planned.recipient.user_id),
                type=planned.type,
                title=planned.title[:200],
                body=planned.body,
                entity_type=planned.entity_type,
                entity_id=planned.entity_id,
                data=planned.data or None,
                source_message_id=message_id,
                correlation_id=correlation_id,
                created_at=now,
            )
            .on_conflict_do_nothing(constraint="uq_notifications_message_recipient")
            .returning(notifications)
        ).first()
        return _stored(row) if row else None

    def add_email(
        self, notification: StoredNotification, planned: PlannedNotification, *, message_id, now
    ) -> None:
        greeting = (
            f"Merhaba {planned.recipient.full_name}," if planned.recipient.full_name else "Merhaba,"
        )
        text_body = f"{greeting}\n\n{planned.body}\n\nCRM Platformu"
        html_body = (
            f"<p>{html.escape(greeting)}</p><p>{html.escape(planned.body)}</p><p>CRM Platformu</p>"
        )
        self._s.execute(
            insert(email_deliveries)
            .values(
                id=uuid.uuid4(),
                notification_id=notification.id,
                source_message_id=message_id,
                recipient_user_id=notification.recipient_user_id,
                recipient_email=planned.recipient.email,
                subject=planned.title[:200],
                body_text=text_body,
                body_html=html_body,
                next_attempt_at=now,
                created_at=now,
            )
            .on_conflict_do_nothing(constraint="uq_email_deliveries_message_recipient")
        )

    def list(self, user_id, unread_only, page, page_size):
        query = select(notifications).where(notifications.c.recipient_user_id == user_id)
        if unread_only:
            query = query.where(notifications.c.read_at.is_(None))
        total = self._s.scalar(select(func.count()).select_from(query.subquery())) or 0
        rows = self._s.execute(
            query.order_by(notifications.c.created_at.desc(), notifications.c.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return [_stored(r) for r in rows], total

    def unread_count(self, user_id) -> int:
        query = select(func.count()).where(
            notifications.c.recipient_user_id == user_id, notifications.c.read_at.is_(None)
        )
        return self._s.scalar(query) or 0

    def mark_read(self, user_id, notification_id, now) -> bool:
        """Yalnızca kendi bildirimi; zaten okunmuşsa da başarılı sayılır."""
        exists = self._s.scalar(
            select(notifications.c.id).where(
                notifications.c.id == notification_id, notifications.c.recipient_user_id == user_id
            )
        )
        if exists is None:
            return False
        self._s.execute(
            update(notifications)
            .where(notifications.c.id == notification_id, notifications.c.read_at.is_(None))
            .values(read_at=now)
        )
        return True

    def mark_all_read(self, user_id, now) -> int:
        result = self._s.execute(
            update(notifications)
            .where(notifications.c.recipient_user_id == user_id, notifications.c.read_at.is_(None))
            .values(read_at=now)
        )
        return result.rowcount

    def claim_emails(self, now, limit) -> list[PendingEmail]:
        rows = self._s.execute(
            select(email_deliveries)
            .where(
                email_deliveries.c.status == "pending", email_deliveries.c.next_attempt_at <= now
            )
            .order_by(email_deliveries.c.next_attempt_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        return [
            PendingEmail(r.id, r.recipient_email, r.subject, r.body_text, r.attempts) for r in rows
        ]

    def email_sent(self, email_id, now) -> None:
        self._s.execute(
            update(email_deliveries)
            .where(email_deliveries.c.id == email_id)
            .values(status="sent", sent_at=now, attempts=email_deliveries.c.attempts + 1)
        )

    def email_failed(self, email_id, error, next_attempt_at: datetime | None) -> None:
        values = {"attempts": email_deliveries.c.attempts + 1, "last_error": error}
        values |= {"next_attempt_at": next_attempt_at} if next_attempt_at else {"status": "failed"}
        self._s.execute(
            update(email_deliveries).where(email_deliveries.c.id == email_id).values(**values)
        )
