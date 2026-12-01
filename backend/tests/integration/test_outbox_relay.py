import json
from datetime import UTC, datetime

from sqlalchemy import text

from crm.modules.audit.facade import audit_logger_factory
from crm.platform.uow import SqlAlchemyUnitOfWork
from crm.shared.domain.events import DomainEvent
from crm_common.context import correlation_scope
from crm_messaging.envelope import CORRELATION_HEADER, Envelope
from crm_messaging.relay import OutboxRelay, RelayConfig


def write_event(session_factory, event_type="QuoteCreated", suffix=None, payload=None):
    with (
        correlation_scope("corr-123"),
        SqlAlchemyUnitOfWork(session_factory, audit_logger_factory) as uow,
    ):
        uow.events.publish(
            DomainEvent(
                event_type=event_type,
                aggregate_type="quote",
                aggregate_id="q-1",
                payload=payload or {"quote_id": "q-1"},
                occurred_at=datetime.now(UTC),
                routing_suffix=suffix,
            )
        )
        uow.commit()


def outbox_rows(engine):
    with engine.connect() as conn:
        return conn.execute(
            text("SELECT id, published_at, attempts, last_error, next_attempt_at FROM outbox")
        ).all()


def test_uncommitted_unit_of_work_writes_nothing(session_factory, engine):
    with SqlAlchemyUnitOfWork(session_factory, audit_logger_factory) as uow:
        uow.events.publish(
            DomainEvent(
                event_type="LeadAssigned",
                aggregate_type="lead",
                aggregate_id="l-1",
                payload={},
                occurred_at=datetime.now(UTC),
            )
        )
    assert outbox_rows(engine) == []


def test_relay_publishes_to_every_bound_queue_and_marks_row(
    engine, session_factory, amqp, amqp_url, get_one
):
    write_event(session_factory)
    relay = OutboxRelay(engine, RelayConfig(amqp_url=amqp_url, producer="crm"))
    assert relay.relay_once() == 1

    [row] = outbox_rows(engine)
    assert row.published_at is not None and row.attempts == 0
    for queue in ("pdf.quote-created", "reporting.quote-created"):
        props, body = get_one(amqp, queue)
        envelope = Envelope.from_body(body)
        assert envelope.message_id == row.id  # message_id = outbox.id (idempotency anahtarı)
        assert envelope.correlation_id == "corr-123"
        assert props.headers[CORRELATION_HEADER] == "corr-123"
        assert props.delivery_mode == 2
    assert relay.relay_once() == 0  # tekrar yayın yok
    relay._disconnect()


def test_quote_decided_routes_by_decision(engine, session_factory, amqp, amqp_url, get_one):
    write_event(session_factory, "QuoteDecided", "rejected", {"decision": "rejected"})
    relay = OutboxRelay(engine, RelayConfig(amqp_url=amqp_url, producer="crm"))
    relay.relay_once()
    relay._disconnect()
    assert get_one(amqp, "notification.quote-decided") is not None
    assert get_one(amqp, "pdf.quote-approved", timeout=1) is None  # PDF yalnızca onaylananı alır


def test_unroutable_message_is_not_marked_published(engine, session_factory, amqp_url):
    write_event(session_factory)
    with engine.begin() as conn:
        conn.execute(text("UPDATE outbox SET routing_key = 'nobody.listens'"))
    relay = OutboxRelay(engine, RelayConfig(amqp_url=amqp_url, producer="crm"))
    relay.relay_once()
    relay._disconnect()
    [row] = outbox_rows(engine)
    assert row.published_at is None
    assert row.attempts == 1
    assert row.last_error.startswith("returned: 312")


def test_broker_down_keeps_events_and_backs_off(engine, session_factory):
    """AC-04: RabbitMQ kapalıyken event kaybolmaz, yeniden denenmek üzere ertelenir."""
    write_event(session_factory)
    relay = OutboxRelay(
        engine, RelayConfig(amqp_url="amqp://crm:x@127.0.0.1:1/%2F", producer="crm")
    )
    relay.relay_once()
    [row] = outbox_rows(engine)
    assert row.published_at is None and row.attempts == 1
    with engine.connect() as conn:
        delay = conn.execute(
            text("SELECT extract(epoch FROM next_attempt_at - now()) FROM outbox")
        ).scalar_one()
    assert 0 < delay <= 1.5
    assert relay.relay_once() == 0  # backoff süresi dolmadan tekrar denenmez


def test_two_relays_never_publish_the_same_row(engine, session_factory, amqp, amqp_url, get_one):
    for _ in range(20):
        write_event(session_factory)
    import threading

    relays = [
        OutboxRelay(engine, RelayConfig(amqp_url=amqp_url, producer="crm", batch_size=5))
        for _ in range(2)
    ]

    def drain(relay):
        while relay.relay_once():
            pass

    threads = [threading.Thread(target=drain, args=(r,)) for r in relays]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for r in relays:
        r._disconnect()

    ids = []
    while (msg := get_one(amqp, "pdf.quote-created", timeout=1)) is not None:
        ids.append(json.loads(msg[1])["message_id"])
    assert len(ids) == 20 and len(set(ids)) == 20
