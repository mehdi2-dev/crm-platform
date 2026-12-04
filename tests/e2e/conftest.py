"""E2E ortak altyapısı: çalışan compose'a gateway üzerinden (mimari.md §13, ADR-0020).

- `E2E_BASE_URL` yoksa e2e testleri atlanır.
- Kesinti testleri container durdurur; yalnızca `E2E_OUTAGE=1` iken çalışır (CI'da açık).
- Parola `E2E_PASSWORD` ya da `.env` içindeki `SEED_PASSWORD`; RabbitMQ bilgileri de `.env`'den.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))  # testler `import e2e_support` diyebilsin

from e2e_support import BASE, Compose, User, login  # noqa: E402


@pytest.fixture(scope="session")
def users() -> Iterator[dict[str, User]]:
    """Demo ekipleri: Kurumsal Projeler (Can Demir; Ayşe, Mert), Bayi ve Perakende (Elif; Burak)."""
    if not BASE:
        pytest.skip("E2E_BASE_URL verilmedi (compose çalışmıyor olabilir)")
    people = {
        "admin": login("admin"),
        "ayse": login("ayse.yilmaz"),
        "mert": login("mert.kaya"),
        "can": login("can.demir"),
        "burak": login("burak.ozturk"),
        "elif": login("elif.sahin"),
    }
    yield people
    for user in people.values():
        user.http.close()


@pytest.fixture(scope="session")
def compose(users) -> Compose:
    if os.environ.get("E2E_OUTAGE") != "1":
        pytest.skip("Kesinti testleri container durdurur; E2E_OUTAGE=1 ile çalıştırın")
    return Compose()
