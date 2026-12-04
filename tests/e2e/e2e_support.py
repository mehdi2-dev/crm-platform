"""E2E yardımcıları (conftest ve testler ortak kullanır)."""

from __future__ import annotations

import os
import subprocess
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
BASE = os.environ.get("E2E_BASE_URL", "").rstrip("/")
API = "/api/v1"
DOMAIN = "demo.crm.local"


def env_value(name: str, default: str | None = None) -> str:
    """Önce ortam değişkeni, sonra `.env`."""
    if os.environ.get(name):
        return os.environ[name]
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if line.startswith(f"{name}="):
                return line.split("=", 1)[1].strip()
    if default is not None:
        return default
    raise RuntimeError(f"{name} bulunamadı (ortam değişkeni veya .env)")


def password() -> str:
    return os.environ.get("E2E_PASSWORD") or env_value("SEED_PASSWORD")


def eventually[T](check: Callable[[], T | None], timeout: float = 60, interval: float = 1) -> T:
    """`check` falsy olmayan bir değer döndürene kadar bekler; süre dolarsa son durumu yazar."""
    deadline = time.monotonic() + timeout
    last: Any = None
    while True:
        try:
            last = check()
            if last:
                return last
        except (AssertionError, httpx.HTTPError) as exc:
            last = exc
        if time.monotonic() >= deadline:
            pytest.fail(f"{timeout:g} sn içinde gerçekleşmedi; son durum: {last!r}")
        time.sleep(interval)


@dataclass
class User:
    """Giriş yapmış demo kullanıcısı: token'lı httpx istemcisi ve kimliği."""

    email: str
    id: str
    role: str
    team_id: str | None
    http: httpx.Client

    def get(self, path: str, **kw) -> httpx.Response:
        return self.http.get(path, **kw)

    def post(self, path: str, json: Any = None, **kw) -> httpx.Response:
        return self.http.post(path, json=json, **kw)

    def request(self, method: str, path: str, json: Any = None) -> httpx.Response:
        return self.http.request(method, path, json=json)

    def ok(self, method: str, path: str, json: Any = None, status: int = 200) -> dict:
        r = self.http.request(method, path, json=json)
        assert r.status_code == status, f"{method} {path} → {r.status_code}: {r.text}"
        return r.json() if r.content else {}


def login(local_part: str) -> User:
    email = f"{local_part}@{DOMAIN}"
    client = httpx.Client(base_url=BASE, timeout=15)
    r = client.post(f"{API}/auth/login", json={"email": email, "password": password()})
    assert r.status_code == 200, f"{email} giriş yapamadı: {r.text}"
    body = r.json()
    client.headers["Authorization"] = f"Bearer {body['access_token']}"
    user = body["user"]
    return User(email, str(user["id"]), user["role"], user.get("team_id"), client)


def unique_tax_number() -> str:
    """Vergi no 10 hane ve açık kayıtlar arasında tekil olmalı."""
    return "9" + str(uuid.uuid4().int)[:9]


def product_id(user: User, sku: str) -> str:
    r = user.get(f"{API}/products", params={"q": sku})
    assert r.status_code == 200, r.text
    match = [p for p in r.json()["items"] if p["sku"] == sku]
    assert match, f"{sku} ürünü yok; seed-demo çalıştı mı?"
    return match[0]["id"]


def create_customer(rep: User) -> dict[str, str]:
    """Lead → iletişim → nitelikli → kurumsal müşteri. {lead_id, customer_id} döner."""
    suffix = uuid.uuid4().hex[:8]
    lead = rep.ok(
        "POST",
        f"{API}/leads",
        {
            "contact_name": "E2E Test",
            "company_name": f"E2E Mutfak {suffix}",
            "email": f"e2e-{suffix}@ornek.com",
            "source": "website",
        },
        status=201,
    )
    for status in ("contacted", "qualified"):
        rep.ok("POST", f"{API}/leads/{lead['id']}/status", {"status": status})
    converted = rep.ok(
        "POST",
        f"{API}/leads/{lead['id']}/convert",
        {
            "customer": {
                "type": "corporate",
                "company_name": f"E2E Mutfak {suffix}",
                "tax_office": "Kadıköy",
                "tax_number": unique_tax_number(),
            }
        },
        status=201,
    )
    return {"lead_id": lead["id"], "customer_id": converted["customer_id"]}


def create_quote(
    rep: User, customer_id: str, discount: str = "5", sku: str = "HZM-KURULUM"
) -> dict:
    line = {"product_id": product_id(rep, sku), "quantity": 1, "discount_rate": discount}
    return rep.ok(
        "POST",
        f"{API}/quotes",
        {
            "customer_id": customer_id,
            "valid_until": "2030-12-31",
            "lines": [line],
        },
        status=201,
    )


def notifications(user: User, entity_id: str, kind: str | None = None) -> list[dict]:
    r = user.get(f"{API}/notifications", params={"page_size": 50})
    assert r.status_code == 200, r.text
    return [
        n
        for n in r.json()["items"]
        if n["entity_id"] == entity_id and (kind is None or n["type"] == kind)
    ]


class Compose:
    """Container durdurup başlatan yardımcı (kesinti testleri)."""

    def __init__(self) -> None:
        self.project = ["docker", "compose", "--project-directory", str(ROOT)]

    def run(self, *args: str, timeout: float = 300) -> str:
        result = subprocess.run(
            [*self.project, *args], capture_output=True, text=True, timeout=timeout, check=False
        )
        if result.returncode != 0:
            raise RuntimeError(f"docker compose {' '.join(args)}: {result.stderr.strip()}")
        return result.stdout

    def stop(self, *services: str) -> None:
        self.run("stop", *services)

    def start(self, *services: str) -> None:
        self.run("up", "-d", "--wait", "--no-deps", *services)

    @contextmanager
    def down(self, *services: str) -> Iterator[None]:
        """Blok boyunca servisleri durdurur; hata olsa da sonunda yeniden başlatır."""
        self.stop(*services)
        try:
            yield
        finally:
            self.start(*services)


def amqp_url() -> str:
    """Testler RabbitMQ'ya compose'un dışarı açtığı 127.0.0.1:5672 üzerinden bağlanır."""
    if os.environ.get("E2E_AMQP_URL"):
        return os.environ["E2E_AMQP_URL"]
    user = env_value("RABBITMQ_USER", "crm")
    secret = env_value("RABBITMQ_PASSWORD")
    return f"amqp://{user}:{secret}@127.0.0.1:5672/%2F"


def blocking_connection():
    """Testler için eşzamanlı bağlantı (basic_get, confirm). Uygulama kodu thread-safe
    `pika.Connection` kullanır; testte o karmaşıklığa gerek yok, uyarı bilinçli susturulur."""
    import warnings

    import pika

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        return pika.BlockingConnection(pika.URLParameters(amqp_url()))


def publish(
    event_type: str,
    routing_key: str,
    payload: dict,
    *,
    message_id: uuid.UUID,
    times: int = 1,
) -> None:
    """crm.events'e aynı zarfı `times` kez yayınlar (tekrar mesaj senaryosu).

    `event_type` zarftaki ad (ör. QuoteApprovalRequested), `routing_key` kuyruk bağlama
    anahtarıdır (ör. quote.approval_requested); outbox relay'i de böyle yayınlar.
    """

    from crm_messaging.envelope import Envelope
    from crm_messaging.topology import EVENTS_EXCHANGE

    envelope = Envelope(event_type, payload, producer="e2e-test", message_id=message_id)
    connection = blocking_connection()
    try:
        channel = connection.channel()
        channel.confirm_delivery()
        for _ in range(times):
            channel.basic_publish(
                EVENTS_EXCHANGE, routing_key, envelope.to_body(), envelope.properties()
            )
    finally:
        connection.close()


def take_from_dlq(queue: str, message_id: uuid.UUID) -> dict | None:
    """DLQ'dan yalnızca bu mesajı alır (ack); diğerlerine dokunmaz. Başlıkları döner."""
    connection = blocking_connection()
    try:
        channel = connection.channel()
        found = None
        others = []
        while True:
            method, props, _ = channel.basic_get(f"{queue}.dlq", auto_ack=False)
            if method is None:
                break
            if props.message_id == str(message_id):
                channel.basic_ack(method.delivery_tag)
                found = dict(props.headers or {})
                break
            others.append(method.delivery_tag)
        for tag in others:
            channel.basic_nack(tag, requeue=True)
        return found
    finally:
        connection.close()


def system_status(admin: User) -> dict:
    r = admin.get(f"{API}/admin/system-status")
    assert r.status_code == 200, r.text
    return r.json()


def queue_state(status: dict, name: str) -> dict:
    return next(q for q in status["broker"]["queues"] if q["name"] == name)
