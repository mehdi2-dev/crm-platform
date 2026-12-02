"""crm-scheduler: zamanlanmış işler (ADR-0017). `python -m crm.entrypoints.scheduler`

Her job kendi transaction'ında `pg_try_advisory_xact_lock` alır; alamazsa o turu atlar.
Böylece container çoğaltılsa da her job tek bir yerde çalışır. Job'lar ayrıca idempotenttir.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime

from apscheduler.schedulers.blocking import BlockingScheduler
from sqlalchemy import Connection, Engine, text

from crm.composition import Container
from crm.config import get_settings
from crm_common.context import correlation_scope
from crm_common.logging import configure_logging
from crm_common.runtime import install_stop_signals, start_heartbeat

logger = logging.getLogger(__name__)
Job = Callable[[Connection], int]

# Advisory lock kimlikleri sabittir; yeni job yeni bir sayı alır.
LOCK_CLEANUP_OUTBOX = 1001
LOCK_CLEANUP_PROCESSED = 1002
LOCK_EXPIRE_QUOTES = 1003
LOCK_DETECT_OVERDUE = 1004


def cleanup_outbox(conn: Connection) -> int:
    """Yayınlanmış ve 7 günden eski outbox kayıtlarını siler."""
    result = conn.execute(text("DELETE FROM outbox WHERE published_at < now() - interval '7 days'"))
    return result.rowcount


def cleanup_processed_messages(conn: Connection) -> int:
    """30 günden eski idempotency kayıtlarını siler."""
    result = conn.execute(
        text("DELETE FROM processed_messages WHERE processed_at < now() - interval '30 days'")
    )
    return result.rowcount


def run_locked(engine: Engine, lock_id: int, name: str, job: Job) -> bool:
    """Job'u advisory lock altında çalıştırır. Kilit alınamazsa `False` döner."""
    with correlation_scope(None), engine.begin() as conn:
        locked = conn.execute(text("SELECT pg_try_advisory_xact_lock(:id)"), {"id": lock_id})
        if not locked.scalar_one():
            logger.info("Job başka bir instance'ta çalışıyor, tur atlandı", extra={"job": name})
            return False
        started = datetime.now(UTC)
        affected = job(conn)
        logger.info(
            "Job tamamlandı",
            extra={
                "job": name,
                "affected": affected,
                "duration_ms": int((datetime.now(UTC) - started).total_seconds() * 1000),
            },
        )
        return True


def expire_quotes_job(container: Container) -> Job:
    """Süresi dolan açık teklifler `expired` olur (is-kurallari §2). Teklifler kendi
    transaction'ında güncellenir; advisory lock yalnızca tek instance'ın çalışmasını sağlar."""

    def job(_: Connection) -> int:
        return container.quotes.expire_due()

    return job


def detect_overdue_job(container: Container) -> Job:
    """Gecikmiş görev başına bir kez `TaskOverdue` (is-kurallari §7)."""

    def job(_: Connection) -> int:
        return container.detect_overdue_tasks()

    return job


JOBS: list[tuple[str, int, Job, dict]] = [
    ("cleanup_outbox", LOCK_CLEANUP_OUTBOX, cleanup_outbox, {"hours": 1}),
    (
        "cleanup_processed_messages",
        LOCK_CLEANUP_PROCESSED,
        cleanup_processed_messages,
        {"hours": 1},
    ),
]


def main() -> None:
    settings = get_settings()
    configure_logging("crm-scheduler", settings.log_level)
    container = Container(settings)
    stop = install_stop_signals()
    start_heartbeat(settings.heartbeat_file, stop)

    scheduler = BlockingScheduler(timezone=UTC)
    jobs = JOBS + [
        ("expire_quotes", LOCK_EXPIRE_QUOTES, expire_quotes_job(container), {"minutes": 15})
    ]
    for name, lock_id, job, trigger in jobs:
        scheduler.add_job(
            run_locked,
            "interval",
            args=(container.engine, lock_id, name, job),
            id=name,
            max_instances=1,
            coalesce=True,
            **trigger,
        )

    threading.Thread(
        target=lambda: (stop.wait(), scheduler.shutdown(wait=False)), daemon=True
    ).start()
    logger.info("Scheduler başladı", extra={"jobs": [j[0] for j in jobs]})
    scheduler.start()


if __name__ == "__main__":
    main()
