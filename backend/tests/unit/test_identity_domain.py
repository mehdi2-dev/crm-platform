import importlib.util
import uuid
from pathlib import Path

import pytest

from crm.modules.audit.domain.entry import MASK, changed_fields
from crm.modules.identity.domain.model import (
    DEFAULT_ROLE_PERMISSIONS,
    PERMISSIONS,
    SETTINGS,
    PasswordPolicy,
    normalize_email,
    validate_role_permissions,
)
from crm.shared.domain.access import AccessScope, Actor, Role, ScopeKind
from crm.shared.domain.errors import Conflict, PermissionDenied, ValidationFailed

MIGRATION = Path(__file__).parents[2] / "migrations/versions/20261201_0002_identity_ve_audit.py"


def actor(role, team=None, perms=()):
    return Actor(uuid.uuid4(), role, team, frozenset(perms))


def test_scope_by_role():
    team = uuid.uuid4()
    assert AccessScope.for_actor(actor(Role.ADMIN)).kind is ScopeKind.ALL
    manager = AccessScope.for_actor(actor(Role.MANAGER, team))
    assert manager.kind is ScopeKind.TEAM and manager.team_id == team
    assert AccessScope.for_actor(actor(Role.SALES_REP, team)).kind is ScopeKind.OWNER


def test_scope_allows():
    team, other = uuid.uuid4(), uuid.uuid4()
    rep = actor(Role.SALES_REP, team)
    assert rep.scope.allows(rep.user_id, team)
    assert not rep.scope.allows(uuid.uuid4(), team)  # aynı ekip ama başkasının kaydı
    manager = actor(Role.MANAGER, team)
    assert manager.scope.allows(uuid.uuid4(), team)
    assert not manager.scope.allows(uuid.uuid4(), other)
    assert not actor(Role.MANAGER, None).scope.allows(uuid.uuid4(), None)  # ekipsiz yönetici


def test_require_raises_permission_denied():
    with pytest.raises(PermissionDenied):
        actor(Role.SALES_REP, perms={"leads.read"}).require("users.manage")


def test_default_matrix_matches_business_rules():
    admin, manager, rep = (DEFAULT_ROLE_PERMISSIONS[r] for r in Role)
    assert admin == set(PERMISSIONS)
    assert rep < manager < admin
    assert {"quotes.approve", "leads.assign", "audit.read"} <= manager - rep
    assert "users.manage" not in manager and "catalog.manage" not in manager
    assert {"sales.cancel", "quotes.submit", "reports.request"} <= rep


def test_migration_seed_matches_domain_catalog():
    """Migration izinleri kopyalar (sonradan değişmesin diye); kod ile sapmamalı."""
    spec = importlib.util.spec_from_file_location("m0002", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.PERMISSIONS == PERMISSIONS
    assert {Role(k): frozenset(v) for k, v in module.DEFAULT_ROLE_PERMISSIONS.items()} == (
        DEFAULT_ROLE_PERMISSIONS
    )


def test_admin_cannot_lose_roles_manage():
    with pytest.raises(Conflict) as exc:
        validate_role_permissions(Role.ADMIN, {"users.manage"})
    assert exc.value.code == "admin_lockout"
    assert validate_role_permissions(Role.SALES_REP, set()) == frozenset()


def test_unknown_permission_rejected():
    with pytest.raises(ValidationFailed):
        validate_role_permissions(Role.MANAGER, {"leads.read", "nope"})


@pytest.mark.parametrize("password", ["kisa1", "sadeceharfler", "1234567890", "ş" * 40 + "1"])
def test_weak_passwords(password):
    with pytest.raises(ValidationFailed) as exc:
        PasswordPolicy.check(password)
    assert exc.value.code == "weak_password"


def test_good_password():
    PasswordPolicy.check("Mutfak-2026x")


def test_email_normalized():
    assert normalize_email("  Ayse@Firma.COM ") == "ayse@firma.com"
    with pytest.raises(ValidationFailed):
        normalize_email("no-at-sign")


@pytest.mark.parametrize("value,expected", [("15", "15.00"), (0, "0.00"), ("99.5", "99.50")])
def test_threshold_setting(value, expected):
    assert SETTINGS["discount_approval_threshold"][1](value) == expected


@pytest.mark.parametrize("value", ["-1", "100.01", "abc", "10.123", "NaN", None])
def test_threshold_setting_invalid(value):
    with pytest.raises(ValidationFailed) as exc:
        SETTINGS["discount_approval_threshold"][1](value)
    assert exc.value.code == "invalid_setting_value"


def test_audit_keeps_only_changed_fields_and_masks_secrets():
    before, after = changed_fields(
        {"full_name": "A", "role": "sales_rep", "password_hash": "x"},
        {"full_name": "B", "role": "sales_rep", "password_hash": "y"},
    )
    assert before == {"full_name": "A", "password_hash": MASK}
    assert after == {"full_name": "B", "password_hash": MASK}
    assert changed_fields(None, {"token": "t"}) == (None, {"token": MASK})
