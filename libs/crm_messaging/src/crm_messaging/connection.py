"""pika 1.5 thread-safe `Connection` oluşturma (ADR-0002 spike sonucu)."""

from __future__ import annotations

import pika


def connection_parameters(url: str, *, name: str) -> pika.URLParameters:
    params = pika.URLParameters(url)
    params.heartbeat = 30
    params.blocked_connection_timeout = 60
    params.connection_attempts = 1
    params.client_properties = {"connection_name": name}
    return params


def connect(url: str, *, name: str, timeout: float = 10) -> pika.Connection:
    return pika.Connection(connection_parameters(url, name=name), timeout=timeout)
