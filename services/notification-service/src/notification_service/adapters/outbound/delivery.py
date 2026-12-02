"""Anlık iletim (Redis pub/sub) ve e-posta (SMTP) adaptörleri."""

from __future__ import annotations

import json
import logging
import smtplib
import uuid
from email.message import EmailMessage
from typing import Any

import redis

logger = logging.getLogger(__name__)


def channel(user_id: uuid.UUID | str) -> str:
    return f"notifications.user.{user_id}"


class RedisPusher:
    """`notification-api` instance'ları bu kanala abone olup bağlı soketlere iletir (ADR-0016)."""

    def __init__(self, client: redis.Redis) -> None:
        self._r = client

    def push(self, user_id: uuid.UUID, message: dict[str, Any]) -> None:
        try:
            self._r.publish(channel(user_id), json.dumps(message, default=str))
        except redis.RedisError:
            logger.warning("Anlık bildirim yayınlanamadı; kullanıcı listeden görecek")


class SmtpMailer:
    def __init__(self, host: str, port: int, sender: str, timeout: float = 10) -> None:
        self._host, self._port, self._sender, self._timeout = host, port, sender, timeout

    def send(self, to: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = self._sender, to, subject
        message.set_content(body)
        with smtplib.SMTP(self._host, self._port, timeout=self._timeout) as smtp:
            smtp.send_message(message)
