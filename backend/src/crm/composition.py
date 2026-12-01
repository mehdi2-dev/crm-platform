"""Bağımlılık bağlama (composition root). Adaptörler burada port'lara takılır."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from crm.config import Settings
from crm.platform.clock import SystemClock
from crm.platform.db import make_engine, make_session_factory
from crm.platform.uow import SqlAlchemyUnitOfWork
from crm_messaging.idempotency import Handler


@dataclass
class Container:
    settings: Settings

    @cached_property
    def engine(self) -> Engine:
        return make_engine(self.settings.database_url, pool_size=self.settings.db_pool_size)

    @cached_property
    def session_factory(self) -> sessionmaker[Session]:
        return make_session_factory(self.engine)

    @cached_property
    def clock(self) -> SystemClock:
        return SystemClock()

    def unit_of_work(self) -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(self.session_factory)

    def consumer_handlers(self) -> dict[str, Handler]:
        """`crm-consumer` kuyruk adı → handler. Modüller geldikçe burada bağlanır
        (`crm.lead-assigned` → tasks, `crm.report-*` → reporting_requests)."""
        return {}
