"""Katalog → teklif → onay → satış → iptal uçtan uca (gerçek PostgreSQL + Redis)."""

from __future__ import annotations

import threading
from datetime import date, timedelta

import pytest
from sqlalchemy import text

from crm.entrypoints.cli import DEMO_DOMAIN

PASSWORD = "Demo-Parola-2026"
VALID = (date.today() + timedelta(days=30)).isoformat()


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
        headers = {"Authorization": f"Bearer {tokens[who]}"}
        return client.request(method, f"/api/v1{path}", headers=headers, **kwargs)

    return call


def product(api, sku: str) -> dict:
    items = api("admin", "GET", f"/products?q={sku}").json()["items"]
    return next(p for p in items if p["sku"] == sku)


def customer(api, who="ayse.yilmaz") -> str:
    body = {
        "type": "corporate",
        "company_name": f"Lezzet {who}",
        "tax_office": "Kadıköy",
        "tax_number": "1234567890" if who == "ayse.yilmaz" else "9876543210",
    }
    return api(who, "POST", "/customers", json=body).json()["id"]


def quote(api, who="ayse.yilmaz", lines=None, header="5.00", cust=None) -> dict:
    oven, setup = product(api, "FRN-KNV-10"), product(api, "HZM-KURULUM")
    lines = lines or [
        {"product_id": oven["id"], "quantity": 2, "discount_rate": "10.00"},
        {"product_id": setup["id"], "quantity": 1, "discount_rate": "0.00"},
    ]
    body = {
        "customer_id": cust or customer(api, who),
        "valid_until": VALID,
        "header_discount_rate": header,
        "lines": lines,
    }
    r = api(who, "POST", "/quotes", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def events(engine, event_type: str) -> list[tuple[str, dict]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT routing_key, payload FROM outbox WHERE event_type = :t ORDER BY created_at"
            ),
            {"t": event_type},
        ).all()
    return [(r.routing_key, r.payload) for r in rows]


def test_catalog_permissions_and_rules(api):
    cat = api("admin", "GET", "/categories").json()[0]["id"]
    body = {
        "category_id": cat,
        "sku": "frn-yeni-1",
        "name": "Yeni fırın",
        "type": "physical",
        "unit_price": "1000.00",
        "vat_rate": "20.00",
        "stock": 5,
    }
    assert api("ayse.yilmaz", "POST", "/products", json=body).status_code == 403
    created = api("admin", "POST", "/products", json=body).json()
    assert created["sku"] == "FRN-YENI-1" and created["stock"] == 5
    assert api("admin", "POST", "/products", json=body).json()["code"] == "sku_taken"
    service = body | {"sku": "HZM-X", "type": "service", "stock": 3}
    assert api("admin", "POST", "/products", json=service).json()["code"] == "not_stock_tracked"
    adj = api(
        "can.demir",
        "POST",
        f"/products/{created['id']}/stock-adjustments",
        json={"quantity_delta": -6, "reason": "Sayım farkı"},
    )
    assert adj.status_code == 409 and adj.json()["code"] == "insufficient_stock"
    adj = api(
        "can.demir",
        "POST",
        f"/products/{created['id']}/stock-adjustments",
        json={"quantity_delta": -2, "reason": "Sayım farkı"},
    )
    assert adj.json()["stock"] == 3
    moves = api("ayse.yilmaz", "GET", f"/products/{created['id']}/stock-movements").json()
    assert [m["quantity_delta"] for m in moves["items"]] == [-2, 5]
    assert api("admin", "DELETE", f"/categories/{cat}").json()["code"] == "resource_in_use"


def test_quote_totals_and_auto_approval(api, engine):
    created = quote(api)
    version = created["current_version"]
    assert created["quote_number"].startswith("TKF-")
    assert version["grand_total"] == "321480.00" and version["effective_discount_rate"] == "14.13"
    assert created["allowed_actions"] == ["revise", "submit"]
    submitted = api("ayse.yilmaz", "POST", f"/quotes/{created['id']}/submit").json()
    assert submitted["status"] == "approved"
    assert submitted["current_version"]["discount_threshold"] == "15.00"
    [(key, payload)] = events(engine, "QuoteDecided")
    assert key == "quote.decided.approved" and payload["auto_approved"] is True
    assert payload["lines"] and payload["customer"]["display_name"]  # resmi PDF için içerik
    assert len(events(engine, "QuoteCreated")) == 1


def test_approval_flow_and_self_approval(api, engine):
    created = quote(api, header="10.00")  # efektif indirim > %15
    api("ayse.yilmaz", "POST", f"/quotes/{created['id']}/submit")
    [(_, request)] = events(engine, "QuoteApprovalRequested")
    assert {a["full_name"] for a in request["approvers"]} == {"Can Demir", "Sistem Yöneticisi"}
    assert api("ayse.yilmaz", "POST", f"/quotes/{created['id']}/approve").status_code == 403
    assert api("elif.sahin", "POST", f"/quotes/{created['id']}/approve").status_code == 404
    r = api("can.demir", "POST", f"/quotes/{created['id']}/reject", json={})
    assert r.json()["code"] == "reason_required"
    r = api(
        "can.demir", "POST", f"/quotes/{created['id']}/reject", json={"reason": "İndirim yüksek"}
    )
    assert r.json()["status"] == "rejected"
    [(key, payload)] = events(engine, "QuoteDecided")
    assert key == "quote.decided.rejected" and payload["reason"] == "İndirim yüksek"
    assert "lines" not in payload  # ret event'inde belge içeriği taşınmaz

    revised = api("ayse.yilmaz", "POST", f"/quotes/{created['id']}/revisions", json={
        "valid_until": VALID, "header_discount_rate": "0.00",
        "lines": [{"product_id": product(api, "HZM-KURULUM")["id"], "quantity": 1}],
    })  # fmt: skip
    assert revised.status_code == 201
    assert revised.json()["current_version_no"] == 2 and revised.json()["status"] == "draft"
    versions = api("ayse.yilmaz", "GET", f"/quotes/{created['id']}/versions").json()
    assert [(v["version_no"], v["status"]) for v in versions] == [(2, "draft"), (1, "superseded")]

    own = quote(api, who="can.demir", header="20.00")  # yöneticinin kendi teklifini admin onaylar
    api("can.demir", "POST", f"/quotes/{own['id']}/submit")
    assert api("can.demir", "POST", f"/quotes/{own['id']}/approve").json()["code"] == (
        "self_approval_forbidden"
    )
    assert api("admin", "POST", f"/quotes/{own['id']}/approve").json()["status"] == "approved"


def approved_quote(api, **kw) -> dict:
    created = quote(api, **kw)
    assert (
        api(kw.get("who", "ayse.yilmaz"), "POST", f"/quotes/{created['id']}/submit").json()[
            "status"
        ]
        == "approved"
    )
    return created


def test_sale_flow_stock_and_cancel(api, engine):
    stock_before = product(api, "FRN-KNV-10")["stock"]
    draft = quote(api)
    assert api("ayse.yilmaz", "POST", "/sales", json={"quote_id": draft["id"]}).json()["code"] == (
        "quote_not_approved"
    )
    api("ayse.yilmaz", "POST", f"/quotes/{draft['id']}/submit")
    sale = api("ayse.yilmaz", "POST", "/sales", json={"quote_id": draft["id"], "version_no": 1})
    assert sale.status_code == 201, sale.text
    sale = sale.json()
    assert sale["sale_number"].startswith("STS-") and sale["grand_total"] == "321480.00"
    assert sale["allowed_actions"] == ["cancel"]
    assert product(api, "FRN-KNV-10")["stock"] == stock_before - 2
    assert api("ayse.yilmaz", "GET", f"/quotes/{draft['id']}").json()["status"] == "converted"
    again = api("ayse.yilmaz", "POST", "/sales", json={"quote_id": draft["id"]})
    assert again.json()["code"] == "quote_already_converted"
    [(_, completed)] = events(engine, "SaleCompleted")
    assert completed["team_manager"]["full_name"] == "Can Demir"

    assert api("ayse.yilmaz", "POST", f"/sales/{sale['id']}/cancel", json={}).json()["code"] == (
        "reason_required"
    )
    cancelled = api(
        "ayse.yilmaz", "POST", f"/sales/{sale['id']}/cancel", json={"reason": "Müşteri vazgeçti"}
    ).json()
    assert cancelled["status"] == "cancelled"
    assert product(api, "FRN-KNV-10")["stock"] == stock_before
    [(_, payload)] = events(engine, "SaleCancelled")
    assert payload["returned_stock"] == [
        {"product_id": product(api, "FRN-KNV-10")["id"], "sku": "FRN-KNV-10", "quantity": 2}
    ]


def test_late_cancel_needs_manager(api, engine):
    created = approved_quote(api)
    sale = api("ayse.yilmaz", "POST", "/sales", json={"quote_id": created["id"]}).json()
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE sales SET sold_at = now() - interval '31 days' WHERE id = :id"),
            {"id": sale["id"]},
        )
    r = api("ayse.yilmaz", "POST", f"/sales/{sale['id']}/cancel", json={"reason": "Geç iade"})
    assert r.status_code == 403 and r.json()["code"] == "cancel_window_expired"
    r = api("can.demir", "POST", f"/sales/{sale['id']}/cancel", json={"reason": "Yönetici onayı"})
    assert r.json()["status"] == "cancelled"


def test_insufficient_stock_changes_nothing(api):
    shock = product(api, "SGT-SOK-05")  # stok 2
    created = approved_quote(api, lines=[{"product_id": shock["id"], "quantity": 3}], header="0")
    r = api("ayse.yilmaz", "POST", "/sales", json={"quote_id": created["id"]})
    assert r.status_code == 409 and r.json()["code"] == "insufficient_stock"
    assert r.json()["errors"][0]["available"] == 2
    assert product(api, "SGT-SOK-05")["stock"] == 2
    assert api("ayse.yilmaz", "GET", f"/quotes/{created['id']}").json()["status"] == "approved"


def test_expired_quote_is_marked_and_rejected(api, engine):
    created = approved_quote(api)
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE quote_versions SET valid_until = current_date - 1 WHERE quote_id = :id"),
            {"id": created["id"]},
        )
    r = api("ayse.yilmaz", "POST", "/sales", json={"quote_id": created["id"]})
    assert r.json()["code"] == "quote_expired"
    assert api("ayse.yilmaz", "GET", f"/quotes/{created['id']}").json()["status"] == "expired"


def test_scope_and_usage_guards(api):
    created = approved_quote(api)
    assert api("mert.kaya", "GET", f"/quotes/{created['id']}").status_code == 404
    assert api("mert.kaya", "POST", "/sales", json={"quote_id": created["id"]}).status_code == 404
    customer_id = created["customer_id"]
    r = api("can.demir", "DELETE", f"/customers/{customer_id}")
    assert r.status_code == 409 and r.json()["code"] == "resource_in_use"
    oven = product(api, "FRN-KNV-10")
    assert api("admin", "DELETE", f"/products/{oven['id']}").json()["code"] == "resource_in_use"
    api("admin", "POST", f"/products/{oven['id']}/deactivate")
    lines = [{"product_id": oven["id"], "quantity": 1}]
    body = {"customer_id": customer_id, "valid_until": VALID, "lines": lines}
    r = api("ayse.yilmaz", "POST", "/quotes", json=body)
    assert r.status_code == 422 and r.json()["code"] == "product_inactive"
    # Pasif ürün daha önce onaylanmış teklifte satılabilir (is-kurallari §5).
    assert api("ayse.yilmaz", "POST", "/sales", json={"quote_id": created["id"]}).status_code == 201


def test_concurrent_sales_of_same_quote_create_one_sale(api):
    """ADR-0009: aynı teklif iki paralel istekte → tek satış, diğeri 409."""
    created = approved_quote(api)
    api("ayse.yilmaz", "GET", "/auth/me")  # token'ı önceden al (iş parçacıkları paylaşsın)
    results = []
    barrier = threading.Barrier(2)

    def sell():
        barrier.wait()
        results.append(api("ayse.yilmaz", "POST", "/sales", json={"quote_id": created["id"]}))

    threads = [threading.Thread(target=sell) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    codes = sorted(r.status_code for r in results)
    assert codes == [201, 409]
    loser = next(r for r in results if r.status_code == 409).json()["code"]
    assert loser in {"quote_already_converted", "sale_in_progress"}


def test_competing_sales_never_oversell(api):
    """İki teklif aynı ürünün toplam stoğunu aşıyor: biri satılır, diğeri insufficient_stock."""
    shock = product(api, "SGT-SOK-05")  # stok 2
    lines = [{"product_id": shock["id"], "quantity": 2}]
    first = approved_quote(api, lines=lines, header="0")
    second = approved_quote(api, who="mert.kaya", lines=lines, header="0")
    api("ayse.yilmaz", "GET", "/auth/me")
    api("mert.kaya", "GET", "/auth/me")
    results, barrier = [], threading.Barrier(2)

    def sell(who, quote_id):
        barrier.wait()
        results.append(api(who, "POST", "/sales", json={"quote_id": quote_id}))

    threads = [
        threading.Thread(target=sell, args=("ayse.yilmaz", first["id"])),
        threading.Thread(target=sell, args=("mert.kaya", second["id"])),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(r.status_code for r in results) == [201, 409]
    assert product(api, "SGT-SOK-05")["stock"] == 0


def _use_previewer(app, previewer) -> None:
    container = app.state.container
    container.__dict__.pop("quotes", None)
    container.__dict__["quote_previewer"] = previewer


def test_preview_sends_snapshot_and_respects_scope(api, app):
    class FakePreviewer:
        requests: list = []

        def render(self, request, correlation_id):
            self.requests.append((request, correlation_id))
            return b"%PDF-onizleme"

    fake = FakePreviewer()
    _use_previewer(app, fake)
    created = quote(api)
    path = f"/quotes/{created['id']}/versions/1/preview"
    r = api("ayse.yilmaz", "POST", path)
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content == b"%PDF-onizleme"
    request, correlation_id = fake.requests[0]
    assert request["quote"]["quote_number"] == created["quote_number"]
    assert len(request["quote"]["lines"]) == 2
    assert correlation_id
    assert api("mert.kaya", "POST", path).status_code == 404
    assert (
        api("ayse.yilmaz", "POST", f"/quotes/{created['id']}/versions/9/preview").status_code == 404
    )
    assert len(fake.requests) == 1


def test_preview_returns_503_when_pdf_service_is_down(api, app, amqp_url):
    from crm.modules.quotes.adapters.outbound.rpc_preview import RabbitRpcPreviewRenderer
    from crm_messaging.rpc import RpcClient
    from crm_messaging.topology import PDF_RPC_EXCHANGE

    client = RpcClient(amqp_url, PDF_RPC_EXCHANGE, "pdf.rpc.render-preview", timeout=2)
    _use_previewer(app, RabbitRpcPreviewRenderer(client))
    created = quote(api)
    r = api("ayse.yilmaz", "POST", f"/quotes/{created['id']}/versions/1/preview")
    assert r.status_code == 503
    assert r.json()["code"] == "pdf_preview_unavailable"
    # ana işlemler etkilenmez
    assert api("ayse.yilmaz", "GET", f"/quotes/{created['id']}").status_code == 200
