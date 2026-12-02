"""notification-api: `uvicorn notification_service.entrypoints.api:app`"""

from __future__ import annotations

from fastapi import FastAPI

from crm_common.health import database_check, health_router
from crm_common.http import CorrelationIdMiddleware, install_error_handlers
from crm_common.logging import configure_logging
from notification_service.adapters.inbound.http.api import router
from notification_service.composition import Container
from notification_service.config import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging("notification-api", settings.log_level)
    container = Container(settings)
    app = FastAPI(
        title="Notification Service",
        version="0.1.0",
        docs_url="/api/v1/notifications/docs",
        openapi_url="/api/v1/notifications/openapi.json",
        redoc_url=None,
    )
    app.state.container = container
    app.add_middleware(CorrelationIdMiddleware)
    install_error_handlers(app)
    app.include_router(health_router({"database": database_check(container.engine)}))
    app.include_router(router)
    return app


app = create_app()
