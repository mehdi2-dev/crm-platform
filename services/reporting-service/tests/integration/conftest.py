"""Reporting Service entegrasyon testleri: gerçek PostgreSQL ve geçici dosya klasörü."""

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

from reporting_service.composition import Container
from reporting_service.config import Settings
from reporting_service.entrypoints.api import create_app

ROOT = Path(__file__).resolve().parents[4]
SERVICE = Path(__file__).resolve().parents[2]
ADMIN_URL = os.environ.get(
    "TEST_ADMIN_DATABASE_URL", "postgresql+psycopg://postgres:postgres-dev@localhost:5432/postgres"
)


def pytest_collection_modifyitems(items):
    for item in items:
        item.add_marker(pytest.mark.integration)


@pytest.fixture(scope="session")
def database_url() -> str:
    admin = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text("DROP DATABASE IF EXISTS reporting_test WITH (FORCE)"))
        conn.execute(text("CREATE DATABASE reporting_test"))
    admin.dispose()
    url = make_url(ADMIN_URL).set(database="reporting_test").render_as_string(hide_password=False)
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
def settings(database_url, keys, tmp_path) -> Settings:
    engine = create_engine(database_url)
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE sale_line_facts, sales_facts, quote_facts, report_jobs, outbox, "
                "processed_messages"
            )
        )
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
