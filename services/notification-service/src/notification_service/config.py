from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="NOTIFICATION_", extra="ignore")

    log_level: str = "INFO"
    database_url: str = "postgresql+psycopg://notification_app:x@localhost:5432/notification"
    migrator_database_url: str | None = None
    amqp_url: str = "amqp://crm:crm@localhost:5672/%2F"
    redis_url: str = "redis://localhost:6379/0"
    jwt_public_keys: str = ""
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    mail_from: str = "CRM Bildirim <bildirim@crm.local>"
    # WebSocket bağlantısında izin verilen Origin'ler (virgülle). Boşsa Origin kontrolü yapılmaz.
    allowed_origins: str = "http://localhost:8080"
    heartbeat_file: str = "/tmp/heartbeat"


@lru_cache
def get_settings() -> Settings:
    return Settings()
