import json
import uuid
from datetime import UTC, datetime

import pytest

from crm_messaging.envelope import CORRELATION_HEADER, Envelope, EnvelopeError


def test_body_roundtrip_keeps_all_fields():
    env = Envelope(
        event_type="LeadAssigned",
        payload={"lead_id": "x"},
        producer="crm",
        occurred_at=datetime(2026, 12, 1, 7, 15, tzinfo=UTC),
        correlation_id="abc",
    )
    parsed = Envelope.from_body(env.to_body())
    assert parsed == env
    assert json.loads(env.to_body())["occurred_at"] == "2026-12-01T07:15:00Z"


def test_properties_carry_tracing_in_header_not_amqp_correlation_id():
    env = Envelope(event_type="TaskOverdue", payload={}, producer="crm", correlation_id="abc")
    props = env.properties()
    assert props.message_id == str(env.message_id)
    assert props.type == "TaskOverdue"
    assert props.delivery_mode == 2
    assert props.headers[CORRELATION_HEADER] == "abc"
    assert props.correlation_id is None  # RPC eşleştirmesine ayrılmış (ADR-0019)


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b"{}",
        json.dumps(
            {
                "message_id": "bad",
                "event_type": "X",
                "event_version": 1,
                "occurred_at": "2026-12-01T00:00:00Z",
                "producer": "crm",
                "payload": {},
            }
        ).encode(),
        json.dumps(
            {
                "message_id": str(uuid.uuid4()),
                "event_type": "X",
                "event_version": 1,
                "occurred_at": "2026-12-01T00:00:00Z",
                "producer": "crm",
                "payload": [],
            }
        ).encode(),
    ],
)
def test_invalid_body_is_permanent_error(body):
    with pytest.raises(EnvelopeError):
        Envelope.from_body(body)
