"""crm-outbox-relay: outbox'taki event'leri RabbitMQ'ya yayınlar.

`python -m crm.entrypoints.outbox_relay`
"""

from __future__ import annotations

from crm.composition import Container
from crm.config import get_settings
from crm_common.logging import configure_logging
from crm_common.runtime import install_stop_signals, start_heartbeat
from crm_messaging.relay import OutboxRelay, RelayConfig


def main() -> None:
    settings = get_settings()
    configure_logging("crm-outbox-relay", settings.log_level)
    container = Container(settings)
    stop = install_stop_signals()
    start_heartbeat(settings.heartbeat_file, stop)
    OutboxRelay(container.engine, RelayConfig(amqp_url=settings.amqp_url, producer="crm")).run(stop)


if __name__ == "__main__":
    main()
