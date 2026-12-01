"""Müşteri ve iletişim kişisi use case'leri (rest.md §2.4, UC-07)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, fields, replace

from crm.modules.customers.application.ports import CustomerFilters, CustomersUnitOfWork
from crm.modules.customers.domain.model import Contact, Customer, CustomerType
from crm.shared.application.directory import check_assignee
from crm.shared.application.pagination import Page, PageRequest
from crm.shared.application.ports import Clock
from crm.shared.domain.access import Actor, Role
from crm.shared.domain.contact import normalize_email, normalize_phone, normalize_tax_number
from crm.shared.domain.duplicates import enforce
from crm.shared.domain.errors import Conflict, NotFound, ValidationFailed

UowFactory = Callable[[], CustomersUnitOfWork]


@dataclass(frozen=True, slots=True)
class CustomerData:
    type: CustomerType
    first_name: str | None = None
    last_name: str | None = None
    national_id: str | None = None
    company_name: str | None = None
    tax_office: str | None = None
    tax_number: str | None = None
    email: str | None = None
    phone: str | None = None
    address: str | None = None
    city: str | None = None


def apply_data(customer: Customer, data: CustomerData) -> None:
    for f in fields(CustomerData):
        value = getattr(data, f.name)
        if type(value) is str:  # enum'lar (StrEnum) düz metne çevrilmesin
            value = value.strip() or None
        setattr(customer, f.name, value)
    customer.email_normalized = normalize_email(customer.email)
    customer.phone_normalized = normalize_phone(customer.phone)
    customer.tax_number = normalize_tax_number(customer.tax_number)
    customer.national_id = normalize_tax_number(customer.national_id)
    if customer.type is CustomerType.INDIVIDUAL:
        customer.company_name = customer.tax_office = None
    customer.validate()


def check_customer_duplicates(
    uow: CustomersUnitOfWork, actor: Actor, customer: Customer, exclude_lead_id=None
) -> None:
    """Müşteri ↔ açık lead/müşteri için e-posta ve vergi no engeldir (is-kurallari §3).
    Telefon eşleşmesi müşteri oluşturmayı engellemez."""
    matches = uow.duplicates.find(
        email=customer.email_normalized,
        phone=None,
        tax_number=customer.tax_number,
        viewer=actor,
        exclude_lead_id=exclude_lead_id,
        exclude_customer_id=customer.id,
    )
    enforce(matches, override_reason=None, can_override=False, blocking_code="duplicate_customer")


def new_customer(
    uow: CustomersUnitOfWork,
    actor: Actor,
    data: CustomerData,
    *,
    owner_id: uuid.UUID,
    team_id: uuid.UUID | None,
    now,
    source_lead_id: uuid.UUID | None = None,
) -> Customer:
    """Müşteri oluşturma çekirdeği; lead dönüştürme de bunu kullanır (aynı transaction)."""
    customer = Customer(
        id=uuid.uuid4(),
        type=data.type,
        display_name="",
        owner_id=owner_id,
        team_id=team_id,
        created_by=actor.user_id,
        created_at=now,
        updated_at=now,
        source_lead_id=source_lead_id,
    )
    apply_data(customer, data)
    check_customer_duplicates(uow, actor, customer, exclude_lead_id=source_lead_id)
    uow.customers.add(customer)
    uow.audit.record(
        actor=actor,
        action="customer.created",
        entity_type="customer",
        entity_id=str(customer.id),
        team_id=customer.team_id,
        after=customer.audit_view(),
    )
    return customer


class ListCustomers:
    def __init__(self, uow: UowFactory) -> None:
        self._uow = uow

    def __call__(self, actor: Actor, filters: CustomerFilters, page: PageRequest) -> Page[Customer]:
        actor.require("customers.read")
        with self._uow() as uow:
            return uow.customers.list(actor.scope, filters, page)


class GetCustomer:
    def __init__(self, uow: UowFactory) -> None:
        self._uow = uow

    def __call__(self, actor: Actor, customer_id: uuid.UUID) -> tuple[Customer, list[Contact]]:
        actor.require("customers.read")
        with self._uow() as uow:
            customer = uow.customers.get(customer_id, actor.scope)
            if customer is None:
                raise NotFound()
            return customer, uow.customers.contacts(customer.id)


class CreateCustomer:
    def __init__(self, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    def __call__(
        self, actor: Actor, data: CustomerData, owner_id: uuid.UUID | None = None
    ) -> Customer:
        actor.require("customers.create")
        with self._uow() as uow:
            if actor.role is Role.SALES_REP or owner_id is None or owner_id == actor.user_id:
                owner = uow.users.get(actor.user_id)
            else:
                owner = check_assignee(actor, uow.users.get(owner_id))
            customer = new_customer(
                uow, actor, data, owner_id=owner.user_id, team_id=owner.team_id,
                now=self._clock.now(),
            )  # fmt: skip
            uow.commit()
            return customer


class UpdateCustomer:
    def __init__(self, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    def __call__(self, actor: Actor, customer_id: uuid.UUID, changes: dict) -> Customer:
        actor.require("customers.update")
        with self._uow() as uow:
            customer = uow.customers.get(customer_id, actor.scope, for_update=True)
            if customer is None:
                raise NotFound()
            if "type" in changes and changes["type"] != customer.type:
                raise ValidationFailed("validation_error", "Müşteri tipi değiştirilemez.")
            before = customer.audit_view()
            current = CustomerData(
                **{f.name: getattr(customer, f.name) for f in fields(CustomerData)}
            )
            apply_data(
                customer, replace(current, **{k: v for k, v in changes.items() if k != "type"})
            )
            check_customer_duplicates(uow, actor, customer)
            customer.updated_at = self._clock.now()
            uow.audit.record(
                actor=actor,
                action="customer.updated",
                entity_type="customer",
                entity_id=str(customer.id),
                team_id=customer.team_id,
                before=before,
                after=customer.audit_view(),
            )
            uow.commit()
            return customer


class AssignCustomer:
    """Yalnızca açık görevler aktarılır; teklif ve satışlar eski sahibinde kalır (onay §6/3)."""

    def __init__(self, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    def __call__(self, actor: Actor, customer_id: uuid.UUID, owner_id: uuid.UUID) -> Customer:
        actor.require("customers.assign")
        with self._uow() as uow:
            customer = uow.customers.get(customer_id, actor.scope, for_update=True)
            if customer is None:
                raise NotFound()
            owner = check_assignee(actor, uow.users.get(owner_id))
            if owner.user_id == customer.owner_id:
                return customer
            before = customer.audit_view()
            customer.owner_id, customer.team_id = owner.user_id, owner.team_id
            customer.updated_at = self._clock.now()
            moved = uow.tasks.transfer(
                customer_id=customer.id, new_owner_id=owner.user_id, new_team_id=owner.team_id
            )
            uow.audit.record(
                actor=actor,
                action="customer.assigned",
                entity_type="customer",
                entity_id=str(customer.id),
                team_id=customer.team_id,
                before=before,
                after=customer.audit_view() | {"transferred_task_count": moved},
            )
            uow.commit()
            return customer


class DeleteCustomer:
    def __init__(self, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    def __call__(self, actor: Actor, customer_id: uuid.UUID) -> None:
        actor.require("customers.delete")
        with self._uow() as uow:
            customer = uow.customers.get(customer_id, actor.scope, for_update=True)
            if customer is None:
                raise NotFound()
            if uow.usage.in_use(customer.id):
                raise Conflict("resource_in_use", "Teklif veya satışı olan müşteri silinemez.")
            before = customer.audit_view()
            customer.deleted_at = self._clock.now()
            customer.deleted_by = actor.user_id
            uow.audit.record(
                actor=actor,
                action="customer.deleted",
                entity_type="customer",
                entity_id=str(customer.id),
                team_id=customer.team_id,
                before=before,
                after=customer.audit_view(),
            )
            uow.commit()


@dataclass(frozen=True, slots=True)
class ContactData:
    full_name: str
    title: str | None = None
    email: str | None = None
    phone: str | None = None
    is_primary: bool = False


class ManageContacts:
    """İletişim kişileri müşteri kaydına bağlıdır; müşteriye erişim kişilere erişimdir."""

    def __init__(self, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    def _customer(self, uow, actor: Actor, customer_id: uuid.UUID, permission: str):
        actor.require(permission)
        customer = uow.customers.get(customer_id, actor.scope, for_update=True)
        if customer is None:
            raise NotFound()
        return customer

    def list(self, actor: Actor, customer_id: uuid.UUID) -> list[Contact]:
        with self._uow() as uow:
            customer = self._customer(uow, actor, customer_id, "customers.read")
            return uow.customers.contacts(customer.id)

    def add(self, actor: Actor, customer_id: uuid.UUID, data: ContactData) -> Contact:
        now = self._clock.now()
        with self._uow() as uow:
            customer = self._customer(uow, actor, customer_id, "customers.update")
            contact = Contact(
                id=uuid.uuid4(), customer_id=customer.id, full_name="", is_primary=False,
                created_at=now, updated_at=now,
            )  # fmt: skip
            self._apply(uow, contact, data)
            uow.customers.add_contact(contact)
            uow.commit()
            return contact

    def update(
        self, actor: Actor, customer_id: uuid.UUID, contact_id: uuid.UUID, changes: dict
    ) -> Contact:
        with self._uow() as uow:
            customer = self._customer(uow, actor, customer_id, "customers.update")
            contact = uow.customers.get_contact(customer.id, contact_id)
            if contact is None:
                raise NotFound()
            current = ContactData(
                contact.full_name, contact.title, contact.email, contact.phone, contact.is_primary
            )
            self._apply(uow, contact, replace(current, **changes))
            contact.updated_at = self._clock.now()
            uow.commit()
            return contact

    def delete(self, actor: Actor, customer_id: uuid.UUID, contact_id: uuid.UUID) -> None:
        with self._uow() as uow:
            customer = self._customer(uow, actor, customer_id, "customers.update")
            contact = uow.customers.get_contact(customer.id, contact_id)
            if contact is None:
                raise NotFound()
            contact.deleted_at = self._clock.now()
            contact.deleted_by = actor.user_id
            contact.is_primary = False
            uow.commit()

    @staticmethod
    def _apply(uow, contact: Contact, data: ContactData) -> None:
        if not data.full_name or not data.full_name.strip():
            raise ValidationFailed("validation_error", "Ad soyad zorunlu.")
        contact.full_name = data.full_name.strip()
        contact.title = (data.title or "").strip() or None
        contact.email = (data.email or "").strip() or None
        contact.phone = (data.phone or "").strip() or None
        contact.email_normalized = normalize_email(contact.email)
        contact.phone_normalized = normalize_phone(contact.phone)
        if data.is_primary and not contact.is_primary:
            uow.customers.clear_primary(contact.customer_id, except_id=contact.id)
        contact.is_primary = data.is_primary
