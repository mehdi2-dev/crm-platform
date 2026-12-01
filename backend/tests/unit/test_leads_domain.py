import uuid
from datetime import UTC, datetime

import pytest

from crm.modules.customers.domain.model import Customer, CustomerType
from crm.modules.leads.domain.model import Lead, LeadSource, LeadStatus
from crm.shared.domain.contact import normalize_email, normalize_phone, normalize_tax_number
from crm.shared.domain.duplicates import DuplicateMatch, enforce
from crm.shared.domain.errors import Conflict, ValidationFailed

NOW = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)


def lead(status=LeadStatus.NEW, owner=True):
    return Lead(
        id=uuid.uuid4(), contact_name="Mehmet Kaya", source=LeadSource.WEBSITE, status=status,
        created_by=uuid.uuid4(), created_at=NOW, updated_at=NOW, email_normalized="m@x.com",
        owner_id=uuid.uuid4() if owner else None,
    )  # fmt: skip


@pytest.mark.parametrize(
    "start,target",
    [
        (LeadStatus.NEW, LeadStatus.CONTACTED),
        (LeadStatus.CONTACTED, LeadStatus.QUALIFIED),
        (LeadStatus.UNQUALIFIED, LeadStatus.CONTACTED),
    ],
)
def test_allowed_transitions(start, target):
    item = lead(start)
    item.unqualified_reason = "x" if start is LeadStatus.UNQUALIFIED else None
    item.change_status(target, None, NOW)
    assert item.status is target
    assert item.pending_changes[-1].from_status is start
    assert item.unqualified_reason is None


@pytest.mark.parametrize(
    "start,target",
    [
        (LeadStatus.NEW, LeadStatus.QUALIFIED),  # adım atlanamaz
        (LeadStatus.QUALIFIED, LeadStatus.CONTACTED),
        (LeadStatus.CONVERTED, LeadStatus.UNQUALIFIED),
        (LeadStatus.QUALIFIED, LeadStatus.CONVERTED),  # yalnızca dönüştürme use case'iyle
    ],
)
def test_forbidden_transitions(start, target):
    with pytest.raises(Conflict) as exc:
        lead(start).change_status(target, "r", NOW)
    assert exc.value.code == "invalid_state_transition"


def test_unqualified_requires_reason():
    with pytest.raises(ValidationFailed) as exc:
        lead().change_status(LeadStatus.UNQUALIFIED, "  ", NOW)
    assert exc.value.code == "reason_required"
    item = lead()
    item.change_status(LeadStatus.UNQUALIFIED, "Bütçesi yok", NOW)
    assert item.unqualified_reason == "Bütçesi yok"


def test_pool_lead_must_be_assigned_before_status_change():
    with pytest.raises(Conflict):
        lead(owner=False).change_status(LeadStatus.CONTACTED, None, NOW)


def test_convert_only_qualified_and_then_read_only():
    with pytest.raises(Conflict):
        lead(LeadStatus.CONTACTED).convert(uuid.uuid4(), NOW)
    item = lead(LeadStatus.QUALIFIED)
    item.convert(uuid.uuid4(), NOW)
    assert item.status is LeadStatus.CONVERTED and item.converted_at == NOW
    with pytest.raises(Conflict) as exc:
        item.ensure_editable()
    assert exc.value.code == "resource_not_editable"
    with pytest.raises(Conflict) as exc:
        item.delete(uuid.uuid4(), NOW)
    assert exc.value.code == "resource_in_use"


def test_only_open_leads_can_be_assigned():
    with pytest.raises(Conflict):
        lead(LeadStatus.UNQUALIFIED).assign(uuid.uuid4(), None, NOW)


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("0532 111 22 33", "+905321112233"),
        ("532 111 22 33", "+905321112233"),
        ("+90 (532) 111-22-33", "+905321112233"),
        ("905321112233", "+905321112233"),
        ("+49 30 1234567", "+49301234567"),
        ("0049 30 1234567", "+49301234567"),
        (None, None),
        ("  ", None),
    ],
)
def test_phone_normalization(raw, expected):
    assert normalize_phone(raw) == expected


@pytest.mark.parametrize("raw", ["123", "0532 111 22", "+90 532 111 22 333"])
def test_invalid_phone(raw):
    with pytest.raises(ValidationFailed):
        normalize_phone(raw)


def test_email_and_tax_normalization():
    assert normalize_email("  Satin.Alma@Firma.COM ") == "satin.alma@firma.com"
    assert normalize_tax_number("123 456 7890") == "1234567890"
    with pytest.raises(ValidationFailed):
        normalize_tax_number("12345")


def test_duplicate_rules():
    email = DuplicateMatch("email", "customer", uuid.uuid4(), "Lezzet A.Ş.")
    phone = DuplicateMatch("phone", "lead")
    with pytest.raises(Conflict) as exc:
        enforce([email, phone], override_reason="ok", can_override=True)
    assert exc.value.code == "duplicate_lead"
    assert exc.value.extra["matches"] == [email.public()]  # yalnızca engelleyen eşleşme
    with pytest.raises(Conflict) as exc:
        enforce([phone], override_reason="aynı kişi değil", can_override=False)
    assert exc.value.code == "possible_duplicate" and exc.value.extra["can_override"] is False
    with pytest.raises(Conflict):
        enforce([phone], override_reason="", can_override=True)  # gerekçe zorunlu
    assert enforce([phone], override_reason=" farklı şube ", can_override=True) == "farklı şube"
    assert enforce([], override_reason=None, can_override=False) is None
    assert phone.public() == {"match_field": "phone", "entity_type": "lead"}  # kimlik sızmaz


def test_customer_type_rules_and_display_name():
    base = dict(
        id=uuid.uuid4(), display_name="", owner_id=uuid.uuid4(), team_id=None,
        created_by=uuid.uuid4(), created_at=NOW, updated_at=NOW,
    )  # fmt: skip
    person = Customer(type=CustomerType.INDIVIDUAL, first_name="Ayşe", last_name="Kara", **base)
    person.validate()
    assert person.display_name == "Ayşe Kara"
    company = Customer(type=CustomerType.CORPORATE, company_name="Lezzet A.Ş.", **base)
    with pytest.raises(ValidationFailed):
        company.validate()  # vergi dairesi ve no eksik
    company.tax_office, company.tax_number = "Kadıköy", "1234567890"
    company.validate()
    assert company.display_name == "Lezzet A.Ş."
