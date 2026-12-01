import pytest

from crm_messaging import dlq_cli
from crm_messaging.envelope import Envelope
from crm_messaging.publisher import ConfirmingPublisher, OutgoingMessage
from crm_messaging.topology import DLQ_EXCHANGE

QUEUE = "pdf.quote-created"


def put_in_dlq(amqp) -> Envelope:
    envelope = Envelope(event_type="QuoteCreated", payload={}, producer="crm")
    props = envelope.properties()
    props.headers.update({"x-error-type": "permanent", "x-attempts": 1, "x-death": [{}]})
    assert (
        ConfirmingPublisher(amqp).publish(
            OutgoingMessage("k", DLQ_EXCHANGE, QUEUE, envelope.to_body(), props)
        )
        is None
    )
    return envelope


def count(amqp, queue, expected=None, timeout=3.0):
    """Kuyruktaki hazır mesaj sayısı. CLI kanalı kapatınca ack'lenmeyen mesajlar kuyruğa
    asenkron döner; beklenen değer verilirse kısa süre ona ulaşmasını bekler."""
    import time

    deadline = time.monotonic() + timeout
    while True:
        ch = amqp.channel()
        try:
            value = ch.queue_declare(queue, passive=True).method.message_count
        finally:
            ch.close()
        if expected is None or value == expected or time.monotonic() > deadline:
            return value
        time.sleep(0.05)


def test_listing_many_times_never_loses_dlq_messages(amqp, amqp_url, capsys):
    """Liste mesajı ack'lemez; quorum kuyruğun teslim sınırı DLQ'da mesaj düşürmemeli."""
    envelope = put_in_dlq(amqp)
    for _ in range(25):
        assert dlq_cli.main(["--amqp-url", amqp_url, "list", QUEUE]) == 0
    assert str(envelope.message_id) in capsys.readouterr().out
    assert count(amqp, f"{QUEUE}.dlq", expected=1) == 1


def test_replay_sends_only_to_original_queue_with_clean_headers(amqp, amqp_url, get_one):
    envelope = put_in_dlq(amqp)
    code = dlq_cli.main(
        ["--amqp-url", amqp_url, "replay", QUEUE, "--message-id", str(envelope.message_id)]
    )
    assert code == 0
    props, body = get_one(amqp, QUEUE)
    assert Envelope.from_body(body).message_id == envelope.message_id
    assert "x-error-type" not in props.headers and "x-death" not in props.headers
    assert count(amqp, f"{QUEUE}.dlq", expected=0) == 0
    assert count(amqp, "reporting.quote-created") == 0  # diğer tüketicilere gitmez


def test_purge_removes_one_message(amqp, amqp_url):
    envelope = put_in_dlq(amqp)
    put_in_dlq(amqp)
    assert (
        dlq_cli.main(
            ["--amqp-url", amqp_url, "purge", QUEUE, "--message-id", str(envelope.message_id)]
        )
        == 0
    )
    assert count(amqp, f"{QUEUE}.dlq", expected=1) == 1


def test_unknown_queue_is_refused(amqp_url):
    with pytest.raises(SystemExit):
        dlq_cli.main(["--amqp-url", amqp_url, "list", "nope"])
