"""Lead use case'leri (rest.md §2.3, UC-03…UC-06)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from crm.modules.leads.application.ports import HistoryEntry, LeadFilters, LeadsUnitOfWork
from crm.modules.leads.domain.model import Lead, LeadSource, LeadStatus
from crm.shared.application.directory import UserRef, check_assignee
from crm.shared.application.pagination import Page, PageRequest
from crm.shared.application.ports import Clock
from crm.shared.domain.access import Actor, Role
from crm.shared.domain.contact import normalize_email, normalize_phone, normalize_tax_number
from crm.shared.domain.duplicates import DuplicateMatch, enforce
from crm.shared.domain.errors import NotFound, PermissionDenied
from crm.shared.domain.events import DomainEvent

UowFactory = Callable[[], LeadsUnitOfWork]


@dataclass(frozen=True, slots=True)
class LeadData:
    contact_name: str
    source: LeadSource
    company_name: str | None = None
    email: str | None = None
    phone: str | None = None
    tax_number: str | None = None


def _strip(value: str | None) -> str | None:
    return value.strip() or None if isinstance(value, str) else value


def _apply(lead: Lead, data: LeadData) -> None:
    lead.contact_name = (data.contact_name or "").strip()
    lead.source = data.source
    lead.company_name = _strip(data.company_name)
    lead.email = _strip(data.email)
    lead.phone = _strip(data.phone)
    lead.email_normalized = normalize_email(lead.email)
    lead.phone_normalized = normalize_phone(lead.phone)
    lead.tax_number = normalize_tax_number(data.tax_number)
    lead.check_contact()


def _check_duplicates(
    uow: LeadsUnitOfWork, actor: Actor, lead: Lead, override_reason: str | None
) -> None:
    matches = uow.duplicates.find(
        email=lead.email_normalized,
        phone=lead.phone_normalized,
        tax_number=lead.tax_number,
        viewer=actor,
        exclude_lead_id=lead.id,
    )
    reason = enforce(
        matches,
        override_reason=override_reason,
        can_override=actor.has("leads.override_duplicate"),
    )
    if reason:
        lead.duplicate_override_reason = reason


def lead_assigned_event(
    lead: Lead, owner: UserRef, actor: Actor, actor_name: str | None, previous, reason, now
) -> DomainEvent:
    return DomainEvent(
        event_type="LeadAssigned",
        aggregate_type="lead",
        aggregate_id=str(lead.id),
        occurred_at=now,
        payload={
            "lead_id": lead.id,
            "lead": {
                "contact_name": lead.contact_name,
                "company_name": lead.company_name,
                "email": lead.email,
                "phone": lead.phone_normalized,
                "status": str(lead.status),
            },
            "assigned_to": owner.event_ref(),
            "previous_owner_id": previous,
            "assigned_by": {"user_id": actor.user_id, "full_name": actor_name},
            "assignment_reason": reason,
            "assigned_at": now,
            "team_id": lead.team_id,
        },
    )


class CheckDuplicates:
    def __init__(self, uow: UowFactory) -> None:
        self._uow = uow

    def __call__(
        self, actor: Actor, email: str | None, phone: str | None, tax_number: str | None
    ) -> list[DuplicateMatch]:
        actor.require("leads.create")
        with self._uow() as uow:
            return uow.duplicates.find(
                email=normalize_email(email),
                phone=normalize_phone(phone),
                tax_number=normalize_tax_number(tax_number),
                viewer=actor,
            )


class CreateLead:
    def __init__(self, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    def __call__(
        self,
        actor: Actor,
        data: LeadData,
        owner_id: uuid.UUID | None = None,
        override_reason: str | None = None,
    ) -> Lead:
        actor.require("leads.create")
        now = self._clock.now()
        with self._uow() as uow:
            owner: UserRef | None
            if actor.role is Role.SALES_REP:
                owner = uow.users.get(actor.user_id)  # temsilcinin lead'i her zaman kendisinin
            elif owner_id is not None:
                if owner_id != actor.user_id:
                    actor.require("leads.assign")
                owner = check_assignee(actor, uow.users.get(owner_id))
            else:
                owner = None  # havuz: yönetici için ekibin havuzu
            lead = Lead(
                id=uuid.uuid4(), contact_name="", source=data.source, status=LeadStatus.NEW,
                created_by=actor.user_id, created_at=now, updated_at=now,
                owner_id=owner.user_id if owner else None,
                team_id=owner.team_id if owner else actor.team_id,
            )  # fmt: skip
            _apply(lead, data)
            _check_duplicates(uow, actor, lead, override_reason)
            uow.leads.add(lead)
            lead.record_creation()
            uow.leads.save_status_changes(lead, actor.user_id, now)
            uow.audit.record(
                actor=actor,
                action="lead.created",
                entity_type="lead",
                entity_id=str(lead.id),
                team_id=lead.team_id,
                after=lead.audit_view(),
            )
            if owner is not None:
                me = uow.users.get(actor.user_id)
                event = lead_assigned_event(
                    lead, owner, actor, me.full_name if me else None, None, "created", now
                )
                uow.events.publish(event)
            uow.commit()
            return lead


class ListLeads:
    def __init__(self, uow: UowFactory) -> None:
        self._uow = uow

    def __call__(self, actor: Actor, filters: LeadFilters, page: PageRequest) -> Page[Lead]:
        actor.require("leads.read")
        with self._uow() as uow:
            return uow.leads.list(actor.scope, filters, page)


class GetLead:
    def __init__(self, uow: UowFactory) -> None:
        self._uow = uow

    def __call__(self, actor: Actor, lead_id: uuid.UUID) -> Lead:
        actor.require("leads.read")
        with self._uow() as uow:
            lead = uow.leads.get(lead_id, actor.scope)
            if lead is None:
                raise NotFound()
            return lead

    def history(self, actor: Actor, lead_id: uuid.UUID) -> list[HistoryEntry]:
        actor.require("leads.read")
        with self._uow() as uow:
            if uow.leads.get(lead_id, actor.scope) is None:
                raise NotFound()
            return uow.leads.history(lead_id)


class UpdateLead:
    def __init__(self, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    def __call__(self, actor: Actor, lead_id: uuid.UUID, changes: dict[str, Any]) -> Lead:
        actor.require("leads.update")
        with self._uow() as uow:
            lead = uow.leads.get(lead_id, actor.scope, for_update=True)
            if lead is None:
                raise NotFound()
            lead.ensure_editable()
            before = lead.audit_view()
            old_keys = (lead.email_normalized, lead.phone_normalized, lead.tax_number)
            current = LeadData(
                lead.contact_name, lead.source, lead.company_name, lead.email, lead.phone,
                lead.tax_number,
            )  # fmt: skip
            fields = {k: v for k, v in changes.items() if k in LeadData.__slots__}
            _apply(
                lead, LeadData(**({f: getattr(current, f) for f in LeadData.__slots__} | fields))
            )
            if (
                lead.is_open
                and (lead.email_normalized, lead.phone_normalized, lead.tax_number) != old_keys
            ):
                _check_duplicates(uow, actor, lead, changes.get("duplicate_override_reason"))
            lead.updated_at = self._clock.now()
            uow.audit.record(
                actor=actor, action="lead.updated", entity_type="lead", entity_id=str(lead.id),
                team_id=lead.team_id, before=before, after=lead.audit_view(),
            )  # fmt: skip
            uow.commit()
            return lead


class ChangeLeadStatus:
    def __init__(self, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    def __call__(
        self, actor: Actor, lead_id: uuid.UUID, target: LeadStatus, reason: str | None
    ) -> Lead:
        actor.require("leads.update")
        now = self._clock.now()
        with self._uow() as uow:
            lead = uow.leads.get(lead_id, actor.scope, for_update=True)
            if lead is None:
                raise NotFound()
            reopening = lead.status is LeadStatus.UNQUALIFIED and target is LeadStatus.CONTACTED
            if reopening and not actor.has("leads.reopen"):
                raise PermissionDenied("leads.reopen")
            before = lead.audit_view()
            lead.change_status(target, reason, now)
            if reopening:  # tekrar açık lead olacağı için mükerrer kontrolü yeniden çalışır
                _check_duplicates(uow, actor, lead, None)
            uow.leads.save_status_changes(lead, actor.user_id, now)
            uow.audit.record(
                actor=actor, action="lead.status_changed", entity_type="lead",
                entity_id=str(lead.id), team_id=lead.team_id, before=before,
                after=lead.audit_view(),
            )  # fmt: skip
            uow.commit()
            return lead


class AssignLead:
    def __init__(self, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    def __call__(self, actor: Actor, lead_id: uuid.UUID, owner_id: uuid.UUID) -> Lead:
        actor.require("leads.assign")
        now = self._clock.now()
        with self._uow() as uow:
            lead = uow.leads.get(lead_id, actor.scope, for_update=True)
            if lead is None:
                raise NotFound()
            owner = check_assignee(actor, uow.users.get(owner_id))
            previous = lead.owner_id
            if previous == owner.user_id:
                return lead
            before = lead.audit_view()
            lead.assign(owner.user_id, owner.team_id, now)
            moved = uow.tasks.transfer(
                lead_id=lead.id, new_owner_id=owner.user_id, new_team_id=owner.team_id
            )
            uow.leads.record_assignment(lead.id, previous, owner.user_id, actor.user_id, moved, now)
            uow.audit.record(
                actor=actor, action="lead.assigned", entity_type="lead", entity_id=str(lead.id),
                team_id=lead.team_id, before=before,
                after=lead.audit_view() | {"transferred_task_count": moved},
            )  # fmt: skip
            reason = "reassigned" if previous else "created"
            me = uow.users.get(actor.user_id)
            event = lead_assigned_event(
                lead, owner, actor, me.full_name if me else None, previous, reason, now
            )
            uow.events.publish(event)
            uow.commit()
            return lead


class ConvertLead:
    """Tek transaction: müşteri oluşur (veya mevcut müşteriye bağlanır), lead `converted` olur,
    görüşme/not/açık görevler müşteriye bağlanır (UC-06)."""

    def __init__(self, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    def __call__(
        self,
        actor: Actor,
        lead_id: uuid.UUID,
        customer: dict[str, Any] | None,
        existing_customer_id: uuid.UUID | None,
    ) -> tuple[Lead, uuid.UUID]:
        actor.require("leads.convert")
        now = self._clock.now()
        with self._uow() as uow:
            lead = uow.leads.get(lead_id, actor.scope, for_update=True)
            if lead is None:
                raise NotFound()
            before = lead.audit_view()
            lead.check_convertible()
            if existing_customer_id is not None:
                if not uow.customers.visible(actor, existing_customer_id):
                    raise NotFound()
                customer_id = existing_customer_id
            else:
                actor.require("customers.create")
                customer_id = uow.customers.create_from_lead(
                    actor, customer or {}, owner_id=lead.owner_id, team_id=lead.team_id,
                    lead_id=lead.id, now=now,
                )  # fmt: skip
            lead.convert(customer_id, now)
            uow.tasks.relink_to_customer(lead.id, customer_id)
            uow.leads.save_status_changes(lead, actor.user_id, now)
            uow.audit.record(
                actor=actor, action="lead.converted", entity_type="lead", entity_id=str(lead.id),
                team_id=lead.team_id, before=before, after=lead.audit_view(),
            )  # fmt: skip
            uow.commit()
            return lead, customer_id


class DeleteLead:
    def __init__(self, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    def __call__(self, actor: Actor, lead_id: uuid.UUID) -> None:
        actor.require("leads.delete")
        with self._uow() as uow:
            lead = uow.leads.get(lead_id, actor.scope, for_update=True)
            if lead is None:
                raise NotFound()
            before = lead.audit_view()
            lead.delete(actor.user_id, self._clock.now())
            uow.audit.record(
                actor=actor, action="lead.deleted", entity_type="lead", entity_id=str(lead.id),
                team_id=lead.team_id, before=before, after=lead.audit_view(),
            )  # fmt: skip
            uow.commit()
