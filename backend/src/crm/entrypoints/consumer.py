"""crm-consumer: CRM'in kendi kuyruklarını tüketir (ör. `crm.lead-assigned` → ilk arama görevi).

`python -m crm.entrypoints.consumer`
"""

from __future__ import annotations

import logging
import threading

from crm.composition import Container
from crm.config import get_settings
from crm_common.logging import configure_logging
from crm_common.runtime import install_stop_signals, start_heartbeat
from crm_messaging.consumer import Consumer
from crm_messaging.idempotency import IdempotentExecutor
from crm_messaging.topology import QUEUES

logger = logging.getLogger(__name__)
PROCESS = "crm-consumer"


def main() -> None:
    settings = get_settings()
    configure_logging(PROCESS, settings.log_level)
    container = Container(settings)
    stop = install_stop_signals()
    start_heartbeat(settings.heartbeat_file, stop)

    handlers = container.consumer_handlers()
    threads = []
    for spec in (q for q in QUEUES if q.process == PROCESS):
        handler = handlers.get(spec.name)
        if handler is None:
            logger.info("Handler henüz bağlı değil, kuyruk atlandı", extra={"queue": spec.name})
            continue
        consumer = Consumer(
            spec,
            handler,
            IdempotentExecutor(container.session_factory, spec.name),
            amqp_url=settings.amqp_url,
        )
        thread = threading.Thread(target=consumer.run, args=(stop,), name=spec.name)
        thread.start()
        threads.append(thread)
    stop.wait()
    for thread in threads:
        thread.join(timeout=15)


if __name__ == "__main__":
    main()
