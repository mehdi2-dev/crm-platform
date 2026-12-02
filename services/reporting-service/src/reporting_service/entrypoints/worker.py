"""reporting-worker: rapor işlerini üretir ve kendi outbox'ını yayınlar (ADR-0014).

İki thread: iş döngüsü (+ dakikada bir takılan iş kurtarma ve 30 gün temizliği) ve outbox
relay'i (`ReportCompleted`/`ReportFailed`). `python -m reporting_service.entrypoints.worker`
"""

from __future__ import annotations

import logging
import threading
import time

from crm_common.logging import configure_logging
from crm_common.runtime import install_stop_signals, start_heartbeat
from crm_messaging.relay import OutboxRelay, RelayConfig
from reporting_service.composition import Container
from reporting_service.config import get_settings

logger = logging.getLogger(__name__)
PROCESS = "reporting-worker"
MAINTENANCE_EVERY = 60.0


def run_jobs(container: Container, stop: threading.Event, poll: float = 2.0) -> None:
    runner = container.runner
    next_maintenance = 0.0
    while not stop.is_set():
        try:
            if time.monotonic() >= next_maintenance:
                next_maintenance = time.monotonic() + MAINTENANCE_EVERY
                recovered, purged = runner.recover_stale(), runner.purge_expired()
                if recovered or purged:
                    logger.info("Bakım", extra={"recovered": recovered, "purged": purged})
            if not runner.run_once():
                stop.wait(poll)
        except Exception:
            logger.exception("Rapor döngüsü hata verdi")
            stop.wait(poll)


def main() -> None:
    settings = get_settings()
    configure_logging(PROCESS, settings.log_level)
    container = Container(settings)
    stop = install_stop_signals()
    start_heartbeat(settings.heartbeat_file, stop)
    relay = OutboxRelay(container.engine, RelayConfig(settings.amqp_url, producer="reporting"))
    threads = [
        threading.Thread(target=run_jobs, args=(container, stop), name="report-jobs"),
        threading.Thread(target=relay.run, args=(stop,), name="outbox-relay"),
    ]
    for thread in threads:
        thread.start()
    stop.wait()
    for thread in threads:
        thread.join(timeout=60)


if __name__ == "__main__":
    main()
