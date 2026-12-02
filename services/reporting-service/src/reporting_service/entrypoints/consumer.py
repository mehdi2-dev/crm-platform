"""reporting-consumer: projeksiyon event'leri ve rapor talepleri (prefetch 1).

`python -m reporting_service.entrypoints.consumer`
"""

from __future__ import annotations

import logging
import threading

from crm_common.logging import configure_logging
from crm_common.runtime import install_stop_signals, start_heartbeat
from crm_messaging.consumer import Consumer, PermanentError
from crm_messaging.idempotency import IdempotentExecutor
from crm_messaging.topology import QUEUES
from reporting_service.adapters.outbound.jobs import SqlJobStore
from reporting_service.adapters.outbound.projections import SqlProjections
from reporting_service.application.use_cases import (
    PROJECTED_EVENTS,
    job_from_request,
    project_event,
)
from reporting_service.composition import Container
from reporting_service.config import get_settings

logger = logging.getLogger(__name__)
PROCESS = "reporting-consumer"


def handle(envelope, session) -> None:
    try:
        if envelope.event_type in PROJECTED_EVENTS:
            project_event(SqlProjections(session), envelope.event_type, envelope.payload)
        elif envelope.event_type == "ReportRequested":
            job = job_from_request(envelope.payload, envelope.correlation_id)
            if not SqlJobStore(session).enqueue(job):
                logger.info("Rapor işi zaten var", extra={"request_id": str(job.request_id)})
        else:
            raise PermanentError(f"Bilinmeyen event: {envelope.event_type}")
    except (KeyError, ValueError, TypeError) as exc:
        raise PermanentError(f"Event verisi eksik veya hatalı: {exc!r}") from exc


def main() -> None:
    settings = get_settings()
    configure_logging(PROCESS, settings.log_level)
    container = Container(settings)
    stop = install_stop_signals()
    start_heartbeat(settings.heartbeat_file, stop)
    threads = []
    for spec in (q for q in QUEUES if q.process == PROCESS):
        consumer = Consumer(spec, handle, IdempotentExecutor(container.session_factory, spec.name),
                            amqp_url=settings.amqp_url, prefetch=1)  # fmt: skip
        threads.append(threading.Thread(target=consumer.run, args=(stop,), name=spec.name))
    for thread in threads:
        thread.start()
    stop.wait()
    for thread in threads:
        thread.join(timeout=30)


if __name__ == "__main__":
    main()
