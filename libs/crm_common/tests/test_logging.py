"""JSON log biçimi ve hassas alan maskeleme (ADR-0019)."""

from __future__ import annotations

import json
import logging

from crm_common.context import correlation_scope
from crm_common.logging import MASK, JsonFormatter, redact


def _format(message: str, **extra) -> dict:
    record = logging.LogRecord("test", logging.INFO, __file__, 1, message, None, None)
    record.__dict__.update(extra)
    return json.loads(JsonFormatter("crm-api").format(record))


def test_required_fields_and_correlation_id():
    with correlation_scope("corr-1"):
        entry = _format("Satış oluşturuldu", event_type="SaleCompleted")
    assert entry["service"] == "crm-api" and entry["level"] == "INFO"
    assert entry["correlation_id"] == "corr-1"
    assert entry["event_type"] == "SaleCompleted"
    assert {"timestamp", "message", "user_id"} <= entry.keys()


def test_sensitive_fields_are_masked_recursively():
    entry = _format(
        "Giriş denemesi Authorization: Bearer eyJhbGciOi.abc.def",
        password="gizli",
        headers={"Authorization": "Bearer x", "accept": "json"},
        payload={"user": {"national_id": "12345678901", "name": "Ayşe"}},
        refresh_token="r1",
    )
    assert entry["password"] == MASK and entry["refresh_token"] == MASK
    assert entry["headers"] == {"Authorization": MASK, "accept": "json"}
    assert entry["payload"]["user"] == {"national_id": MASK, "name": "Ayşe"}
    assert "eyJ" not in entry["message"] and "Bearer ***" in entry["message"]


def test_redact_leaves_ordinary_values():
    assert redact({"quote_number": "TKF-1", "amount": 5}) == {"quote_number": "TKF-1", "amount": 5}
    assert redact(["a", {"token": "t"}]) == ["a", {"token": MASK}]


def test_request_is_logged_with_correlation_id_and_without_query(caplog):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from crm_common.http import CorrelationIdMiddleware

    app = FastAPI()
    app.add_middleware(CorrelationIdMiddleware)

    @app.get("/api/v1/leads")
    def leads():
        return []

    @app.get("/health/live")
    def live():
        return {}

    client = TestClient(app)
    with caplog.at_level(logging.INFO, logger="crm.http"):
        response = client.get("/api/v1/leads?q=ayse@x.com", headers={"X-Correlation-ID": "c-42"})
        client.get("/health/live")
    assert response.headers["x-correlation-id"] == "c-42"
    [record] = [r for r in caplog.records if r.name == "crm.http"]  # health atlandı
    assert record.path == "/api/v1/leads" and record.status == 200
    assert "ayse@x.com" not in record.getMessage()
    assert record.method == "GET" and record.duration_ms >= 0
