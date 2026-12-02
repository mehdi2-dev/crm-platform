"""Event → belge → yetkili indirme; taslak/nihai varyantları (ADR-0028)."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from crm_messaging.consumer import PermanentError
from crm_messaging.envelope import Envelope
from crm_messaging.idempotency import IdempotentExecutor
from pdf_service.entrypoints.worker import make_handler

OWNER, TEAM = uuid.uuid4(), uuid.uuid4()


def _deliver(container, event_type, payload, message_id=None):
    envelope = Envelope(
        event_type,
        payload,
        "crm",
        message_id=message_id or uuid.uuid4(),
        correlation_id="test-corr",
    )
    executor = IdempotentExecutor(container.session_factory, "pdf.quote-created")
    return executor.run(envelope, make_handler(container))


def _url(quote):
    return f"/files/pdf/quotes/{quote['quote_id']}/versions/{quote['version_no']}"


def test_draft_then_final_download(container, client, token, make_quote):
    quote = make_quote(OWNER, TEAM)
    _deliver(container, "QuoteCreated", quote)
    auth = {"Authorization": f"Bearer {token(OWNER, 'sales_rep', TEAM)}"}

    draft = client.get(_url(quote), headers=auth)
    assert draft.status_code == 200
    assert draft.headers["content-type"] == "application/pdf"
    assert draft.headers["x-document-variant"] == "draft"
    assert "no-store" in draft.headers["cache-control"]
    assert draft.content.startswith(b"%PDF")

    _deliver(container, "QuoteDecided", {**quote, "decision": "approved"})
    final = client.get(_url(quote), headers=auth)
    assert final.headers["x-document-variant"] == "final"
    assert final.content != draft.content

    with container.engine.connect() as conn:
        rows = conn.execute(text("SELECT variant, sha256 FROM documents ORDER BY variant")).all()
    assert [r.variant for r in rows] == ["draft", "final"]
    assert all(len(r.sha256) == 64 for r in rows)


def test_scope_and_auth(container, client, token, make_quote):
    quote = make_quote(OWNER, TEAM)
    _deliver(container, "QuoteCreated", quote)
    cases = [
        (token(uuid.uuid4(), "sales_rep", TEAM), 404),
        (token(uuid.uuid4(), "manager", uuid.uuid4()), 404),
        (token(uuid.uuid4(), "manager", TEAM), 200),
        (token(uuid.uuid4(), "admin"), 200),
    ]
    for jwt_token, expected in cases:
        response = client.get(_url(quote), headers={"Authorization": f"Bearer {jwt_token}"})
        assert response.status_code == expected
    assert client.get(_url(quote)).status_code == 401
    missing = client.get(
        _url({**quote, "version_no": 9}),
        headers={"Authorization": f"Bearer {token(OWNER, 'sales_rep', TEAM)}"},
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "document_not_found"


def test_sale_document_and_rejected_quote(container, client, token, make_quote, make_sale):
    sale = make_sale(OWNER, TEAM)
    _deliver(container, "SaleCompleted", sale)
    response = client.get(
        f"/files/pdf/sales/{sale['sale_id']}",
        headers={"Authorization": f"Bearer {token(OWNER, 'sales_rep', TEAM)}"},
    )
    assert response.status_code == 200
    assert response.headers["x-document-variant"] == "final"

    _deliver(container, "QuoteDecided", {**make_quote(OWNER, TEAM), "decision": "rejected"})
    with container.engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM documents")).scalar() == 1


def test_redelivery_is_idempotent_and_bad_data_is_permanent(container, make_quote):
    quote = make_quote(OWNER, TEAM)
    message_id = uuid.uuid4()
    assert _deliver(container, "QuoteCreated", quote, message_id) is True
    assert _deliver(container, "QuoteCreated", quote, message_id) is False
    # aynı içerik farklı mesajla gelse de ikinci dosya üretilmez
    _deliver(container, "QuoteCreated", quote)
    with container.engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM documents")).scalar() == 1

    with pytest.raises(PermanentError):
        _deliver(container, "QuoteCreated", {"quote_number": "eksik"})
    with pytest.raises(PermanentError):
        _deliver(container, "LeadCreated", quote)
