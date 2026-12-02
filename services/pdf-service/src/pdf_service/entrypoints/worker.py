"""pdf-worker: belge event'lerini tüketir (prefetch 1).

`python -m pdf_service.entrypoints.worker`
"""

from __future__ import annotations

import logging
import threading

from crm_common.logging import configure_logging
from crm_common.runtime import install_stop_signals, start_heartbeat
from crm_messaging.consumer import Consumer, PermanentError
from crm_messaging.idempotency import IdempotentExecutor
from crm_messaging.topology import QUEUES
from pdf_service.adapters.outbound.storage import SqlDocumentRepository
from pdf_service.application.use_cases import EVENT_DOCUMENTS, generate_document
from pdf_service.composition import Container
from pdf_service.config import get_settings

logger = logging.getLogger(__name__)
PROCESS = "pdf-worker"


def make_handler(container: Container):
    def handler(envelope, session) -> None:
        if envelope.event_type not in EVENT_DOCUMENTS:
            raise PermanentError(f"Bilinmeyen event: {envelope.event_type}")
        try:
            document = generate_document(
                SqlDocumentRepository(session), container.storage, container.renderer,
                event_type=envelope.event_type, payload=envelope.payload,
                message_id=envelope.message_id, correlation_id=envelope.correlation_id,
            )  # fmt: skip
        except (KeyError, ValueError, TypeError) as exc:
            raise PermanentError(f"Belge verisi eksik: {exc!r}") from exc
        if document:
            logger.info(
                "Belge üretildi", extra={"path": document.file_path, "bytes": document.file_size}
            )

    return handler


def main() -> None:
    settings = get_settings()
    configure_logging(PROCESS, settings.log_level)
    container = Container(settings)
    stop = install_stop_signals()
    start_heartbeat(settings.heartbeat_file, stop)
    handler = make_handler(container)
    threads = []
    for spec in (q for q in QUEUES if q.process == PROCESS):
        consumer = Consumer(spec, handler, IdempotentExecutor(container.session_factory, spec.name),
                            amqp_url=settings.amqp_url, prefetch=1)  # fmt: skip
        threads.append(threading.Thread(target=consumer.run, args=(stop,), name=spec.name))
    for thread in threads:
        thread.start()
    stop.wait()
    for thread in threads:
        thread.join(timeout=30)


if __name__ == "__main__":
    main()
