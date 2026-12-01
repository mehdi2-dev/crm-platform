import threading
import time
import uuid

import pytest
from sqlalchemy import text

from crm_messaging.consumer import Consumer, PermanentError
from crm_messaging.envelope import Envelope
from crm_messaging.idempotency import IdempotentExecutor
from crm_messaging.publisher import ConfirmingPublisher, OutgoingMessage
from crm_messaging.topology import EVENTS_EXCHANGE, QUEUES_BY_NAME

SPEC = QUEUES_BY_NAME["crm.lead-assigned"]


@pytest.fixture
def run_consumer(session_factory, amqp, amqp_url):
    stops = []

    def start(handler):
        consumer = Consumer(
            SPEC, handler, IdempotentExecutor(session_factory, SPEC.name), amqp_url=amqp_url
        )
        stop = threading.Event()
        thread = threading.Thread(target=consumer.run, args=(stop,), daemon=True)
        thread.start()
        assert consumer.ready.wait(10)
        stops.append((stop, thread))
        return consumer

    yield start
    for stop, thread in stops:
        stop.set()
        thread.join(10)


def publish(amqp, envelope=None, body=None):
    envelope = envelope or Envelope(event_type="LeadAssigned", payload={"n": 1}, producer="crm")
    error = ConfirmingPublisher(amqp).publish(
        OutgoingMessage(
            str(envelope.message_id),
            EVENTS_EXCHANGE,
            "lead.assigned",
            body or envelope.to_body(),
            envelope.properties(),
        )
    )
    assert error is None
    return envelope


def wait_until(predicate, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.1)
    return False


def test_same_message_twice_is_processed_once(run_consumer, amqp, engine):
    """AC-05: aynı mesaj tekrar gelse de iş bir kez yapılır."""
    calls = []
    run_consumer(lambda env, session: calls.append(env.message_id))
    envelope = publish(amqp)
    publish(amqp, envelope)
    assert wait_until(lambda: len(calls) == 1)
    time.sleep(1)
    assert len(calls) == 1
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT consumer, event_type FROM processed_messages")).all()
    assert rows == [("crm.lead-assigned", "LeadAssigned")]


def test_handler_failure_rolls_back_idempotency_record(run_consumer, amqp, engine, get_one):
    attempts = []

    def flaky(env, session):
        attempts.append(time.monotonic())
        if len(attempts) == 1:
            raise RuntimeError("geçici")

    run_consumer(flaky)
    publish(amqp)
    assert wait_until(lambda: len(attempts) == 2, timeout=20)  # 10 sn retry kuyruğu
    assert attempts[1] - attempts[0] >= 9
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM processed_messages")).scalar_one() == 1


def test_permanent_error_goes_straight_to_dlq(run_consumer, amqp, get_one):
    calls = []

    def reject(env, session):
        calls.append(1)
        raise PermanentError("bilinmeyen alan")

    run_consumer(reject)
    envelope = publish(amqp)
    message = get_one(amqp, SPEC.dlq, timeout=10)
    assert message is not None and len(calls) == 1
    props, _ = message
    assert props.message_id == str(envelope.message_id)
    assert props.headers["x-error-type"] == "permanent"
    assert props.headers["x-attempts"] == 1


def test_broken_envelope_goes_to_dlq_without_calling_handler(run_consumer, amqp, get_one):
    calls = []
    run_consumer(lambda env, session: calls.append(1))
    publish(amqp, body=b"not json")
    message = get_one(amqp, SPEC.dlq, timeout=10)
    assert message is not None and calls == []
    assert message[0].headers["x-error-class"] == "EnvelopeError"


@pytest.mark.slow
def test_retries_three_times_then_dead_letters(run_consumer, amqp, get_one):
    """events.md §5.2: 3 deneme (2 retry × 10 sn), sonra DLQ (AC-07)."""
    calls = []

    def always_fail(env, session):
        calls.append(1)
        raise RuntimeError("hep hata")

    run_consumer(always_fail)
    envelope = publish(
        amqp,
        Envelope(event_type="LeadAssigned", payload={}, producer="crm", message_id=uuid.uuid4()),
    )
    message = get_one(amqp, SPEC.dlq, timeout=35)
    assert message is not None
    props, _ = message
    assert len(calls) == 3
    assert props.message_id == str(envelope.message_id)
    assert props.headers["x-error-type"] == "retries_exhausted"
    assert props.headers["x-attempts"] == 3
    assert props.headers["x-original-queue"] == SPEC.name
