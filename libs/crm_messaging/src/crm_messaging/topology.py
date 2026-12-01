"""RabbitMQ topolojisinin tek tanımı (events.md §4).

Relay'ler ve consumer'lar idempotent olarak declare eder.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

EVENTS_EXCHANGE = "crm.events"
RETRY_EXCHANGE = "crm.retry"
DLQ_EXCHANGE = "crm.dlq"
PDF_RPC_EXCHANGE = "pdf.rpc"

RETRY_DELAY_MS = 10_000
MAX_ATTEMPTS = 3
QUORUM_DELIVERY_LIMIT = 5

# Event → routing key. `QuoteDecided`ın routing key'i karara göre sonek alır (ADR-0027).
ROUTING_KEYS: dict[str, str] = {
    "LeadAssigned": "lead.assigned",
    "QuoteCreated": "quote.created",
    "QuoteRevised": "quote.revised",
    "QuoteApprovalRequested": "quote.approval_requested",
    "QuoteDecided": "quote.decided",
    "SaleCompleted": "sale.completed",
    "SaleCancelled": "sale.cancelled",
    "ReportRequested": "report.requested",
    "ReportCompleted": "report.completed",
    "ReportFailed": "report.failed",
    "TaskOverdue": "task.overdue",
}


@dataclass(frozen=True, slots=True)
class QueueSpec:
    name: str
    process: str
    bindings: tuple[str, ...]

    @property
    def retry_queue(self) -> str:
        return f"{self.name}.retry"

    @property
    def dlq(self) -> str:
        return f"{self.name}.dlq"


def _q(name: str, process: str, *bindings: str) -> QueueSpec:
    return QueueSpec(name, process, bindings)


QUEUES: tuple[QueueSpec, ...] = (
    _q("crm.lead-assigned", "crm-consumer", "lead.assigned"),
    _q("crm.report-completed", "crm-consumer", "report.completed"),
    _q("crm.report-failed", "crm-consumer", "report.failed"),
    _q("notification.lead-assigned", "notification-worker", "lead.assigned"),
    _q("notification.quote-approval-requested", "notification-worker", "quote.approval_requested"),
    _q("notification.quote-decided", "notification-worker", "quote.decided.*"),
    _q("notification.sale-completed", "notification-worker", "sale.completed"),
    _q("notification.sale-cancelled", "notification-worker", "sale.cancelled"),
    _q("notification.report-completed", "notification-worker", "report.completed"),
    _q("notification.report-failed", "notification-worker", "report.failed"),
    _q("notification.task-overdue", "notification-worker", "task.overdue"),
    _q("pdf.quote-created", "pdf-worker", "quote.created"),
    _q("pdf.quote-revised", "pdf-worker", "quote.revised"),
    _q("pdf.quote-approved", "pdf-worker", "quote.decided.approved"),
    _q("pdf.sale-completed", "pdf-worker", "sale.completed"),
    _q("reporting.quote-created", "reporting-consumer", "quote.created"),
    _q("reporting.quote-revised", "reporting-consumer", "quote.revised"),
    _q("reporting.sale-completed", "reporting-consumer", "sale.completed"),
    _q("reporting.sale-cancelled", "reporting-consumer", "sale.cancelled"),
    _q("reporting.report-requested", "reporting-consumer", "report.requested"),
)
QUEUES_BY_NAME = {q.name: q for q in QUEUES}


class DeclaringChannel(Protocol):
    def exchange_declare(
        self, exchange: str, exchange_type: str = ..., *, durable: bool = ...
    ) -> object: ...
    def queue_declare(
        self, queue: str, *, durable: bool = ..., arguments: dict | None = ...
    ) -> object: ...
    def queue_bind(self, queue: str, exchange: str, routing_key: str | None = ...) -> object: ...


def queue_arguments(spec: QueueSpec) -> dict[str, dict]:
    """Kuyruk üçlüsünün argümanları: ana kuyruk, retry (TTL) ve DLQ."""
    return {
        spec.name: {
            "x-queue-type": "quorum",
            "x-dead-letter-exchange": RETRY_EXCHANGE,
            "x-dead-letter-routing-key": spec.name,
            "x-delivery-limit": QUORUM_DELIVERY_LIMIT,
        },
        spec.retry_queue: {
            "x-queue-type": "quorum",
            "x-message-ttl": RETRY_DELAY_MS,
            "x-dead-letter-exchange": "",
            "x-dead-letter-routing-key": spec.name,
        },
        # RabbitMQ 4 quorum kuyruklarında varsayılan teslim sınırı 20'dir ve DLX'siz kuyrukta
        # sınırı aşan mesaj silinir. DLQ'da mesajlar listelenirken (ack'siz okuma) geri döndüğü
        # için sınır kaldırılır; aksi halde 20 listelemeden sonra kayıp olur.
        spec.dlq: {"x-queue-type": "quorum", "x-delivery-limit": -1},
    }


def declare_exchanges(channel: DeclaringChannel) -> None:
    channel.exchange_declare(EVENTS_EXCHANGE, "topic", durable=True)
    channel.exchange_declare(RETRY_EXCHANGE, "direct", durable=True)
    channel.exchange_declare(DLQ_EXCHANGE, "direct", durable=True)
    channel.exchange_declare(PDF_RPC_EXCHANGE, "direct", durable=True)


def declare_queue(channel: DeclaringChannel, spec: QueueSpec) -> None:
    args = queue_arguments(spec)
    channel.queue_declare(spec.name, durable=True, arguments=args[spec.name])
    for key in spec.bindings:
        channel.queue_bind(spec.name, EVENTS_EXCHANGE, routing_key=key)
    channel.queue_declare(spec.retry_queue, durable=True, arguments=args[spec.retry_queue])
    channel.queue_bind(spec.retry_queue, RETRY_EXCHANGE, routing_key=spec.name)
    channel.queue_declare(spec.dlq, durable=True, arguments=args[spec.dlq])
    channel.queue_bind(spec.dlq, DLQ_EXCHANGE, routing_key=spec.name)


def declare_all(channel: DeclaringChannel) -> None:
    """Tüm topolojiyi kurar. Relay başlangıçta çağırır; tüketici hiç çalışmamış olsa da
    kuyruğu vardır ve mesajlar birikir (AC-06)."""
    declare_exchanges(channel)
    for spec in QUEUES:
        declare_queue(channel, spec)
