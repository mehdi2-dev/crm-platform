"""Notification veritabanı migration'ları; şema sahibi `notification_migrator` ile çalışır."""

from __future__ import annotations

from alembic import context
from sqlalchemy import create_engine

from notification_service.adapters.outbound.models import metadata
from notification_service.config import get_settings

target_metadata = metadata


def _url() -> str:
    explicit = context.config.get_main_option("sqlalchemy.url")
    if explicit:
        return explicit
    settings = get_settings()
    return settings.migrator_database_url or settings.database_url


with create_engine(_url()).connect() as connection:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()
