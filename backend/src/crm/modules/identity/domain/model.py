"""identity domain'i: kullanıcı, ekip, izin kataloğu, parola ve ayar kuralları."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from crm.shared.domain.access import Role
from crm.shared.domain.errors import Conflict, ValidationFailed

# İzin kataloğu ve seed edilen varsayılan matris (is-kurallari §8).
PERMISSIONS: dict[str, str] = {
    "users.manage": "Kullanıcı oluşturma/güncelleme/pasife alma",
    "users.read": "Kullanıcı listesi (manager: kendi ekibi)",
    "teams.manage": "Ekip ve yönetici yönetimi",
    "roles.manage": "Rol izinlerini düzenleme",
    "settings.manage": "Sistem ayarları",
    "audit.read": "Denetim kayıtları (manager: ekibi)",
    "leads.read": "Lead görüntüleme",
    "leads.create": "Lead oluşturma",
    "leads.update": "Lead güncelleme",
    "leads.convert": "Lead dönüştürme",
    "leads.assign": "Lead atama/yeniden atama",
    "leads.reopen": "unqualified → contacted",
    "leads.override_duplicate": "Telefon eşleşmesinde gerekçeyle devam",
    "leads.delete": "Lead soft delete",
    "customers.read": "Müşteri görüntüleme",
    "customers.create": "Müşteri oluşturma",
    "customers.update": "Müşteri ve iletişim kişisi güncelleme",
    "customers.assign": "Müşteri yeniden atama",
    "customers.delete": "Müşteri soft delete",
    "activities.write": "Görüşme ve not ekleme",
    "catalog.read": "Kategori/ürün görüntüleme",
    "catalog.manage": "Kategori/ürün/fiyat/aktiflik",
    "stock.adjust": "Manuel stok düzeltme",
    "quotes.read": "Teklif görüntüleme",
    "quotes.create": "Teklif oluşturma",
    "quotes.update": "Teklif revizyonu",
    "quotes.submit": "Teklifi onaya gönderme",
    "quotes.approve": "Teklif onay/ret",
    "sales.read": "Satış görüntüleme",
    "sales.create": "Satış oluşturma",
    "sales.cancel": "30 gün içi satış iptali",
    "sales.cancel_late": "30 gün sonrası satış iptali",
    "tasks.read": "Görev görüntüleme",
    "tasks.create": "Görev oluşturma",
    "tasks.update": "Görev güncelleme",
    "tasks.assign": "Başkasına görev atama",
    "reports.request": "Rapor talebi",
}

_ADMIN_ONLY = {"users.manage", "teams.manage", "roles.manage", "settings.manage", "catalog.manage"}
_MANAGER_EXTRA = {
    "users.read", "audit.read", "leads.assign", "leads.reopen", "leads.override_duplicate",
    "leads.delete", "customers.assign", "customers.delete", "stock.adjust", "quotes.approve",
    "sales.cancel_late", "tasks.assign",
}  # fmt: skip
_REP = set(PERMISSIONS) - _ADMIN_ONLY - _MANAGER_EXTRA

DEFAULT_ROLE_PERMISSIONS: dict[Role, frozenset[str]] = {
    Role.ADMIN: frozenset(PERMISSIONS),
    Role.MANAGER: frozenset(_REP | _MANAGER_EXTRA),
    Role.SALES_REP: frozenset(_REP),
}
ROLE_NAMES = {
    Role.ADMIN: "Yönetici (admin)",
    Role.MANAGER: "Satış müdürü",
    Role.SALES_REP: "Satış temsilcisi",
}
# Admin rolünden kaldırılamayan izin: kaldırılırsa kimse izinleri geri veremez.
LOCKED_PERMISSIONS = {Role.ADMIN: frozenset({"roles.manage"})}


def validate_role_permissions(role: Role, permissions: set[str]) -> frozenset[str]:
    unknown = permissions - set(PERMISSIONS)
    if unknown:
        raise ValidationFailed("validation_error", f"Bilinmeyen izin: {', '.join(sorted(unknown))}")
    missing = LOCKED_PERMISSIONS.get(role, frozenset()) - permissions
    if missing:
        raise Conflict("admin_lockout", "Admin rolünden 'roles.manage' izni kaldırılamaz.")
    return frozenset(permissions)


class PasswordPolicy:
    """En az 10 karakter, en az bir harf ve bir rakam; bcrypt sınırı nedeniyle en fazla 72 bayt."""

    MIN_LENGTH = 10
    MAX_BYTES = 72

    @classmethod
    def check(cls, password: str) -> None:
        if (
            len(password) < cls.MIN_LENGTH
            or len(password.encode()) > cls.MAX_BYTES
            or not re.search(r"[^\W\d_]", password)
            or not re.search(r"\d", password)
        ):
            raise ValidationFailed(
                "weak_password",
                "Parola en az 10 karakter olmalı, harf ve rakam içermeli (en fazla 72 bayt).",
            )


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(email: str) -> str:
    value = email.strip().lower()
    if not EMAIL_RE.match(value) or len(value) > 254:
        raise ValidationFailed("validation_error", "Geçerli bir e-posta adresi girin.")
    return value


@dataclass(eq=False)  # adaptör imperatif ORM eşlemesi kullanır (slots olmamalı)
class User:
    id: uuid.UUID
    email: str
    full_name: str
    password_hash: str
    role: Role
    team_id: uuid.UUID | None
    is_active: bool
    created_at: datetime
    updated_at: datetime
    last_login_at: datetime | None = None

    def check_team_rule(self) -> None:
        if self.role is Role.ADMIN and self.team_id is not None:
            raise ValidationFailed("validation_error", "Admin kullanıcı bir ekibe atanamaz.")

    def audit_view(self) -> dict[str, Any]:
        return {
            "email": self.email,
            "full_name": self.full_name,
            "role": str(self.role),
            "team_id": self.team_id,
            "is_active": self.is_active,
        }


@dataclass(eq=False)
class Team:
    id: uuid.UUID
    name: str
    manager_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None = None
    deleted_by: uuid.UUID | None = None

    def audit_view(self) -> dict[str, Any]:
        return {"name": self.name, "manager_id": self.manager_id, "deleted_at": self.deleted_at}


def normalize_team_name(name: str) -> str:
    value = " ".join(name.split())
    if not 2 <= len(value) <= 100:
        raise ValidationFailed("validation_error", "Ekip adı 2-100 karakter olmalı.")
    return value


# --- Sistem ayarları -----------------------------------------------------------------
def _threshold(value: Any) -> str:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        number = Decimal(-1)
    if (
        not number.is_finite()
        or not Decimal(0) <= number <= Decimal(100)
        or number != round(number, 2)
    ):
        raise ValidationFailed(
            "invalid_setting_value", "Eşik 0 ile 100 arasında, en fazla 2 ondalıklı olmalı."
        )
    return f"{number:.2f}"


SETTINGS: dict[str, tuple[str, Any]] = {
    # anahtar: (açıklama, doğrulayıcı → normalize edilmiş değer)
    "discount_approval_threshold": ("Teklif indirim onay eşiği (%)", _threshold),
}
DEFAULT_SETTINGS = {"discount_approval_threshold": "15.00"}
