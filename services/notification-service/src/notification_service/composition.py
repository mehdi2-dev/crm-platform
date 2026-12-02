"""Notification Service bağımlılıkları."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cached_property

import redis
import redis.asyncio as aioredis
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from crm_common.jwt import TokenVerifier, load_public_keys
from notification_service.adapters.outbound.delivery import RedisPusher, SmtpMailer
from notification_service.adapters.outbound.store import SqlNotificationStore
from notification_service.config import Settings


def run_after_commit(session: Session) -> None:
    """Commit sonrası işleri çalıştırır (ör. WebSocket push); rollback'te atılırlar."""
    callbacks = session.info.pop("after_commit", [])
    for callback in callbacks:
        callback()


def discard_after_commit(session: Session) -> None:
    session.info.pop("after_commit", None)


def register_after_commit(session: Session):
    return lambda callback: session.info.setdefault("after_commit", []).append(callback)


@dataclass
class Container:
    settings: Settings

    @cached_property
    def engine(self) -> Engine:
        return create_engine(self.settings.database_url, pool_pre_ping=True)

    @cached_property
    def session_factory(self) -> sessionmaker[Session]:
        factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        event.listen(factory, "after_commit", run_after_commit)
        event.listen(factory, "after_rollback", discard_after_commit)
        return factory

    @contextmanager
    def store(self, commit: bool = False) -> Iterator[SqlNotificationStore]:
        with self.session_factory() as session:
            yield SqlNotificationStore(session)
            if commit:
                session.commit()

    @cached_property
    def verifier(self) -> TokenVerifier:
        return TokenVerifier(load_public_keys(self.settings.jwt_public_keys))

    @cached_property
    def redis(self) -> redis.Redis:
        return redis.Redis.from_url(self.settings.redis_url, socket_timeout=1)

    @cached_property
    def async_redis(self) -> aioredis.Redis:
        return aioredis.Redis.from_url(self.settings.redis_url)

    @cached_property
    def pusher(self) -> RedisPusher:
        return RedisPusher(self.redis)

    @cached_property
    def mailer(self) -> SmtpMailer:
        return SmtpMailer(self.settings.smtp_host, self.settings.smtp_port, self.settings.mail_from)

    @cached_property
    def allowed_origins(self) -> frozenset[str]:
        return frozenset(o.strip() for o in self.settings.allowed_origins.split(",") if o.strip())
