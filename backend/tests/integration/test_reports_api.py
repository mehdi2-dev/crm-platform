"""Rapor talepleri: Asynchronous Request-Reply, kapsam ve sonuç event'leri (rest.md §2.10)."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from crm.entrypoints.cli import DEMO_DOMAIN
from crm_messaging.envelope import Envelope
from crm_messaging.idempotency import IdempotentExecutor

PASSWORD = "Demo-Parola-2026"
NOVEMBER = {"date_from": "2026-11-01", "date_to": "2026-11-30"}


@pytest.fixture
def api(client, engine):
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE outbox"))
    tokens = {}

    def call(who: str, method: str, path: str, **kwargs):
        if who not in tokens:
            r = client.post(
                "/api/v1/auth/login",
                json={"email": f"{who}@{DEMO_DOMAIN}", "password": PASSWORD},
            )
            tokens[who] = r.json()["access_token"]
        headers = {"Authorization": f"Bearer {tokens[who]}", **kwargs.pop("headers", {})}
        return client.request(method, f"/api/v1{path}", headers=headers, **kwargs)

    return call


def me(api, who) -> dict:
    return api(who, "GET", "/auth/me").json()


def test_request_returns_202_and_writes_event(api, engine):
    body = {"report_type": "sales", "filters": {**NOVEMBER, "status": "all"}}
    r = api("ayse.yilmaz", "POST", "/reports", json=body)
    assert r.status_code == 202
    report = r.json()
    assert r.headers["location"] == f"/api/v1/reports/{report['id']}"
    assert r.headers["retry-after"] == "5"
    assert report["status"] == "queued" and report["download_url"] is None
    ayse = me(api, "ayse.yilmaz")
    assert report["scope"] == {"type": "owner", "owner_id": ayse["id"]}

    with engine.connect() as conn:
        routing_key, payload = conn.execute(
            text("SELECT routing_key, payload FROM outbox WHERE event_type = 'ReportRequested'")
        ).one()
    assert routing_key == "report.requested"
    assert payload["request_id"] == report["id"]
    assert payload["filters"] == {**NOVEMBER, "status": "all"}
    assert payload["requested_by"]["role"] == "sales_rep"

    got = api("ayse.yilmaz", "GET", f"/reports/{report['id']}")
    assert got.status_code == 200 and got.headers["retry-after"] == "5"


def test_idempotency_key(api):
    body = {"report_type": "rep_performance", "filters": NOVEMBER}
    key = {"Idempotency-Key": "rapor-1"}
    first = api("can.demir", "POST", "/reports", json=body, headers=key).json()
    again = api("can.demir", "POST", "/reports", json=body, headers=key)
    assert again.status_code == 202 and again.json()["id"] == first["id"]
    other = api(
        "can.demir",
        "POST",
        "/reports",
        headers=key,
        json={"report_type": "rep_performance", "filters": {**NOVEMBER, "date_to": "2026-11-29"}},
    )
    assert other.status_code == 422 and other.json()["code"] == "idempotency_key_reused"
    # Aynı anahtar başka kullanıcıda bağımsızdır.
    assert api("elif.sahin", "POST", "/reports", json=body, headers=key).json()["id"] != first["id"]
    assert api("can.demir", "GET", "/reports").json()["total"] == 1


def test_filter_scope(api):
    ayse, mert = me(api, "ayse.yilmaz"), me(api, "mert.kaya")
    rep = api(
        "ayse.yilmaz",
        "POST",
        "/reports",
        json={"report_type": "sales", "filters": {**NOVEMBER, "owner_ids": [mert["id"]]}},
    )
    assert rep.status_code == 422 and rep.json()["code"] == "filter_out_of_scope"
    own = api(
        "ayse.yilmaz",
        "POST",
        "/reports",
        json={"report_type": "sales", "filters": {**NOVEMBER, "owner_ids": [ayse["id"]]}},
    )
    assert own.status_code == 202
    manager_own_team = api(
        "can.demir",
        "POST",
        "/reports",
        json={"report_type": "sales", "filters": {**NOVEMBER, "owner_ids": [ayse["id"]]}},
    )
    assert manager_own_team.status_code == 202
    if mert["team_id"] != ayse["team_id"]:
        other_team = api(
            "can.demir",
            "POST",
            "/reports",
            json={"report_type": "sales", "filters": {**NOVEMBER, "owner_ids": [mert["id"]]}},
        )
        assert other_team.status_code == 422
    admin = api(
        "admin",
        "POST",
        "/reports",
        json={"report_type": "sales", "filters": {**NOVEMBER, "owner_ids": [mert["id"]]}},
    )
    assert admin.status_code == 202 and admin.json()["scope"] == {"type": "all"}
    invalid = api(
        "admin",
        "POST",
        "/reports",
        json={"report_type": "sales", "filters": {"date_from": "2026-11-01"}},
    )
    assert invalid.status_code == 422 and invalid.json()["code"] == "validation_error"

    # Talep listesi kapsamlıdır: Mert, Ayşe'nin talebini göremez.
    assert api("mert.kaya", "GET", f"/reports/{own.json()['id']}").status_code == 404
    assert api("mert.kaya", "GET", "/reports").json()["total"] == 0
    assert api("can.demir", "GET", f"/reports/{own.json()['id']}").status_code == 200


def test_result_events_finish_request_once(api, app):
    report = api(
        "ayse.yilmaz", "POST", "/reports", json={"report_type": "sales", "filters": NOVEMBER}
    ).json()
    container = app.state.container
    handlers = container.consumer_handlers()

    def deliver(queue, event_type, payload):
        envelope = Envelope(event_type, payload, "reporting", message_id=uuid.uuid4())
        IdempotentExecutor(container.session_factory, queue).run(envelope, handlers[queue])

    deliver(
        "crm.report-completed",
        "ReportCompleted",
        {
            "request_id": report["id"],
            "report_type": "sales",
            "completed_at": "2026-12-02T10:00:00Z",
            "row_count": 12,
            "file_name": "satis-raporu.xlsx",
            "file_size": 5000,
        },
    )
    deliver(
        "crm.report-failed",
        "ReportFailed",
        {
            "request_id": report["id"],
            "report_type": "sales",
            "failed_at": "2026-12-02T10:01:00Z",
            "error_code": "generation_failed",
            "error_message": "x",
        },
    )
    done = api("ayse.yilmaz", "GET", f"/reports/{report['id']}")
    body = done.json()
    assert body["status"] == "completed" and body["row_count"] == 12
    assert body["download_url"] == f"/files/reports/{report['id']}"
    assert "retry-after" not in done.headers
    assert body["error_code"] is None
    assert api("ayse.yilmaz", "GET", "/reports?status=completed").json()["total"] == 1
