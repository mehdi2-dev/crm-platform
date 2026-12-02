from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="REPORTING_", extra="ignore")

    log_level: str = "INFO"
    database_url: str = "postgresql+psycopg://reporting_app:x@localhost:5432/reporting"
    migrator_database_url: str | None = None
    amqp_url: str = "amqp://crm:crm@localhost:5672/%2F"
    jwt_public_keys: str = ""
    files_dir: str = "/data/reports"
    heartbeat_file: str = "/tmp/heartbeat"


@lru_cache
def get_settings() -> Settings:
    return Settings()
