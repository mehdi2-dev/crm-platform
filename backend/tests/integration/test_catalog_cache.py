"""Katalog cache'i (ADR-0023): gerçek Redis, commit sonrası invalidation, fail-open."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import text

from crm.entrypoints.cli import DEMO_DOMAIN
from crm.modules.catalog.adapters.outbound.cache import VERSION_KEY

PASSWORD = "Demo-Parola-2026"


@pytest.fixture
def api(client):
    tokens = {}

    def call(who: str, method: str, path: str, **kwargs):
        if who not in tokens:
            r = client.post(
                "/api/v1/auth/login", json={"email": f"{who}@{DEMO_DOMAIN}", "password": PASSWORD}
            )
            tokens[who] = r.json()["access_token"]
        headers = {"Authorization": f"Bearer {tokens[who]}"}
        return client.request(method, f"/api/v1{path}", headers=headers, **kwargs)

    return call


def catalog_keys(app) -> list[bytes]:
    """Yalnızca geçerli sürümün anahtarları; eski sürümler okunmaz, TTL ile düşer."""
    return list(app.state.container.redis.scan_iter(f"crm:catalog:v{version(app)}:*"))


def version(app) -> int:
    return int(app.state.container.redis.get(VERSION_KEY) or 0)


def test_reads_are_cached_and_writes_invalidate_after_commit(api, app, engine):
    start = version(app)
    oven = api("ayse.yilmaz", "GET", "/products?q=FRN-KNV-10").json()["items"][0]
    api("ayse.yilmaz", "GET", f"/products/{oven['id']}")
    api("ayse.yilmaz", "GET", "/categories")
    assert len(catalog_keys(app)) == 3

    # Cache'ten okunduğunu kanıtla: DB'yi doğrudan değiştir, yanıt eski kalmalı.
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE products SET name = 'DB değişti' WHERE id = :id"), {"id": oven["id"]}
        )
    assert api("ayse.yilmaz", "GET", f"/products/{oven['id']}").json()["name"] == oven["name"]

    # Uygulama üzerinden yazma commit olunca sürüm artar; yeni değer hemen görünür.
    r = api("admin", "PATCH", f"/products/{oven['id']}", json={"unit_price": "151000.00"})
    assert r.status_code == 200
    assert version(app) == start + 1
    fresh = api("ayse.yilmaz", "GET", f"/products/{oven['id']}").json()
    assert fresh["unit_price"] == "151000.00" and fresh["name"] == "DB değişti"


def test_failed_write_does_not_invalidate(api, app):
    oven = api("ayse.yilmaz", "GET", "/products?q=FRN-KNV-10").json()["items"][0]
    start = version(app)
    r = api("admin", "PATCH", f"/products/{oven['id']}", json={"unit_price": "-1"})
    assert r.status_code == 422
    assert version(app) == start


def test_sale_and_cancel_refresh_cached_stock(api):
    oven = api("ayse.yilmaz", "GET", "/products?q=FRN-KNV-10").json()["items"][0]
    before = api("ayse.yilmaz", "GET", f"/products/{oven['id']}").json()["stock"]
    customer = api(
        "ayse.yilmaz",
        "POST",
        "/customers",
        json={
            "type": "corporate",
            "company_name": "Cache A.Ş.",
            "tax_office": "Kadıköy",
            "tax_number": "1234567890",
        },
    ).json()["id"]
    quote = api(
        "ayse.yilmaz",
        "POST",
        "/quotes",
        json={
            "customer_id": customer,
            "valid_until": (date.today() + timedelta(days=10)).isoformat(),
            "lines": [{"product_id": oven["id"], "quantity": 2}],
        },
    ).json()
    api("ayse.yilmaz", "POST", f"/quotes/{quote['id']}/submit")  # indirim yok: otomatik onay
    sale = api("ayse.yilmaz", "POST", "/sales", json={"quote_id": quote["id"]})
    assert sale.status_code == 201, sale.text
    assert api("ayse.yilmaz", "GET", f"/products/{oven['id']}").json()["stock"] == before - 2
    cancel = api(
        "can.demir",
        "POST",
        f"/sales/{sale.json()['id']}/cancel",
        json={"reason": "Müşteri vazgeçti"},
    )
    assert cancel.status_code == 200, cancel.text
    assert api("ayse.yilmaz", "GET", f"/products/{oven['id']}").json()["stock"] == before


def test_redis_down_falls_back_to_database(api, app, monkeypatch):
    import redis

    def broken(*_args, **_kwargs):
        raise redis.ConnectionError("kapalı")

    client = app.state.container.redis
    for name in ("get", "set", "incr"):
        monkeypatch.setattr(client, name, broken)
    items = api("ayse.yilmaz", "GET", "/products").json()["items"]
    assert items
    r = api("admin", "PATCH", f"/products/{items[0]['id']}", json={"unit_price": "99.00"})
    assert r.status_code == 200
