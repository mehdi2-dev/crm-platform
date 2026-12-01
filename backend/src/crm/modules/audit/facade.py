"""`audit` modülünün diğer modüllere açılan tek girişi (mimari.md §3).

Diğer modüller audit kaydını `UnitOfWork.audit` portu üzerinden yazar; bu port
composition'da `audit_logger_factory` ile bu modülün adaptörüne bağlanır.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from crm.modules.audit.adapters.outbound.sql import SqlAuditLogger
from crm.shared.application.ports import AuditLogger


def audit_logger_factory(session: Session) -> AuditLogger:
    return SqlAuditLogger(session)
