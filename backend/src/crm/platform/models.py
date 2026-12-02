"""Tüm ORM tablolarını tek yerden yükler (Alembic ve composition için)."""

import crm.modules.audit.adapters.outbound.models  # noqa: F401
import crm.modules.catalog.adapters.outbound.models  # noqa: F401
import crm.modules.customers.adapters.outbound.models  # noqa: F401
import crm.modules.identity.adapters.outbound.models  # noqa: F401
import crm.modules.leads.adapters.outbound.models  # noqa: F401
import crm.modules.quotes.adapters.outbound.models  # noqa: F401
import crm.modules.reporting_requests.adapters.outbound.models  # noqa: F401
import crm.modules.sales.adapters.outbound.models  # noqa: F401
import crm.modules.tasks.adapters.outbound.models  # noqa: F401
import crm.platform.messaging_tables  # noqa: F401
