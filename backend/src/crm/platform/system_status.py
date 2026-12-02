"""Sistem durumu (rest.md §2.12, ADR-0025): yardımcı servislerin `/health/ready` sonucu ve
RabbitMQ Management API'den kuyruk/DLQ sayıları.

Senkron REST çağrısıdır ve yalnızca okuma amaçlıdır: servis başına 2 sn timeout, retry yok.
Ulaşılamayan servis `down` görünür; yanıt yine 200'dür, sistem durumu ekranı kendisi
çökmez. Çağrılar paralel yapılır, toplam süre en yavaş servisle sınırlıdır.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, unquote, urlparse

import httpx

from crm.shared.domain.access import Actor
from crm_messaging.topology import QUEUES


@dataclass(frozen=True, slots=True)
class ServiceStatus:
    name: str
    status: str  # up | down
    latency_ms: int | None = None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class QueueStatus:
    name: str
    messages: int
    consumers: int
    dlq_messages: int


@dataclass(frozen=True, slots=True)
class BrokerStatus:
    status: str
    queues: list[QueueStatus] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class SystemStatus:
    checked_at: datetime
    services: list[ServiceStatus]
    broker: BrokerStatus


def parse_targets(raw: str) -> list[tuple[str, str]]:
    pairs = []
    for item in raw.split(","):
        name, _, url = item.strip().partition("=")
        if name and url:
            pairs.append((name.strip(), url.strip()))
    return pairs


class HttpHealthProbe:
    def __init__(self, client: httpx.Client) -> None:
        self._client = client

    def check(self, name: str, url: str) -> ServiceStatus:
        started = time.perf_counter()
        try:
            response = self._client.get(url)
        except httpx.TimeoutException:
            return ServiceStatus(name, "down", error="timeout")
        except httpx.HTTPError:
            return ServiceStatus(name, "down", error="unreachable")
        latency = round((time.perf_counter() - started) * 1000)
        if response.status_code != 200:
            return ServiceStatus(name, "down", latency, f"http_{response.status_code}")
        return ServiceStatus(name, "up", latency)


class RabbitManagementClient:
    """Yalnızca event kuyrukları (topoloji tanımındakiler) ve onların `.dlq`'ları listelenir."""

    def __init__(self, client: httpx.Client, api_url: str, amqp_url: str) -> None:
        parsed = urlparse(amqp_url)
        self._client = client
        self._api = api_url.rstrip("/")
        self._vhost = unquote(parsed.path.lstrip("/")) or "/"
        self._auth = (unquote(parsed.username or "guest"), unquote(parsed.password or "guest"))

    def status(self) -> BrokerStatus:
        try:
            response = self._client.get(
                f"{self._api}/queues/{quote(self._vhost, safe='')}",
                params={"columns": "name,messages,consumers"},
                auth=self._auth,
            )
            response.raise_for_status()
            rows: dict[str, dict[str, Any]] = {row["name"]: row for row in response.json()}
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return BrokerStatus("down")
        queues = [
            QueueStatus(
                name=spec.name,
                messages=int(rows.get(spec.name, {}).get("messages") or 0),
                consumers=int(rows.get(spec.name, {}).get("consumers") or 0),
                dlq_messages=int(rows.get(spec.dlq, {}).get("messages") or 0),
            )
            for spec in QUEUES
        ]
        return BrokerStatus("up", queues)


class SystemStatusService:
    def __init__(
        self,
        probe: HttpHealthProbe,
        broker: RabbitManagementClient,
        targets: list[tuple[str, str]],
        clock,
    ) -> None:
        self._probe = probe
        self._broker = broker
        self._targets = targets
        self._clock = clock

    def __call__(self, actor: Actor) -> SystemStatus:
        actor.require("settings.manage")
        with ThreadPoolExecutor(max_workers=len(self._targets) + 1) as pool:
            broker = pool.submit(self._broker.status)
            checks = [pool.submit(self._probe.check, name, url) for name, url in self._targets]
            services = [ServiceStatus("crm-api", "up")] + [c.result() for c in checks]
            return SystemStatus(self._clock.now().astimezone(UTC), services, broker.result())
