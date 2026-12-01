import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from crm.config import Settings
from crm.entrypoints.api import create_app
from crm.platform.errors import status_for
from crm.platform.outbox import routing_key_for, to_json
from crm.shared.domain.errors import Conflict, DomainError, NotFound
from crm.shared.domain.events import DomainEvent


def event(event_type="QuoteDecided", suffix=None):
    return DomainEvent(
        event_type=event_type,
        aggregate_type="quote",
        aggregate_id="q1",
        payload={},
        occurred_at=datetime.now(UTC),
        routing_suffix=suffix,
    )


def test_routing_key_uses_topology_and_optional_suffix():
    assert routing_key_for(event("LeadAssigned")) == "lead.assigned"
    assert routing_key_for(event("QuoteDecided", "approved")) == "quote.decided.approved"


def test_unknown_event_is_rejected():
    with pytest.raises(ValueError):
        routing_key_for(event("Unknown"))


def test_payload_serialisation_rules():
    @dataclass
    class Line:
        price: Decimal

    uid = uuid.uuid4()
    out = to_json(
        {
            "amount": Decimal("12500.00"),
            "id": uid,
            "at": datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
            "day": date(2026, 12, 31),
            "lines": (Line(Decimal("1.50")),),
        }
    )
    assert out == {
        "amount": "12500.00",
        "id": str(uid),
        "at": "2026-12-01T10:00:00Z",
        "day": "2026-12-31",
        "lines": [{"price": "1.50"}],
    }


def test_domain_errors_map_to_http_status():
    class QuoteExpired(Conflict):
        pass

    assert status_for(NotFound("x")) == 404
    assert status_for(QuoteExpired("quote_expired")) == 409
    assert status_for(DomainError("business_rule")) == 422


@pytest.fixture
def client():
    settings = Settings(database_url="postgresql+psycopg://nobody:x@127.0.0.1:1/none")
    return TestClient(create_app(settings), raise_server_exceptions=False)


def test_live_and_correlation_id_echo(client):
    response = client.get("/health/live", headers={"X-Correlation-ID": "req-1"})
    assert response.status_code == 200
    assert response.headers["X-Correlation-ID"] == "req-1"


def test_ready_reports_database_down(client):
    response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["checks"]["database"].startswith("down")


def test_unknown_route_is_problem_json(client):
    response = client.get("/api/v1/nope")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["title"] == "not_found"
    assert body["correlation_id"] == response.headers["X-Correlation-ID"]
