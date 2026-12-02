"""PDF Service entegrasyon testleri: gerçek PostgreSQL, RabbitMQ (crm_test vhost) ve WeasyPrint."""

from __future__ import annotations

import os
import subprocess
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import unquote, urlparse

import httpx
import jwt
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, text

from pdf_service.composition import Container
from pdf_service.config import Settings
from pdf_service.entrypoints.api import create_app

ROOT = Path(__file__).resolve().parents[4]
SERVICE = Path(__file__).resolve().parents[2]
ADMIN_URL = os.environ.get(
    "TEST_ADMIN_DATABASE_URL", "postgresql+psycopg://postgres:postgres-dev@localhost:5432/postgres"
)
AMQP_URL = os.environ.get("TEST_AMQP_URL", "amqp://crm:rabbit-dev@localhost:5672/crm_test")
RABBIT_API = os.environ.get("TEST_RABBITMQ_API", "http://localhost:15672/api")


def pytest_collection_modifyitems(items):
    for item in items:
        item.add_marker(pytest.mark.integration)


@pytest.fixture(scope="session")
def database_url() -> str:
    admin = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text("DROP DATABASE IF EXISTS pdf_test WITH (FORCE)"))
        conn.execute(text("CREATE DATABASE pdf_test"))
    admin.dispose()
    url = make_url(ADMIN_URL).set(database="pdf_test").render_as_string(hide_password=False)
    config = Config(str(SERVICE / "alembic.ini"))
    config.set_main_option("script_location", str(SERVICE / "migrations"))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(config, "head")
    return url


@pytest.fixture(scope="session")
def amqp_url() -> str:
    parsed = urlparse(AMQP_URL)
    vhost = unquote(parsed.path.lstrip("/"))
    auth = (unquote(parsed.username or "guest"), unquote(parsed.password or "guest"))
    with httpx.Client(base_url=RABBIT_API, auth=auth, timeout=10) as api:
        api.put(f"/vhosts/{vhost}").raise_for_status()
        api.put(
            f"/permissions/{vhost}/{auth[0]}", json={"configure": ".*", "write": ".*", "read": ".*"}
        ).raise_for_status()
    return AMQP_URL


@pytest.fixture(scope="session")
def keys(tmp_path_factory):
    folder = tmp_path_factory.mktemp("keys")
    subprocess.run(
        [str(ROOT / "deploy/scripts/gen-jwt-keys.sh"), str(folder)], check=True, capture_output=True
    )
    return folder


@pytest.fixture
def settings(database_url, keys, tmp_path) -> Settings:
    engine = create_engine(database_url)
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE documents, processed_messages"))
    engine.dispose()
    return Settings(
        database_url=database_url,
        jwt_public_keys=f"k1={keys / 'jwt_public.pem'}",
        files_dir=str(tmp_path / "files"),
    )


@pytest.fixture
def container(settings):
    c = Container(settings)
    yield c
    c.engine.dispose()


@pytest.fixture
def client(settings):
    return TestClient(create_app(settings))


@pytest.fixture
def token(keys):
    private = (keys / "jwt_private.pem").read_text()

    def make(user_id: uuid.UUID, role: str = "sales_rep", team_id: uuid.UUID | None = None) -> str:
        now = datetime.now(UTC)
        claims = {
            "sub": str(user_id),
            "role": role,
            "team_id": str(team_id) if team_id else None,
            "iss": "crm",
            "aud": "crm-platform",
            "iat": now,
            "exp": now + timedelta(minutes=15),
            "jti": str(uuid.uuid4()),
        }
        return jwt.encode(claims, private, algorithm="RS256", headers={"kid": "k1"})

    return make
