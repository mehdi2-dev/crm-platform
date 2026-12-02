"""`tasks` modülünün diğer modüllere açılan tek girişi: devirde görev aktarımı ve dönüştürmede
görev/görüşme/notların müşteriye bağlanması (leads ve customers'ın `OpenWorkTransfer` portu)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime

from sqlalchemy.orm import Session

from crm.modules.tasks.adapters.outbound.sql import SqlTaskRepository


class OpenTaskTransfer:
    def __init__(self, session: Session, now: Callable[[], datetime]) -> None:
        self._repo = SqlTaskRepository(session)
        self._now = now

    def transfer(
        self,
        *,
        lead_id: uuid.UUID | None = None,
        customer_id: uuid.UUID | None = None,
        new_owner_id: uuid.UUID,
        new_team_id: uuid.UUID | None,
    ) -> int:
        """Kayda bağlı açık görevler yeni sahibe geçer; gecikme işareti sıfırlanır, ilk arama
        görevinin son tarihi yeni atanma anına göre yenilenir (is-kurallari §7, CRM-68)."""
        now = self._now()
        moved = 0
        for task in self._repo.open_for(lead_id=lead_id, customer_id=customer_id):
            task.reassign(new_owner_id, new_team_id, now)
            moved += 1
        return moved

    def relink_to_customer(self, lead_id: uuid.UUID, customer_id: uuid.UUID) -> None:
        self._repo.link_lead_to_customer(lead_id, customer_id)


def move_open_tasks(session: Session, assignee_id: uuid.UUID, team_id: uuid.UUID | None) -> int:
    """Kullanıcının ekibi değişince açık görevlerinin `team_id`'si taşınır (EK-12)."""
    from sqlalchemy import update

    from crm.modules.tasks.adapters.outbound.models import tasks

    result = session.execute(
        update(tasks)
        .where(tasks.c.assignee_id == assignee_id, tasks.c.status == "open")
        .values(team_id=team_id)
    )
    return result.rowcount
