"""Gerçek PostgreSQL 16 ve RabbitMQ 4.4 ile entegrasyon testleri.

Yerelde: `docker compose up -d postgres rabbitmq` sonra `uv run pytest -m integration`.
CI'da service container'ları aynı adresleri kullanır.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, make_url, text

from crm.platform.db import make_session_factory
from crm_messaging.connection import connect
from crm_messaging.topology import QUEUES, declare_all

ADMIN_URL = os.environ.get(
    "TEST_ADMIN_DATABASE_URL", "postgresql+psycopg://postgres:postgres-dev@localhost:5432/postgres"
)
AMQP_URL = os.environ.get("TEST_AMQP_URL", "amqp://crm:rabbit-dev@localhost:5672/%2F")
TEST_DB = "crm_test"
BACKEND = Path(__file__).resolve().parents[2]


def pytest_collection_modifyitems(items):
    for item in items:
        item.add_marker(pytest.mark.integration)


@pytest.fixture(scope="session")
def database_url() -> str:
    admin = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)"))
        conn.execute(text(f"CREATE DATABASE {TEST_DB}"))
    admin.dispose()
    url = make_url(ADMIN_URL).set(database=TEST_DB).render_as_string(hide_password=False)
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(config, "head")
    return url


@pytest.fixture(scope="session")
def engine(database_url: str) -> Engine:
    eng = create_engine(database_url)
    yield eng
    eng.dispose()


@pytest.fixture
def session_factory(engine):
    return make_session_factory(engine)


@pytest.fixture(autouse=True)
def clean_tables(engine):
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE outbox, processed_messages, audit_logs, refresh_tokens"))


@pytest.fixture(scope="session")
def amqp_url() -> str:
    connection = connect(AMQP_URL, name="pytest-setup")
    channel = connection.channel()
    declare_all(channel)
    connection.close()
    return AMQP_URL


@pytest.fixture
def amqp(amqp_url):
    """Test başına temiz kuyruklarla bir bağlantı."""
    connection = connect(amqp_url, name="pytest")
    channel = connection.channel()
    for spec in QUEUES:
        for name in (spec.name, spec.retry_queue, spec.dlq):
            channel.queue_purge(name)
    channel.close()
    yield connection
    connection.close()


def _get_one(connection, queue: str, timeout: float = 5.0):
    """Kuyruktan bir mesaj alır (ack'leyerek); gelmezse None."""
    import time

    channel = connection.channel()
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline:
            method, props, body = channel.basic_get(queue, auto_ack=True)
            if method is not None:
                return props, body
            time.sleep(0.1)
        return None
    finally:
        channel.close()


@pytest.fixture
def get_one():
    return _get_one
