"""crm-api: FastAPI uygulaması. `uvicorn crm.entrypoints.api:app`"""

from __future__ import annotations

from fastapi import APIRouter, FastAPI

from crm.composition import Container
from crm.config import Settings, get_settings
from crm.modules.audit.adapters.inbound.http.router import router as audit_router
from crm.modules.catalog.adapters.inbound.http.router import router as catalog_router
from crm.modules.customers.adapters.inbound.http.router import router as customers_router
from crm.modules.identity.adapters.inbound.http.router import router as identity_router
from crm.modules.leads.adapters.inbound.http.router import router as leads_router
from crm.modules.quotes.adapters.inbound.http.router import router as quotes_router
from crm.modules.reporting_requests.adapters.inbound.http.router import router as reports_router
from crm.modules.sales.adapters.inbound.http.router import router as sales_router
from crm.modules.tasks.adapters.inbound.http.router import router as tasks_router
from crm.platform.errors import install_domain_error_handler
from crm.platform.system_router import router as system_router
from crm_common.health import database_check, health_router
from crm_common.http import CorrelationIdMiddleware, install_error_handlers
from crm_common.logging import configure_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.service_name, settings.log_level)
    container = Container(settings)

    app = FastAPI(
        title="CRM API",
        version="0.1.0",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    app.state.container = container
    app.add_middleware(CorrelationIdMiddleware)
    install_error_handlers(app)
    install_domain_error_handler(app)
    app.include_router(health_router({"database": database_check(container.engine)}))

    api = APIRouter(prefix="/api/v1")
    api.include_router(identity_router)
    api.include_router(leads_router)
    api.include_router(customers_router)
    api.include_router(catalog_router)
    api.include_router(quotes_router)
    api.include_router(sales_router)
    api.include_router(tasks_router)
    api.include_router(reports_router)
    api.include_router(system_router)
    api.include_router(audit_router)
    # Diğer modül router'ları modüller geldikçe buraya eklenir (leads, customers, ...).
    app.include_router(api)
    return app


app = create_app()
