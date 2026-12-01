"""Ana CRM ayarları (ortam değişkenleri, `CRM_` önekiyle)."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CRM_", env_file=".env", extra="ignore")

    service_name: str = "crm"
    log_level: str = "INFO"
    database_url: str = "postgresql+psycopg://crm_app:crm_app@localhost:5432/crm"
    migrator_database_url: str | None = None
    amqp_url: str = "amqp://crm:crm@localhost:5672/%2F"
    db_pool_size: int = 10
    heartbeat_file: str = "/tmp/heartbeat"


@lru_cache
def get_settings() -> Settings:
    return Settings()
