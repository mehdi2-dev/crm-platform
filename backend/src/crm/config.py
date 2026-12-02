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
    redis_url: str = "redis://localhost:6379/0"
    db_pool_size: int = 10
    heartbeat_file: str = "/tmp/heartbeat"

    # JWT (ADR-0004). Private key yalnızca crm-api'ye mount edilir.
    jwt_private_key_file: str | None = None
    jwt_kid: str = "k1"
    # Doğrulama anahtarları: "kid=yol" çiftleri, virgülle (rotasyon için birden fazla).
    jwt_public_keys: str = ""
    cookie_secure: bool = True
    bcrypt_rounds: int = 12

    # Sistem durumu (ADR-0025): "ad=url" çiftleri, virgülle; Compose DNS adları.
    health_targets: str = (
        "notification-api=http://notification-api:8000/health/ready,"
        "pdf-api=http://pdf-api:8000/health/ready,"
        "reporting-api=http://reporting-api:8000/health/ready"
    )
    health_timeout_seconds: float = 2.0
    rabbitmq_api_url: str = "http://rabbitmq:15672/api"


@lru_cache
def get_settings() -> Settings:
    return Settings()
