from __future__ import annotations

import uuid
from collections.abc import Mapping
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from crm.modules.audit.adapters.outbound.models import AuditLogRecord
from crm.modules.audit.application.queries import AuditFilters, AuditView
from crm.modules.audit.domain.entry import changed_fields
from crm.platform.outbox import to_json
from crm.shared.application.pagination import Page, PageRequest
from crm.shared.domain.access import AccessScope, Actor, ScopeKind
from crm_common.context import get_correlation_id


class SqlAuditLogger:
    """`AuditLogger` portu: kaydı çağıranın session'ına ekler (aynı transaction)."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def record(
        self,
        *,
        actor: Actor | None,
        action: str,
        entity_type: str,
        entity_id: str,
        team_id: Any = None,
        before: Mapping[str, Any] | None = None,
        after: Mapping[str, Any] | None = None,
    ) -> None:
        old, new = changed_fields(
            to_json(dict(before)) if before is not None else None,
            to_json(dict(after)) if after is not None else None,
        )
        if old == {} and new == {}:
            return  # değişiklik yok, kayıt da yok
        self._session.add(
            AuditLogRecord(
                actor_type="user" if actor else "system",
                actor_id=actor.user_id if actor else None,
                actor_role=str(actor.role) if actor else None,
                action=action,
                entity_type=entity_type,
                entity_id=str(entity_id),
                team_id=team_id,
                before=old,
                after=new,
                correlation_id=get_correlation_id(),
            )
        )


class SqlAuditReader:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list(self, scope: AccessScope, filters: AuditFilters, page: PageRequest) -> Page[AuditView]:
        query = select(AuditLogRecord)
        if scope.kind is ScopeKind.TEAM:
            query = query.where(AuditLogRecord.team_id == scope.team_id)
        elif scope.kind is ScopeKind.OWNER:
            query = query.where(AuditLogRecord.actor_id == scope.user_id)
        for column, value in (
            (AuditLogRecord.entity_type, filters.entity_type),
            (AuditLogRecord.entity_id, filters.entity_id),
            (AuditLogRecord.actor_id, filters.actor_id),
            (AuditLogRecord.action, filters.action),
        ):
            if value is not None:
                query = query.where(column == value)
        if filters.created_from:
            query = query.where(AuditLogRecord.created_at >= filters.created_from)
        if filters.created_to:
            query = query.where(AuditLogRecord.created_at <= filters.created_to)
        total = self._session.scalar(select(func.count()).select_from(query.subquery())) or 0
        rows = self._session.scalars(
            query.order_by(AuditLogRecord.created_at.desc(), AuditLogRecord.id.desc())
            .offset(page.offset)
            .limit(page.page_size)
        ).all()
        return Page([_view(r) for r in rows], page.page, page.page_size, total)


def _view(r: AuditLogRecord) -> AuditView:
    return AuditView(
        id=r.id,
        actor_type=r.actor_type,
        actor_id=r.actor_id,
        actor_role=r.actor_role,
        action=r.action,
        entity_type=r.entity_type,
        entity_id=r.entity_id,
        team_id=r.team_id if isinstance(r.team_id, uuid.UUID) or r.team_id is None else None,
        before=r.before,
        after=r.after,
        correlation_id=r.correlation_id,
        created_at=r.created_at,
    )
