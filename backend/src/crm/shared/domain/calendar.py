"""İş takvimi (is-kurallari §11): Europe/Istanbul, Pazartesi–Cuma; resmi tatiller dikkate
alınmaz (onay paketi §6, karar 5)."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

ISTANBUL = ZoneInfo("Europe/Istanbul")
END_OF_DAY = time(18, 0)


def next_business_day_end(moment: datetime) -> datetime:
    """Verilen andan sonraki ilk iş gününün 18:00'i (İstanbul), UTC olarak.
    Pazartesi 10:00 → Salı 18:00; Cuma 10:00 → Pazartesi 18:00; Cumartesi → Pazartesi 18:00."""
    day = moment.astimezone(ISTANBUL).date() + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return datetime.combine(day, END_OF_DAY, tzinfo=ISTANBUL).astimezone(UTC)
