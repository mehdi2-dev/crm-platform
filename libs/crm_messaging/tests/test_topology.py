from crm_messaging.topology import (
    DLQ_EXCHANGE,
    EVENTS_EXCHANGE,
    QUEUES,
    QUEUES_BY_NAME,
    RETRY_EXCHANGE,
    ROUTING_KEYS,
    declare_all,
    queue_arguments,
)


class RecordingChannel:
    def __init__(self):
        self.exchanges, self.queues, self.bindings = {}, {}, []

    def exchange_declare(self, exchange, exchange_type="direct", *, durable=False):
        self.exchanges[exchange] = (exchange_type, durable)

    def queue_declare(self, queue, *, durable=False, arguments=None):
        self.queues[queue] = arguments

    def queue_bind(self, queue, exchange, routing_key=None):
        self.bindings.append((queue, exchange, routing_key))


def test_queue_names_are_unique():
    assert len(QUEUES_BY_NAME) == len(QUEUES)


def test_every_event_has_at_least_one_consumer():
    bound = {key for q in QUEUES for key in q.bindings}
    for event, key in ROUTING_KEYS.items():
        if event == "QuoteDecided":
            assert {"quote.decided.*", "quote.decided.approved"} <= bound
        else:
            assert key in bound, event


def test_retry_chain_arguments():
    spec = QUEUES_BY_NAME["pdf.quote-created"]
    args = queue_arguments(spec)
    assert args[spec.name]["x-dead-letter-exchange"] == RETRY_EXCHANGE
    assert args[spec.name]["x-dead-letter-routing-key"] == spec.name
    assert args[spec.retry_queue]["x-message-ttl"] == 10_000
    assert args[spec.retry_queue]["x-dead-letter-exchange"] == ""
    assert all(a["x-queue-type"] == "quorum" for a in args.values())
    assert args[spec.dlq]["x-delivery-limit"] == -1  # listeleme DLQ'dan mesaj düşürmesin


def test_declare_all_builds_triplet_for_every_queue():
    ch = RecordingChannel()
    declare_all(ch)
    assert ch.exchanges[EVENTS_EXCHANGE] == ("topic", True)
    assert len(ch.queues) == 3 * len(QUEUES)
    assert ("pdf.quote-approved", EVENTS_EXCHANGE, "quote.decided.approved") in ch.bindings
    assert ("pdf.quote-approved.dlq", DLQ_EXCHANGE, "pdf.quote-approved") in ch.bindings
