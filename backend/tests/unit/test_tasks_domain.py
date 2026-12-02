import uuid
from datetime import UTC, datetime, timedelta

import pytest

from crm.modules.tasks.domain.model import Task, TaskPriority, TaskSource, TaskStatus, TaskType
from crm.shared.domain.calendar import ISTANBUL, next_business_day_end
from crm.shared.domain.errors import Conflict


def ist(y, m, d, h, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=ISTANBUL)


@pytest.mark.parametrize(
    "moment,expected",
    [
        (ist(2026, 11, 30, 10), ist(2026, 12, 1, 18)),  # Pazartesi → Salı 18:00
        (ist(2026, 12, 4, 10), ist(2026, 12, 7, 18)),  # Cuma → Pazartesi
        (ist(2026, 12, 4, 23, 30), ist(2026, 12, 7, 18)),  # Cuma gece yarısına yakın
        (ist(2026, 12, 5, 9), ist(2026, 12, 7, 18)),  # Cumartesi → Pazartesi
        (ist(2026, 12, 6, 22), ist(2026, 12, 7, 18)),  # Pazar → Pazartesi
    ],
)
def test_next_business_day_end(moment, expected):
    result = next_business_day_end(moment.astimezone(UTC))
    assert result == expected
    assert result.tzinfo is UTC


def test_istanbul_date_used_not_utc_date():
    # UTC'de Pazartesi 22:30 = İstanbul'da Salı 01:30 → Çarşamba 18:00
    assert next_business_day_end(datetime(2026, 11, 30, 22, 30, tzinfo=UTC)) == ist(2026, 12, 2, 18)


NOW = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)


def task(source=TaskSource.MANUAL, due_offset_hours=-5):
    return Task(
        id=uuid.uuid4(),
        title="İlk arama: Kaya",
        type=TaskType.CALL,
        priority=TaskPriority.HIGH,
        status=TaskStatus.OPEN,
        due_at=NOW + timedelta(hours=due_offset_hours),
        assignee_id=uuid.uuid4(),
        team_id=uuid.uuid4(),
        source=source,
        created_at=NOW,
        updated_at=NOW,
        overdue_notified_at=NOW - timedelta(hours=1),
    )


def test_handover_of_first_call_task_gets_new_deadline_and_fresh_flag():
    """CRM-68: devralan kişi gecikmiş ama bildirimsiz bir görevle kalmamalı."""
    item = task(TaskSource.LEAD_ASSIGNED)
    new_owner = uuid.uuid4()
    item.reassign(new_owner, None, NOW)
    assert item.assignee_id == new_owner
    assert item.overdue_notified_at is None
    assert item.due_at == next_business_day_end(NOW) and not item.is_overdue(NOW)


def test_handover_of_manual_task_keeps_deadline_but_resets_flag():
    item = task(TaskSource.MANUAL)
    old_due = item.due_at
    item.reassign(uuid.uuid4(), None, NOW)
    assert item.due_at == old_due and item.is_overdue(NOW)
    assert item.overdue_notified_at is None  # yeni sahip bir kez bildirim alır


def test_reschedule_forward_resets_flag_backward_keeps_it():
    item = task()
    item.reschedule(NOW - timedelta(hours=6), NOW)
    assert item.overdue_notified_at is not None
    item.reschedule(NOW + timedelta(days=1), NOW)
    assert item.overdue_notified_at is None


def test_closed_tasks_are_final():
    item = task()
    item.complete(uuid.uuid4(), NOW)
    assert item.status is TaskStatus.DONE and item.completed_at == NOW
    with pytest.raises(Conflict) as exc:
        item.cancel(uuid.uuid4(), NOW)
    assert exc.value.code == "invalid_state_transition"
    with pytest.raises(Conflict) as exc:
        item.reschedule(NOW, NOW)
    assert exc.value.code == "resource_not_editable"
