"""notification-worker: event kuyruklarını tüketir ve bekleyen e-postaları gönderir.

`python -m notification_service.entrypoints.worker`
"""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime

from crm_common.logging import configure_logging
from crm_common.runtime import install_stop_signals, start_heartbeat
from crm_messaging.consumer import Consumer, PermanentError
from crm_messaging.idempotency import IdempotentExecutor
from crm_messaging.topology import QUEUES
from notification_service.adapters.outbound.store import SqlNotificationStore
from notification_service.application.use_cases import handle_event, send_pending_emails
from notification_service.composition import Container, register_after_commit
from notification_service.config import get_settings
from notification_service.domain.rules import UnknownEvent

logger = logging.getLogger(__name__)
PROCESS = "notification-worker"


def make_handler(container: Container):
    def handler(envelope, session) -> None:
        try:
            handle_event(
                SqlNotificationStore(session),
                event_type=envelope.event_type,
                payload=envelope.payload,
                message_id=envelope.message_id,
                correlation_id=envelope.correlation_id,
                now=datetime.now(UTC),
                after_commit=register_after_commit(session),
                pusher=container.pusher,
            )
        except (UnknownEvent, KeyError) as exc:
            raise PermanentError(f"Bildirim üretilemedi: {exc!r}") from exc

    return handler


def email_loop(container: Container, stop: threading.Event, interval: float = 2.0) -> None:
    while not stop.is_set():
        try:
            with container.session_factory() as session, session.begin():
                sent = send_pending_emails(
                    SqlNotificationStore(session), container.mailer, datetime.now(UTC)
                )
            if sent:
                logger.info("E-posta gönderildi", extra={"count": sent})
        except Exception:
            logger.exception("E-posta döngüsü hata verdi")
        stop.wait(interval)


def main() -> None:
    settings = get_settings()
    configure_logging(PROCESS, settings.log_level)
    container = Container(settings)
    stop = install_stop_signals()
    start_heartbeat(settings.heartbeat_file, stop)
    handler = make_handler(container)
    threads = [threading.Thread(target=email_loop, args=(container, stop), name="email-sender")]
    for spec in (q for q in QUEUES if q.process == PROCESS):
        consumer = Consumer(
            spec,
            handler,
            IdempotentExecutor(container.session_factory, spec.name),
            amqp_url=settings.amqp_url,
        )
        threads.append(threading.Thread(target=consumer.run, args=(stop,), name=spec.name))
    for thread in threads:
        thread.start()
    stop.wait()
    for thread in threads:
        thread.join(timeout=15)


if __name__ == "__main__":
    main()
