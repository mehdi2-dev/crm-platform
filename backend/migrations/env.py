"""Alembic ortamı. Şema sahibi kullanıcıyla (`crm_migrator`) çalışır (er.md §4)."""

from __future__ import annotations

from alembic import context
from sqlalchemy import create_engine

import crm.platform.messaging_tables  # noqa: F401 - tabloları metadata'ya kaydeder
from crm.config import get_settings
from crm.platform.db import Base

target_metadata = Base.metadata


def _url() -> str:
    explicit = context.config.get_main_option("sqlalchemy.url")
    if explicit:  # testler kendi veritabanını verir
        return explicit
    settings = get_settings()
    return settings.migrator_database_url or settings.database_url


def run_migrations_offline() -> None:
    context.configure(url=_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(_url())
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
