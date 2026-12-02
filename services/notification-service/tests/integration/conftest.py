"""Notification Service entegrasyon testleri: gerçek PostgreSQL ve Redis."""

from __future__ import annotations

import os
import subprocess
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, text

from notification_service.config import Settings
from notification_service.entrypoints.api import create_app

ROOT = Path(__file__).resolve().parents[4]
SERVICE = Path(__file__).resolve().parents[2]
ADMIN_URL = os.environ.get(
    "TEST_ADMIN_DATABASE_URL", "postgresql+psycopg://postgres:postgres-dev@localhost:5432/postgres"
)
REDIS_URL = os.environ.get("TEST_NOTIFICATION_REDIS_URL", "redis://localhost:6379/14")


def pytest_collection_modifyitems(items):
    for item in items:
        item.add_marker(pytest.mark.integration)


@pytest.fixture(scope="session")
def database_url() -> str:
    admin = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text("DROP DATABASE IF EXISTS notification_test WITH (FORCE)"))
        conn.execute(text("CREATE DATABASE notification_test"))
    admin.dispose()
    url = (
        make_url(ADMIN_URL).set(database="notification_test").render_as_string(hide_password=False)
    )
    config = Config(str(SERVICE / "alembic.ini"))
    config.set_main_option("script_location", str(SERVICE / "migrations"))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(config, "head")
    return url


@pytest.fixture(scope="session")
def keys(tmp_path_factory):
    folder = tmp_path_factory.mktemp("keys")
    subprocess.run(
        [str(ROOT / "deploy/scripts/gen-jwt-keys.sh"), str(folder)], check=True, capture_output=True
    )
    return folder


@pytest.fixture
def app(database_url, keys):
    engine = create_engine(database_url)
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE notifications, email_deliveries, processed_messages CASCADE"))
    engine.dispose()
    settings = Settings(
        database_url=database_url,
        redis_url=REDIS_URL,
        jwt_public_keys=f"k1={keys / 'jwt_public.pem'}",
        allowed_origins="http://localhost:8080",
    )
    return create_app(settings)


@pytest.fixture
def client(app):
    return TestClient(app)


@pytest.fixture
def token(keys):
    private = (keys / "jwt_private.pem").read_text()

    def make(user_id: uuid.UUID, ttl: timedelta = timedelta(minutes=15)) -> str:
        now = datetime.now(UTC)
        return jwt.encode(
            {
                "sub": str(user_id),
                "role": "sales_rep",
                "team_id": None,
                "iss": "crm",
                "aud": "crm-platform",
                "iat": now,
                "exp": now + ttl,
                "jti": str(uuid.uuid4()),
            },
            private,
            algorithm="RS256",
            headers={"kid": "k1"},
        )

    return make
