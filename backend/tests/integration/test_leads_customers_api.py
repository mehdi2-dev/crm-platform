"""Lead ve müşteri uçları uçtan uca (gerçek PostgreSQL)."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import text

from crm.entrypoints.cli import DEMO_DOMAIN

PASSWORD = "Demo-Parola-2026"


@pytest.fixture
def api(client, engine):
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE lead_status_history, lead_assignments, customer_contacts"))
        conn.execute(text("UPDATE customers SET source_lead_id = NULL"))
        conn.execute(text("DELETE FROM leads; DELETE FROM customers"))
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


def users(api) -> dict[str, dict]:
    return {u["full_name"]: u for u in api("admin", "GET", "/users?page_size=100").json()["items"]}


def new_lead(api, who="ayse.yilmaz", **fields):
    body = {
        "contact_name": "Mehmet Kaya",
        "company_name": "Kaya Unlu Mamuller",
        "email": "mehmet@kayaunlu.com.tr",
        "phone": "0532 111 22 33",
        "source": "website",
    }
    return api(who, "POST", "/leads", json=body | fields)


def test_rep_creates_own_lead_and_lead_assigned_is_written(api, engine):
    response = new_lead(api)
    assert response.status_code == 201, response.text
    lead = response.json()
    assert lead["status"] == "new" and lead["phone_normalized"] == "+905321112233"
    assert "mark_contacted" in lead["allowed_actions"] and "assign" not in lead["allowed_actions"]
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT routing_key, payload FROM outbox WHERE event_type = 'LeadAssigned'")
        ).one()
    payload = row.payload if isinstance(row.payload, dict) else json.loads(row.payload)
    assert row.routing_key == "lead.assigned"
    assert payload["lead_id"] == lead["id"] and payload["assignment_reason"] == "created"
    assert payload["assigned_to"]["full_name"] == "Ayşe Yılmaz"


def test_duplicate_rules_over_api(api):
    new_lead(api)
    blocked = new_lead(api, who="mert.kaya", phone=None, contact_name="Başka Kişi")
    assert blocked.status_code == 409 and blocked.json()["code"] == "duplicate_lead"
    # Mert eşleşen lead'i göremez: kimlik ve ad sızdırılmaz.
    assert blocked.json()["matches"] == [{"match_field": "email", "entity_type": "lead"}]

    phone_only = new_lead(api, who="mert.kaya", email="baska@firma.com")
    assert phone_only.json()["code"] == "possible_duplicate"
    assert phone_only.json()["can_override"] is False
    manager = new_lead(
        api,
        who="can.demir",
        email="baska@firma.com",
        duplicate_override_reason="Aynı numara, farklı şube",
    )
    assert manager.status_code == 201
    assert manager.json()["duplicate_override_reason"] == "Aynı numara, farklı şube"
    assert manager.json()["owner_id"] is None  # yönetici sahipsiz açarsa ekip havuzuna düşer


def test_scope_403_404_and_manager_pool(api):
    lead = new_lead(api).json()
    assert api("burak.ozturk", "GET", f"/leads/{lead['id']}").status_code == 404
    assert api("elif.sahin", "GET", f"/leads/{lead['id']}").status_code == 404  # başka ekip
    assert api("can.demir", "GET", f"/leads/{lead['id']}").status_code == 200
    assert (
        api(
            "ayse.yilmaz",
            "POST",
            f"/leads/{lead['id']}/assign",
            json={"owner_id": lead["owner_id"]},
        ).status_code
        == 403
    )
    assert api("mert.kaya", "GET", "/leads").json()["total"] == 0


def test_status_flow_reopen_and_history(api):
    lead = new_lead(api).json()
    path = f"/leads/{lead['id']}/status"
    assert api("ayse.yilmaz", "POST", path, json={"status": "qualified"}).json()["code"] == (
        "invalid_state_transition"
    )
    assert api("ayse.yilmaz", "POST", path, json={"status": "unqualified"}).json()["code"] == (
        "reason_required"
    )
    r = api("ayse.yilmaz", "POST", path, json={"status": "unqualified", "reason": "Bütçe yok"})
    assert r.json()["status"] == "unqualified"
    assert api("ayse.yilmaz", "POST", path, json={"status": "contacted"}).status_code == 403
    assert api("can.demir", "POST", path, json={"status": "contacted"}).json()["status"] == (
        "contacted"
    )
    history = api("ayse.yilmaz", "GET", f"/leads/{lead['id']}/history").json()
    assert [(h["from_value"], h["to_value"]) for h in history] == [
        (None, "new"),
        ("new", "unqualified"),
        ("unqualified", "contacted"),
    ]


def test_assign_rules(api, engine):
    people = users(api)
    lead = new_lead(api, who="can.demir", owner_id=None).json()
    other_team = people["Burak Öztürk"]["id"]
    r = api("can.demir", "POST", f"/leads/{lead['id']}/assign", json={"owner_id": other_team})
    assert r.status_code == 422 and r.json()["code"] == "invalid_assignee"
    mert = people["Mert Kaya"]["id"]
    r = api("can.demir", "POST", f"/leads/{lead['id']}/assign", json={"owner_id": mert})
    assert r.json()["owner_id"] == mert
    assert api("mert.kaya", "GET", f"/leads/{lead['id']}").status_code == 200
    ayse = people["Ayşe Yılmaz"]["id"]
    api("can.demir", "POST", f"/leads/{lead['id']}/assign", json={"owner_id": ayse})
    assert api("mert.kaya", "GET", f"/leads/{lead['id']}").status_code == 404
    with engine.connect() as conn:
        reasons = (
            conn.execute(
                text(
                    "SELECT payload->>'assignment_reason' FROM outbox "
                    "WHERE event_type = 'LeadAssigned' ORDER BY created_at"
                )
            )
            .scalars()
            .all()
        )
    assert reasons == ["created", "reassigned"]


def test_convert_creates_customer_in_one_transaction(api):
    lead = new_lead(api, tax_number="1234567890").json()
    for status in ("contacted", "qualified"):
        api("ayse.yilmaz", "POST", f"/leads/{lead['id']}/status", json={"status": status})
    missing = api(
        "ayse.yilmaz",
        "POST",
        f"/leads/{lead['id']}/convert",
        json={"customer": {"type": "corporate", "company_name": "Kaya Unlu"}},
    )
    assert missing.status_code == 422  # vergi dairesi/no eksik; lead değişmemeli
    assert api("ayse.yilmaz", "GET", f"/leads/{lead['id']}").json()["status"] == "qualified"
    customer = {
        "type": "corporate",
        "company_name": "Kaya Unlu Mamuller Ltd.",
        "tax_office": "Kadıköy",
        "tax_number": "1234567890",
        "email": "mehmet@kayaunlu.com.tr",
        "city": "İstanbul",
    }
    r = api("ayse.yilmaz", "POST", f"/leads/{lead['id']}/convert", json={"customer": customer})
    assert r.status_code == 201, r.text
    assert r.json()["lead"]["status"] == "converted"
    created = api("ayse.yilmaz", "GET", f"/customers/{r.json()['customer_id']}").json()
    assert (
        created["source_lead_id"] == lead["id"]
        and created["display_name"] == customer["company_name"]
    )
    assert (
        api("ayse.yilmaz", "PATCH", f"/leads/{lead['id']}", json={"company_name": "X"}).json()[
            "code"
        ]
        == "resource_not_editable"
    )
    # Aynı vergi no ile yeni lead artık müşteriyle çakışır.
    again = new_lead(api, who="mert.kaya", email="x@y.com", phone=None, tax_number="1234567890")
    assert again.json()["code"] == "duplicate_lead"


def test_customer_crud_contacts_and_delete(api):
    body = {
        "type": "individual",
        "first_name": "Ayşe",
        "last_name": "Kara",
        "email": "ayse.kara@example.com",
        "phone": "0533 222 33 44",
    }
    created = api("mert.kaya", "POST", "/customers", json=body)
    assert created.status_code == 201
    cid = created.json()["id"]
    dup = api("ayse.yilmaz", "POST", "/customers", json=body | {"first_name": "Başka"})
    assert dup.status_code == 409 and dup.json()["code"] == "duplicate_customer"
    assert api("ayse.yilmaz", "GET", f"/customers/{cid}").status_code == 404
    assert (
        api("mert.kaya", "PATCH", f"/customers/{cid}", json={"type": "corporate"}).status_code
        == 422
    )
    first = api(
        "mert.kaya",
        "POST",
        f"/customers/{cid}/contacts",
        json={"full_name": "Ali Veli", "is_primary": True},
    ).json()
    api(
        "mert.kaya",
        "POST",
        f"/customers/{cid}/contacts",
        json={"full_name": "Can Su", "is_primary": True},
    )
    contacts = api("mert.kaya", "GET", f"/customers/{cid}/contacts").json()
    assert [c["full_name"] for c in contacts if c["is_primary"]] == ["Can Su"]
    assert api("mert.kaya", "DELETE", f"/customers/{cid}/contacts/{first['id']}").status_code == 204
    assert api("mert.kaya", "DELETE", f"/customers/{cid}").status_code == 403  # izin yok
    assert api("can.demir", "DELETE", f"/customers/{cid}").status_code == 204
    assert api("can.demir", "GET", f"/customers/{cid}").status_code == 404


def test_user_team_change_moves_open_records(api):
    """EK-12: kullanıcının ekibi değişince açık lead ve müşterileri yeni ekibe taşınır."""
    people = users(api)
    lead = new_lead(api, who="mert.kaya").json()
    customer = api(
        "mert.kaya",
        "POST",
        "/customers",
        json={"type": "individual", "first_name": "Deniz", "last_name": "Ak"},
    ).json()
    new_team = people["Elif Şahin"]["team_id"]
    r = api("admin", "PATCH", f"/users/{people['Mert Kaya']['id']}", json={"team_id": new_team})
    assert r.status_code == 200
    assert api("elif.sahin", "GET", f"/leads/{lead['id']}").json()["team_id"] == new_team
    assert api("elif.sahin", "GET", f"/customers/{customer['id']}").status_code == 200
    assert api("can.demir", "GET", f"/leads/{lead['id']}").status_code == 404
