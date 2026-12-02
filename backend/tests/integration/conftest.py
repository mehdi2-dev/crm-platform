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
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, make_url, text

from crm.config import Settings
from crm.entrypoints.api import create_app
from crm.entrypoints.cli import seed_demo
from crm.modules.identity.domain.model import DEFAULT_ROLE_PERMISSIONS
from crm.platform.db import make_session_factory
from crm_messaging.connection import connect
from crm_messaging.topology import QUEUES, declare_all

ADMIN_URL = os.environ.get(
    "TEST_ADMIN_DATABASE_URL", "postgresql+psycopg://postgres:postgres-dev@localhost:5432/postgres"
)
# Testler ayrı bir vhost kullanır: compose'da çalışan consumer'lar test mesajlarını kapmasın.
AMQP_URL = os.environ.get("TEST_AMQP_URL", "amqp://crm:rabbit-dev@localhost:5672/crm_test")
RABBIT_API = os.environ.get("TEST_RABBITMQ_API", "http://localhost:15672/api")
TEST_DB = "crm_test"
BACKEND = Path(__file__).resolve().parents[2]
ROOT = BACKEND.parent
PASSWORD = "Demo-Parola-2026"
REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15")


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


def ensure_vhost(amqp_url: str) -> None:
    """Test vhost'unu Management API ile oluşturur (varsa dokunmaz)."""
    from urllib.parse import unquote, urlparse

    import httpx

    parsed = urlparse(amqp_url)
    vhost = unquote(parsed.path.lstrip("/")) or "/"
    if vhost == "/":
        return
    auth = (unquote(parsed.username or "guest"), unquote(parsed.password or "guest"))
    with httpx.Client(base_url=RABBIT_API, auth=auth, timeout=10) as api:
        api.put(f"/vhosts/{vhost}").raise_for_status()
        api.put(
            f"/permissions/{vhost}/{auth[0]}",
            json={"configure": ".*", "write": ".*", "read": ".*"},
        ).raise_for_status()


@pytest.fixture(scope="session")
def amqp_url() -> str:
    ensure_vhost(AMQP_URL)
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


# --- API fixture'ları (identity, leads, customers testleri) ---------------------------
@pytest.fixture(scope="session")
def keys(tmp_path_factory):
    import subprocess

    folder = tmp_path_factory.mktemp("keys")
    subprocess.run(
        [str(ROOT / "deploy/scripts/gen-jwt-keys.sh"), str(folder)], check=True, capture_output=True
    )
    return folder


@pytest.fixture
def app(database_url, keys, engine):
    with engine.begin() as conn:  # her test seed'lenmiş temiz bir veriyle başlar
        conn.execute(
            text(
                "TRUNCATE users, teams, leads, customers, product_categories, products, quotes, "
                "quote_versions, sales, audit_logs, refresh_tokens, outbox, processed_messages, "
                "role_permissions, system_settings CASCADE"
            )
        )
        conn.execute(
            text(
                "INSERT INTO system_settings (key, value, description) "
                "VALUES ('discount_approval_threshold', '\"15.00\"', 'İndirim onay eşiği')"
            )
        )
        conn.execute(
            text("INSERT INTO role_permissions VALUES (:r, :p)"),
            [
                {"r": str(role), "p": perm}
                for role, perms in DEFAULT_ROLE_PERMISSIONS.items()
                for perm in perms
            ],
        )
    settings = Settings(
        database_url=database_url,
        redis_url=REDIS_URL,
        jwt_private_key_file=str(keys / "jwt_private.pem"),
        jwt_public_keys=f"k1={keys / 'jwt_public.pem'}",
        cookie_secure=False,
        bcrypt_rounds=4,
    )
    application = create_app(settings)
    container = application.state.container
    container.redis.flushdb()
    seed_demo(container, PASSWORD)
    return application


@pytest.fixture
def client(app):
    return TestClient(app)
