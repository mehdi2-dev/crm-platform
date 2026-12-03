"""Yönetim komutları.

    python -m crm.entrypoints.cli create-admin --email admin@firma.com --name "Ad Soyad"
    python -m crm.entrypoints.cli seed-demo
    python -m crm.entrypoints.cli seed-catalog

`create-admin` parolayı `CRM_ADMIN_PASSWORD` ortam değişkeninden ya da istemden alır.
`seed-demo` yalnızca boş bir veritabanında demo kullanıcı ve ekiplerini oluşturur.
`seed-catalog` demo kataloğunu var olan veritabanına ekler; tekrar çalıştırılabilir.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
import uuid

from crm.composition import Container
from crm.config import get_settings
from crm.modules.identity.application.teams import TeamCommand
from crm.modules.identity.application.users import CreateUserCommand
from crm.modules.identity.domain.model import PasswordPolicy, User, normalize_email
from crm.shared.domain.access import Actor, Role
from crm.shared.domain.errors import DomainError
from crm_common.logging import configure_logging

# Demo verisi (endüstriyel mutfak ekipmanı tedarikçisi, ADR-0024). Parola: CRM_SEED_PASSWORD.
DEMO_DOMAIN = "demo.crm.local"
# Endüstriyel mutfak ekipmanı kataloğu: (kategori, [(sku, ad, tür, fiyat, kdv, stok)]).
DEMO_CATALOG = {
    "Fırınlar": [
        ("FRN-KNV-10", "Konveksiyonel fırın 10 tepsi", "physical", "150000.00", "20.00", 8),
        ("FRN-KMB-06", "Kombi fırın 6 tepsi", "physical", "210000.00", "20.00", 4),
        ("FRN-TAS-01", "Taş tabanlı pizza fırını", "physical", "95000.00", "20.00", 3),
    ],
    "Soğutma": [
        ("SGT-DLP-700", "Dik tip buzdolabı 700 L", "physical", "68000.00", "20.00", 12),
        ("SGT-SOK-05", "Şok soğutucu 5 tepsi", "physical", "120000.00", "20.00", 2),
    ],
    "Pişirme": [
        ("PSR-OCK-4G", "4 gözlü gazlı ocak", "physical", "42000.00", "20.00", 10),
        ("PSR-FRT-2H", "Çift hazneli fritöz", "physical", "36000.00", "20.00", 6),
    ],
    "Hizmetler": [
        ("HZM-KURULUM", "Kurulum hizmeti", "service", "12000.00", "20.00", None),
        ("HZM-BAKIM-Y", "Yıllık bakım sözleşmesi", "service", "30000.00", "20.00", None),
    ],
}
DEMO_LEADS = [
    (
        "Ayşe Yılmaz",
        "Mehmet Kaya",
        "Kaya Unlu Mamuller",
        "mehmet@kayaunlu.com.tr",
        "0532 111 22 33",
    ),
    ("Ayşe Yılmaz", "Selin Ateş", "Grand Otel Kapadokya", "satinalma@grandkapadokya.com", None),
    (
        "Burak Öztürk",
        "Kemal Uçar",
        "Uçar Restoran Grubu",
        "kemal@ucarrestoran.com",
        "0533 444 55 66",
    ),
]

DEMO_TEAMS = {
    "Kurumsal Projeler": ("Can Demir", ["Ayşe Yılmaz", "Mert Kaya"]),
    "Bayi ve Perakende": ("Elif Şahin", ["Burak Öztürk", "Zeynep Arslan"]),
}


def _email(full_name: str) -> str:
    table = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    first, *rest = full_name.translate(table).lower().split()
    return f"{first}.{rest[-1]}@{DEMO_DOMAIN}" if rest else f"{first}@{DEMO_DOMAIN}"


def create_admin(container: Container, email: str, name: str, password: str) -> User:
    """İlk admin'i doğrudan oluşturur (henüz yetkili bir aktör yok)."""
    PasswordPolicy.check(password)
    email = normalize_email(email)
    clock = container.clock
    with container.identity_unit_of_work() as uow:
        if uow.users.email_exists(email):
            raise DomainError("email_taken", f"{email} zaten kayıtlı.")
        now = clock.now()
        user = User(
            id=uuid.uuid4(),
            email=email,
            full_name=name,
            password_hash=container.password_hasher.hash(password),
            role=Role.ADMIN,
            team_id=None,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        uow.users.add(user)
        uow.audit.record(
            actor=None,
            action="user.created",
            entity_type="user",
            entity_id=str(user.id),
            after=user.audit_view(),
        )
        uow.commit()
    return user


def seed_demo(container: Container, password: str) -> None:
    with container.identity_unit_of_work() as uow:
        if uow.users.count_active_admins() > 0:
            print("Veritabanında zaten kullanıcı var; demo verisi eklenmedi.", file=sys.stderr)
            return
        permissions = uow.roles.permissions_for(Role.ADMIN)
    admin = create_admin(container, f"admin@{DEMO_DOMAIN}", "Sistem Yöneticisi", password)
    actor = Actor(admin.id, Role.ADMIN, None, permissions)
    uc = container.identity
    for team_name, (manager_name, reps) in DEMO_TEAMS.items():
        manager = uc.create_user(
            actor, CreateUserCommand(_email(manager_name), manager_name, password, Role.MANAGER)
        )
        team = uc.create_team(actor, TeamCommand(team_name, manager.id, True))
        for rep in reps:
            uc.create_user(
                actor, CreateUserCommand(_email(rep), rep, password, Role.SALES_REP, team.id)
            )
    _seed_catalog(container, actor)
    _seed_leads(container)
    print(f"Demo verisi oluşturuldu. Kullanıcılar: *@{DEMO_DOMAIN}", file=sys.stderr)


def _seed_catalog(container: Container, admin: Actor) -> int:
    """Demo kataloğunu ekler; var olan kategori ve SKU'ları atlar (tekrar çalıştırılabilir)."""
    from crm.modules.catalog.application.use_cases import ProductData
    from crm.modules.catalog.domain.model import ProductType
    from crm.shared.domain.errors import Conflict

    catalog = container.catalog
    existing = {c.name: c for c in catalog.categories.list(admin)}
    added = 0
    for category_name, items in DEMO_CATALOG.items():
        category = existing.get(category_name) or catalog.categories.create(
            admin, category_name, None
        )
        for sku, name, kind, price, vat, stock in items:
            try:
                catalog.products.create(
                    admin,
                    ProductData(category.id, sku, name, ProductType(kind), price, vat, stock),
                )
                added += 1
            except Conflict:
                continue  # SKU zaten var
    return added


def seed_catalog(container: Container) -> None:
    """Var olan bir veritabanına demo kataloğunu ekler (ilk admin adına)."""
    with container.identity_unit_of_work() as uow:
        admin = uow.users.get_by_email(f"admin@{DEMO_DOMAIN}")
    if admin is None:
        print("Demo admin bulunamadı; önce seed-demo çalıştırın.", file=sys.stderr)
        return
    added = _seed_catalog(container, container.actor_provider(admin.id))
    print(f"Demo kataloğu: {added} ürün eklendi.", file=sys.stderr)


def _seed_leads(container: Container) -> None:
    from crm.modules.leads.application.use_cases import LeadData
    from crm.modules.leads.domain.model import LeadSource

    for owner_name, contact, company, email, phone in DEMO_LEADS:
        with container.identity_unit_of_work() as uow:
            owner = uow.users.get_by_email(_email(owner_name))
        actor = container.actor_provider(owner.id)
        data = LeadData(contact, LeadSource.REFERRAL, company, email, phone)
        container.leads.create(actor, data)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="crm")
    sub = parser.add_subparsers(dest="command", required=True)
    p_admin = sub.add_parser("create-admin")
    p_admin.add_argument("--email", required=True)
    p_admin.add_argument("--name", required=True)
    sub.add_parser("seed-demo")
    sub.add_parser("seed-catalog", help="Demo kataloğunu var olan veritabanına ekler")
    args = parser.parse_args(argv)

    settings = get_settings()
    configure_logging("crm-cli", settings.log_level)
    container = Container(settings)
    try:
        if args.command == "create-admin":
            password = os.environ.get("CRM_ADMIN_PASSWORD") or getpass.getpass("Parola: ")
            user = create_admin(container, args.email, args.name, password)
            print(f"Admin oluşturuldu: {user.email}", file=sys.stderr)
        elif args.command == "seed-catalog":
            seed_catalog(container)
        else:
            password = os.environ.get("CRM_SEED_PASSWORD")
            if not password:
                parser.error("CRM_SEED_PASSWORD ortam değişkeni gerekli")
            seed_demo(container, password)
    except DomainError as exc:
        print(f"Hata: {exc.code} {exc.message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
