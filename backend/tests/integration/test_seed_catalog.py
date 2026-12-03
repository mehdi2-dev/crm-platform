"""`seed-catalog`: var olan veritabanına demo kataloğunu tekrar çalıştırılabilir şekilde ekler."""

from __future__ import annotations

from sqlalchemy import text

from crm.entrypoints.cli import DEMO_CATALOG, seed_catalog


def test_seed_catalog_is_idempotent(app, engine, capsys):
    expected = sum(len(items) for items in DEMO_CATALOG.values())
    with (
        engine.begin() as conn
    ):  # seed-demo kataloğu ekledi; bir ürünü silip eksik veriyi taklit et
        conn.execute(text("DELETE FROM stock_movements"))
        conn.execute(text("DELETE FROM products WHERE sku = 'HZM-KURULUM'"))
    seed_catalog(app.state.container)
    seed_catalog(app.state.container)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM products")).scalar() == expected
        assert conn.execute(text("SELECT count(DISTINCT sku) FROM products")).scalar() == expected
    assert "1 ürün eklendi" in capsys.readouterr().err
