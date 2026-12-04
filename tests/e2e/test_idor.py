"""Yetki (IDOR) paketi: başka temsilcinin/ekibin kayıtlarına erişilemez (AC-05, ADR-0020).

Rota listesi çalışan API'nin OpenAPI belgesinden okunur. Yol parametresi alan her rota
aşağıdaki tablolardan birinde olmalıdır; yeni bir rota eklenip burada sınıflandırılmazsa
`test_every_route_is_classified` kırılır.

Kayıtlar Ayşe Yılmaz'a (Kurumsal Projeler temsilcisi) aittir. Kapsam kuralı (AccessScope):
temsilci yalnızca kendi kaydını, yönetici kendi ekibinin kayıtlarını, admin hepsini görür.
- Göremeyenler: Mert (aynı ekipte temsilci), Burak (başka ekipte temsilci), Elif (başka ekibin
  yöneticisi). Kayıt var olsa da cevap 404'tür; varlığı sızdırılmaz.
- Görenler (olumlu kontrol, yalnızca okuma): Ayşe, Can Demir (ekip yöneticisi), admin.
"""

from __future__ import annotations

import uuid

import pytest
from e2e_support import API, User, create_customer, create_quote

pytestmark = pytest.mark.e2e

INTRUDERS = ("mert", "burak", "elif")
VIEWERS = ("ayse", "can", "admin")
FUTURE = "2030-06-01T09:00:00Z"
PAST = "2026-01-05T09:00:00Z"

# Temsilci kapsamındaki rotalar → geçerli gövde (gövdesizler None). Gövde geçerli olmalı;
# aksi halde 422 yetki kontrolüne ulaşmadan döner ve test bir şey kanıtlamaz.
SCOPED: dict[tuple[str, str], dict | None] = {
    ("GET", "/leads/{lead_id}"): None,
    ("PATCH", "/leads/{lead_id}"): {"company_name": "Ele geçirildi"},
    ("DELETE", "/leads/{lead_id}"): None,
    ("POST", "/leads/{lead_id}/status"): {"status": "contacted"},
    ("POST", "/leads/{lead_id}/assign"): {"owner_id": "{intruder_id}"},
    ("POST", "/leads/{lead_id}/convert"): {"existing_customer_id": "{customer_id}"},
    ("GET", "/leads/{lead_id}/history"): None,
    ("GET", "/customers/{customer_id}"): None,
    ("PATCH", "/customers/{customer_id}"): {"city": "Ele geçirildi"},
    ("DELETE", "/customers/{customer_id}"): None,
    ("POST", "/customers/{customer_id}/assign"): {"owner_id": "{intruder_id}"},
    ("GET", "/customers/{customer_id}/contacts"): None,
    ("POST", "/customers/{customer_id}/contacts"): {"full_name": "Sızma Denemesi"},
    ("PATCH", "/customers/{customer_id}/contacts/{contact_id}"): {"title": "Ele geçirildi"},
    ("DELETE", "/customers/{customer_id}/contacts/{contact_id}"): None,
    ("GET", "/quotes/{quote_id}"): None,
    ("GET", "/quotes/{quote_id}/versions"): None,
    ("GET", "/quotes/{quote_id}/versions/{version_no}"): None,
    ("POST", "/quotes/{quote_id}/revisions"): {
        "valid_until": "2030-12-31",
        "lines": [{"product_id": "{product_id}", "quantity": 1}],
    },
    ("POST", "/quotes/{quote_id}/submit"): None,
    ("POST", "/quotes/{quote_id}/approve"): None,
    ("POST", "/quotes/{quote_id}/reject"): {"reason": "Sızma denemesi"},
    ("POST", "/quotes/{quote_id}/versions/{version_no}/preview"): None,
    ("GET", "/sales/{sale_id}"): None,
    ("POST", "/sales/{sale_id}/cancel"): {"reason": "Sızma denemesi"},
    ("GET", "/tasks/{task_id}"): None,
    ("PATCH", "/tasks/{task_id}"): {"title": "Ele geçirildi"},
    ("POST", "/tasks/{task_id}/assign"): {"assignee_id": "{intruder_id}"},
    ("POST", "/tasks/{task_id}/complete"): None,
    ("POST", "/tasks/{task_id}/cancel"): None,
    ("GET", "/{parent}/{entity_id}/interactions"): None,
    ("POST", "/{parent}/{entity_id}/interactions"): {
        "type": "call",
        "occurred_at": PAST,
        "subject": "Sızma",
        "summary": "Sızma denemesi",
    },
    ("GET", "/{parent}/{entity_id}/notes"): None,
    ("POST", "/{parent}/{entity_id}/notes"): {"body": "Sızma denemesi"},
    ("GET", "/reports/{report_id}"): None,
}

# Rol yetkisi isteyen rotalar: (gövde, {kullanıcı: beklenen durum}). Gövdeler zararsızdır
# (aynı değer). Yönetici `users.read` ile yalnızca kendi ekibini okur, `stock.adjust` yetkisi
# vardır; geri kalanı yalnızca admin içindir.
ADMIN = {"ayse": 403, "can": 403, "elif": 403}
ROLE_ONLY: dict[tuple[str, str], tuple[dict | None, dict[str, int]]] = {
    ("GET", "/users/{user_id}"): (None, {"ayse": 403, "can": 200, "elif": 404}),
    ("GET", "/teams/{team_id}"): (None, {"ayse": 403, "can": 200, "elif": 404}),
    ("POST", "/products/{product_id}/stock-adjustments"): (
        {"quantity_delta": 1, "reason": "x"},
        {"ayse": 403, "mert": 403, "burak": 403},
    ),
}
ADMIN_ONLY: dict[tuple[str, str], dict | None] = {
    ("PATCH", "/users/{user_id}"): {"full_name": "Ayşe Yılmaz"},
    ("POST", "/users/{user_id}/deactivate"): None,
    ("POST", "/users/{user_id}/activate"): None,
    ("PATCH", "/teams/{team_id}"): {"name": "Kurumsal Projeler"},
    ("DELETE", "/teams/{team_id}"): None,
    ("PUT", "/roles/{code}/permissions"): {"permissions": []},
    ("PUT", "/settings/{key}"): {"value": "15.00"},
    ("PATCH", "/categories/{category_id}"): {"description": None},
    ("DELETE", "/categories/{category_id}"): None,
    ("PATCH", "/products/{product_id}"): {"description": None},
    ("DELETE", "/products/{product_id}"): None,
    ("POST", "/products/{product_id}/activate"): None,
    ("POST", "/products/{product_id}/deactivate"): None,
}

# Ürün kataloğu herkese açık (okuma): kapsam dışı, bilinçli.
SHARED_CATALOG = {
    ("GET", "/products/{product_id}"),
    ("GET", "/products/{product_id}/stock-movements"),
}


def _openapi_routes(user: User) -> set[tuple[str, str]]:
    spec = user.get("/api/openapi.json").json()
    return {
        (method.upper(), path.removeprefix(API))
        for path, ops in spec["paths"].items()
        if "{" in path
        for method in ops
    }


@pytest.fixture(scope="module")
def owned(users) -> dict[str, str]:
    """Ayşe'nin kayıtları: lead, müşteri (+kişi), taslak ve satılmış teklif, satış, görev, rapor."""
    ayse, can = users["ayse"], users["can"]
    lead = ayse.ok(
        "POST",
        f"{API}/leads",
        {
            "contact_name": "IDOR Testi",
            "email": f"idor-{uuid.uuid4()}@ornek.com",
            "source": "phone",
        },
        status=201,
    )
    customer = create_customer(ayse)
    contact = ayse.ok(
        "POST",
        f"{API}/customers/{customer['customer_id']}/contacts",
        {"full_name": "Ayşe'nin Kişisi"},
        status=201,
    )
    draft = create_quote(ayse, customer["customer_id"])
    sold = create_quote(ayse, customer["customer_id"])
    ayse.ok("POST", f"{API}/quotes/{sold['id']}/submit")  # eşik altı: otomatik onay
    sale = ayse.ok("POST", f"{API}/sales", {"quote_id": sold["id"]}, status=201)
    task = ayse.ok(
        "POST",
        f"{API}/tasks",
        {"title": "IDOR görevi", "type": "call", "due_at": FUTURE, "lead_id": lead["id"]},
        status=201,
    )
    period = {"date_from": "2026-01-01", "date_to": "2026-12-31"}
    report = ayse.ok(
        "POST", f"{API}/reports", {"report_type": "sales", "filters": period}, status=202
    )
    product = ayse.get(f"{API}/products", params={"q": "HZM-KURULUM"}).json()["items"][0]
    category = can.get(f"{API}/categories").json()
    return {
        "lead_id": lead["id"],
        "customer_id": customer["customer_id"],
        "contact_id": contact["id"],
        "quote_id": draft["id"],
        "sold_quote_id": sold["id"],
        "version_no": "1",
        "sale_id": sale["id"],
        "task_id": task["id"],
        "report_id": report["id"],
        "parent": "leads",
        "entity_id": lead["id"],
        "product_id": product["id"],
        "category_id": (category["items"] if isinstance(category, dict) else category)[0]["id"],
        "user_id": ayse.id,
        "team_id": ayse.team_id or "",
        "code": "sales_rep",
        "key": "discount_threshold",
    }


def _fill(template: str | dict | list | None, values: dict[str, str]):
    if template is None:
        return None
    if isinstance(template, str):
        return template.format(**values)
    if isinstance(template, list):
        return [_fill(item, values) for item in template]
    if isinstance(template, dict):
        return {key: _fill(value, values) for key, value in template.items()}
    return template


def test_every_route_is_classified(users):
    """Yeni bir rota bu paketin tablolarına eklenmeden geçemez."""
    known = set(SCOPED) | set(ADMIN_ONLY) | set(ROLE_ONLY) | SHARED_CATALOG
    missing = sorted(_openapi_routes(users["admin"]) - known)
    assert not missing, (
        "Bu rotalar IDOR paketinde sınıflandırılmamış "
        "(SCOPED / ROLE_ONLY / ADMIN_ONLY / SHARED_CATALOG): "
        f"{missing}"
    )


@pytest.mark.parametrize("route", sorted(SCOPED), ids=lambda r: f"{r[0]} {r[1]}")
@pytest.mark.parametrize("intruder", INTRUDERS)
def test_intruder_cannot_reach_scoped_record(users, owned, route, intruder):
    """404 (kayıt yokmuş gibi) ya da rolün o işlemi hiç yapamadığını söyleyen 403.

    403 ancak var olmayan bir kayıtta da aynı 403 dönüyorsa kabul edilir: o zaman cevap
    kaydın varlığına bağlı değildir, bilgi sızdırmaz.
    """
    user = users[intruder]
    method, template = route
    values = {**owned, "intruder_id": user.id}
    body = _fill(SCOPED[route], values)
    r = user.request(method, API + template.format(**values), json=body)
    if r.status_code == 403:
        assert r.json()["code"] == "permission_denied"
        ghost = {k: (str(uuid.uuid4()) if k.endswith("_id") else v) for k, v in values.items()}
        same = user.request(method, API + template.format(**ghost), json=body)
        assert same.status_code == 403, (
            f"{intruder}: {method} {template} gerçek kayıtta 403, olmayan kayıtta "
            f"{same.status_code}: varlık sızıyor"
        )
        return
    assert r.status_code == 404, f"{intruder}: {method} {template} → {r.status_code} {r.text}"
    assert r.json()["code"] in {"resource_not_found", "report_not_found"}


@pytest.mark.parametrize(
    "route", sorted(r for r in SCOPED if r[0] == "GET"), ids=lambda r: f"{r[0]} {r[1]}"
)
@pytest.mark.parametrize("viewer", VIEWERS)
def test_owner_manager_and_admin_can_read(users, owned, route, viewer):
    """Olumlu kontrol: 404'ün nedeni yanlış kimlik değil, kapsam."""
    path = API + route[1].format(**owned)
    r = users[viewer].get(path)
    assert r.status_code == 200, f"{viewer}: GET {route[1]} → {r.status_code} {r.text}"


ROLE_CASES = [
    (route, who, expected, body)
    for route, body in ADMIN_ONLY.items()
    for who, expected in ADMIN.items()
] + [
    (route, who, expected, body)
    for route, (body, expectations) in ROLE_ONLY.items()
    for who, expected in expectations.items()
]


@pytest.mark.parametrize(
    ("route", "who", "expected", "body"),
    ROLE_CASES,
    ids=[f"{who}-{route[0]} {route[1]}" for route, who, _, _ in ROLE_CASES],
)
def test_role_restricted_routes(users, owned, route, who, expected, body):
    method, template = route
    r = users[who].request(method, API + template.format(**owned), json=_fill(body, owned))
    assert r.status_code == expected, f"{who}: {method} {template} → {r.status_code} {r.text}"
    if expected == 403:
        assert r.json()["code"] == "permission_denied"


@pytest.mark.parametrize(
    ("collection", "search"),
    [("leads", "q"), ("customers", "q"), ("quotes", "customer_id"), ("sales", "customer_id")],
)
def test_lists_are_scoped(users, owned, collection, search):
    value = {"q": "IDOR Testi", "customer_id": owned["customer_id"]}[search]
    if collection == "customers":
        customer = users["ayse"].get(f"{API}/customers/{owned['customer_id']}").json()
        value = customer["display_name"]
    params = {search: value, "page_size": 100}

    def total(who: str) -> int:
        r = users[who].get(f"{API}/{collection}", params=params)
        assert r.status_code == 200, r.text
        return r.json()["total"]

    for who in VIEWERS:
        assert total(who) >= 1, f"{who} kendi/ekip kaydını listede görmeli ({collection})"
    for who in INTRUDERS:
        assert total(who) == 0, f"{who} başkasının kaydını listede görüyor ({collection})"


def test_tasks_list_is_scoped(users, owned):
    def ids(who: str) -> set[str]:
        r = users[who].get(f"{API}/tasks", params={"page_size": 100, "lead_id": owned["lead_id"]})
        assert r.status_code == 200, r.text
        return {t["id"] for t in r.json()["items"]}

    assert owned["task_id"] in ids("ayse")
    for who in INTRUDERS:
        assert owned["task_id"] not in ids(who)


@pytest.mark.parametrize("intruder", INTRUDERS)
def test_files_are_scoped(users, owned, intruder):
    """PDF ve rapor dosyaları gateway'den ayrı servislerde; aynı kapsam kuralı geçerli."""
    user = users[intruder]
    paths = [
        f"/files/pdf/sales/{owned['sale_id']}",
        f"/files/pdf/quotes/{owned['sold_quote_id']}/versions/1",
        f"/files/reports/{owned['report_id']}",
    ]
    for path in paths:
        r = user.get(path)
        assert r.status_code in (403, 404), f"{intruder}: GET {path} → {r.status_code}"
        assert not r.headers.get("content-type", "").startswith(
            ("application/pdf", "application/vnd.openxmlformats")
        )


def test_notifications_belong_to_their_owner(users):
    """Bildirim başka kullanıcı tarafından okundu işaretlenemez (notification-service)."""
    can = users["can"]
    items = can.get(f"{API}/notifications", params={"page_size": 1}).json()["items"]
    if not items:
        pytest.skip("Can Demir'in bildirimi yok")
    for who in ("ayse", "elif"):
        r = users[who].post(f"{API}/notifications/{items[0]['id']}/read")
        assert r.status_code == 404, f"{who} → {r.status_code} {r.text}"
