"""Gateway smoke testi: çalışan compose'a karşı (mimari.md §7, ADR-0015).

Çalıştırma: `E2E_BASE_URL=http://localhost:8080 uv run pytest tests/e2e`
Parola `E2E_PASSWORD` ya da `.env` içindeki `SEED_PASSWORD`'dan okunur.
"""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from pathlib import Path

import httpx
import pytest

BASE = os.environ.get("E2E_BASE_URL")
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not BASE, reason="E2E_BASE_URL verilmedi (compose çalışmıyor olabilir)"),
]


def _password() -> str:
    if os.environ.get("E2E_PASSWORD"):
        return os.environ["E2E_PASSWORD"]
    env = Path(__file__).resolve().parents[2] / ".env"
    for line in env.read_text().splitlines():
        if line.startswith("SEED_PASSWORD="):
            return line.split("=", 1)[1].strip()
    raise RuntimeError("Demo parolası bulunamadı")


@pytest.fixture(scope="module")
def http():
    with httpx.Client(base_url=BASE, timeout=10) as client:
        yield client


@pytest.fixture(scope="module")
def token(http) -> str:
    r = http.post(
        "/api/v1/auth/login", json={"email": "ayse.yilmaz@demo.crm.local", "password": _password()}
    )
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_security_headers_and_correlation_id(http, token):
    r = http.get("/api/v1/products", headers=auth(token))
    assert r.status_code == 200
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert "server" not in r.headers or "nginx/" not in r.headers["server"]
    generated = r.headers["x-correlation-id"]
    assert generated
    mine = str(uuid.uuid4())
    echoed = http.get("/api/v1/products", headers={**auth(token), "X-Correlation-ID": mine})
    assert echoed.headers["x-correlation-id"] == mine


def test_routes_reach_each_service(http, token):
    assert http.get("/api/v1/notifications/unread-count", headers=auth(token)).status_code == 200
    pdf = http.get(f"/files/pdf/sales/{uuid.uuid4()}", headers=auth(token))
    assert pdf.status_code == 404 and pdf.json()["code"] == "document_not_found"
    report = http.get(f"/files/reports/{uuid.uuid4()}", headers=auth(token))
    assert report.status_code == 404 and report.json()["code"] == "report_not_found"
    assert http.post(f"/files/pdf/sales/{uuid.uuid4()}").status_code == 403
    home = http.get("/")
    assert home.status_code == 200 and "CRM Platformu" in home.text  # frontend gelene kadar
    assert http.get("/api/docs").status_code == 200


def test_internal_endpoints_are_hidden(http):
    assert http.get("/health/ready").status_code == 404
    assert http.get("/gateway/health").json() == {"status": "up"}


def test_body_size_limit(http, token):
    r = http.post("/api/v1/leads", headers=auth(token), content=b"x" * (1024 * 1024 + 10))
    assert r.status_code == 413


def test_websocket_through_gateway(token):
    import websockets

    async def run():
        url = BASE.replace("http", "ws", 1) + "/ws"
        async with websockets.connect(url, origin=BASE) as ws:
            await ws.send(json.dumps({"type": "auth", "token": token}))
            return json.loads(await asyncio.wait_for(ws.recv(), 5))

    message = asyncio.run(run())
    assert message["type"] == "auth_ok"


def test_spoofed_forwarded_for_cannot_bypass_login_limit(http):
    """Gateway X-Forwarded-For'u ezer: her denemede farklı sahte IP gönderilse de sayaç aynıdır."""
    email = f"yok-{uuid.uuid4().hex[:8]}@demo.crm.local"
    statuses = [
        http.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "yanlis-parola"},
            headers={"X-Forwarded-For": f"10.0.0.{i}"},
        ).status_code
        for i in range(6)
    ]
    assert statuses[:5] == [401] * 5
    assert statuses[5] == 429
