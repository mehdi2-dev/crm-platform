"""Görevler, ilk arama consumer'ı, devir (CRM-68), gecikme bildirimi ve aktiviteler."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from crm.entrypoints.cli import DEMO_DOMAIN
from crm_messaging.envelope import Envelope
from crm_messaging.idempotency import IdempotentExecutor

PASSWORD = "Demo-Parola-2026"


@pytest.fixture
def api(client, engine):
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE leads, customers, tasks, outbox CASCADE"))
    tokens = {}

    def call(who: str, method: str, path: str, **kwargs):
        if who not in tokens:
            r = client.post(
                "/api/v1/auth/login",
                json={"email": f"{who}@{DEMO_DOMAIN}", "password": PASSWORD},
            )
            tokens[who] = r.json()["access_token"]
        headers = {"Authorization": f"Bearer {tokens[who]}"}
        return client.request(method, f"/api/v1{path}", headers=headers, **kwargs)

    return call


@pytest.fixture
def container(app):
    return app.state.container


def users(api) -> dict[str, dict]:
    return {u["full_name"]: u for u in api("admin", "GET", "/users?page_size=100").json()["items"]}


def deliver_lead_assigned(container, engine, message_id=None) -> int:
    """Outbox'taki LeadAssigned kayıtlarını crm-consumer handler'ı ile işler (relay olmadan)."""
    handler = container.consumer_handlers()["crm.lead-assigned"]
    executor = IdempotentExecutor(container.session_factory, "crm.lead-assigned")
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT id, payload FROM outbox WHERE event_type = 'LeadAssigned' "
                "ORDER BY created_at"
            )
        ).all()
    processed = 0
    for row in rows:
        if message_id and row.id != message_id:
            continue
        envelope = Envelope(
            event_type="LeadAssigned", payload=row.payload, producer="crm", message_id=row.id
        )
        processed += executor.run(envelope, handler)
    return processed


def new_lead(api, who="ayse.yilmaz", **fields):
    body = {
        "contact_name": "Mehmet Kaya",
        "company_name": "Kaya Unlu Mamuller",
        "email": f"{uuid.uuid4().hex[:8]}@kayaunlu.com.tr",
        "source": "website",
    }
    r = api(who, "POST", "/leads", json=body | fields)
    assert r.status_code == 201, r.text
    return r.json()


def tasks_of(api, who, **params):
    query = "&".join(f"{k}={v}" for k, v in params.items())
    return api(who, "GET", f"/tasks?{query}").json()["items"]


def test_lead_assigned_creates_one_first_call_task(api, container, engine):
    lead = new_lead(api)
    assert deliver_lead_assigned(container, engine) == 1
    assert deliver_lead_assigned(container, engine) == 0  # aynı mesaj ikinci kez işlenmez
    [task] = tasks_of(api, "ayse.yilmaz", lead_id=lead["id"])
    assert task["title"] == "İlk arama: Kaya Unlu Mamuller"
    assert (task["type"], task["priority"], task["source"]) == ("call", "high", "lead_assigned")
    due = datetime.fromisoformat(task["due_at"])
    assert due > datetime.now(UTC)


def test_stale_lead_assigned_event_creates_no_task(api, container, engine):
    people = users(api)
    lead = new_lead(api)
    api(
        "can.demir",
        "POST",
        f"/leads/{lead['id']}/assign",
        json={"owner_id": people["Mert Kaya"]["id"]},
    )
    with engine.connect() as conn:
        first = conn.execute(
            text(
                "SELECT id FROM outbox WHERE event_type='LeadAssigned' ORDER BY created_at LIMIT 1"
            )
        ).scalar_one()
    deliver_lead_assigned(container, engine, message_id=first)  # Ayşe'ye ait eski event
    assert tasks_of(api, "can.demir", lead_id=lead["id"]) == []


def test_handover_transfers_open_tasks_with_crm68_rules(api, container, engine):
    """Devralan kişi gecikmiş ama bildirimsiz görev almaz; ilk arama görevinin süresi yenilenir."""
    people = users(api)
    lead = new_lead(api)
    deliver_lead_assigned(container, engine)
    manual = api(
        "ayse.yilmaz",
        "POST",
        "/tasks",
        json={
            "title": "Fiyat listesi gönder",
            "type": "email",
            "lead_id": lead["id"],
            "due_at": (datetime.now(UTC) + timedelta(days=3)).isoformat(),
        },
    ).json()
    past = datetime.now(UTC) - timedelta(days=2)
    with engine.begin() as conn:  # iki görevi de gecikmiş ve bildirilmiş yap
        conn.execute(
            text("UPDATE tasks SET due_at = :d, overdue_notified_at = now() WHERE lead_id = :l"),
            {"d": past, "l": lead["id"]},
        )
    mert = people["Mert Kaya"]["id"]
    r = api("can.demir", "POST", f"/leads/{lead['id']}/assign", json={"owner_id": mert})
    assert r.status_code == 200
    moved = {t["id"]: t for t in tasks_of(api, "mert.kaya", lead_id=lead["id"])}
    assert len(moved) == 2 and all(t["assignee_id"] == mert for t in moved.values())
    assert all(t["overdue_notified_at"] is None for t in moved.values())
    first_call = next(t for t in moved.values() if t["source"] == "lead_assigned")
    assert first_call["overdue"] is False  # yeni sahibe kendi süresi verildi
    assert moved[manual["id"]]["overdue"] is True  # manuel görevin son tarihi korunur
    # Mert'e giden LeadAssigned işlenince devirle gelen ilk arama görevi varken yenisi açılmaz.
    deliver_lead_assigned(container, engine)
    assert len(tasks_of(api, "mert.kaya", lead_id=lead["id"])) == 2
    # Gecikmiş manuel görev yeni sahibe bir kez bildirilir.
    assert container.detect_overdue_tasks() == 1
    assert container.detect_overdue_tasks() == 0
    with engine.connect() as conn:
        payload = conn.execute(
            text("SELECT payload FROM outbox WHERE event_type='TaskOverdue'")
        ).scalar_one()
    assert payload["assignee"]["full_name"] == "Mert Kaya"
    assert payload["related"]["entity_type"] == "lead"


def test_task_assignment_rules(api):
    people = users(api)
    mert, burak = people["Mert Kaya"]["id"], people["Burak Öztürk"]["id"]
    due = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    base = {"title": "Ziyaret planla", "type": "meeting", "due_at": due}
    assert (
        api("ayse.yilmaz", "POST", "/tasks", json=base | {"assignee_id": mert}).status_code == 403
    )
    r = api("can.demir", "POST", "/tasks", json=base | {"assignee_id": burak})
    assert r.status_code == 422 and r.json()["code"] == "invalid_assignee"
    assert api("can.demir", "POST", "/tasks", json=base | {"assignee_id": mert}).status_code == 201
    lead = new_lead(api)  # Ayşe'nin lead'i: görev Ayşe'ye veya ekip yöneticisine atanabilir
    r = api("can.demir", "POST", "/tasks", json=base | {"assignee_id": mert, "lead_id": lead["id"]})
    assert r.json()["code"] == "invalid_assignee"
    r = api("can.demir", "POST", "/tasks", json=base | {"lead_id": lead["id"]})
    assert r.status_code == 201  # yönetici kendine
    assert (
        api("mert.kaya", "POST", "/tasks", json=base | {"lead_id": lead["id"]}).status_code == 404
    )


def test_complete_cancel_and_visibility(api):
    due = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    task = api(
        "can.demir",
        "POST",
        "/tasks",
        json={
            "title": "Teklif hazırla",
            "type": "other",
            "due_at": due,
            "assignee_id": users(api)["Ayşe Yılmaz"]["id"],
        },
    ).json()
    assert api("mert.kaya", "GET", f"/tasks/{task['id']}").status_code == 404
    r = api("ayse.yilmaz", "POST", f"/tasks/{task['id']}/cancel")
    assert r.status_code == 403  # temsilci yalnızca kendi açtığını iptal eder
    assert api("ayse.yilmaz", "POST", f"/tasks/{task['id']}/complete").json()["status"] == "done"
    r = api("can.demir", "POST", f"/tasks/{task['id']}/cancel")
    assert r.json()["code"] == "invalid_state_transition"
    r = api("ayse.yilmaz", "PATCH", f"/tasks/{task['id']}", json={"title": "Yeni"})
    assert r.json()["code"] == "resource_not_editable"


def test_overdue_filter(api, engine):
    due = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    task = api(
        "ayse.yilmaz", "POST", "/tasks", json={"title": "Geri ara", "type": "call", "due_at": due}
    ).json()
    assert tasks_of(api, "ayse.yilmaz", overdue="true") == []
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE tasks SET due_at = now() - interval '1 hour' WHERE id = :i"),
            {"i": task["id"]},
        )
    [overdue] = tasks_of(api, "ayse.yilmaz", overdue="true")
    assert overdue["id"] == task["id"] and overdue["overdue"] is True


def test_activities_follow_parent_and_move_on_conversion(api):
    lead = new_lead(api, tax_number="1234567890")
    now = datetime.now(UTC).isoformat()
    r = api(
        "ayse.yilmaz",
        "POST",
        f"/leads/{lead['id']}/interactions",
        json={
            "type": "call",
            "occurred_at": now,
            "subject": "Tanışma",
            "summary": "Fırın ihtiyacı var.",
        },
    )
    assert r.status_code == 201
    api("ayse.yilmaz", "POST", f"/leads/{lead['id']}/notes", json={"body": "Bütçe 400 bin TL."})
    assert api("mert.kaya", "GET", f"/leads/{lead['id']}/notes").status_code == 404
    future = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    bad = api(
        "ayse.yilmaz",
        "POST",
        f"/leads/{lead['id']}/interactions",
        json={"type": "call", "occurred_at": future, "subject": "X", "summary": "Y"},
    )
    assert bad.status_code == 422
    for status in ("contacted", "qualified"):
        api("ayse.yilmaz", "POST", f"/leads/{lead['id']}/status", json={"status": status})
    converted = api(
        "ayse.yilmaz",
        "POST",
        f"/leads/{lead['id']}/convert",
        json={
            "customer": {
                "type": "corporate",
                "company_name": "Kaya Unlu Ltd.",
                "tax_office": "Kadıköy",
                "tax_number": "1234567890",
            }
        },
    ).json()
    cid = converted["customer_id"]
    interactions = api("ayse.yilmaz", "GET", f"/customers/{cid}/interactions").json()
    assert [i["subject"] for i in interactions["items"]] == ["Tanışma"]
    notes = api("ayse.yilmaz", "GET", f"/customers/{cid}/notes").json()
    assert notes["total"] == 1 and notes["items"][0]["lead_id"] == lead["id"]


def test_team_change_moves_open_tasks(api):
    people = users(api)
    due = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    task = api(
        "mert.kaya", "POST", "/tasks", json={"title": "Geri ara", "type": "call", "due_at": due}
    ).json()
    new_team = people["Elif Şahin"]["team_id"]
    api("admin", "PATCH", f"/users/{people['Mert Kaya']['id']}", json={"team_id": new_team})
    assert api("elif.sahin", "GET", f"/tasks/{task['id']}").json()["team_id"] == new_team
