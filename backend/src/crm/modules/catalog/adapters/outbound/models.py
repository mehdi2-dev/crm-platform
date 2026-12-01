"""Katalog tabloları (er.md §2.5)."""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    Table,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID

from crm.modules.catalog.domain.model import Category, MovementType, Product, ProductType
from crm.platform.db import Base


def _enum(cls, length):
    return Enum(
        cls, native_enum=False, length=length, values_callable=lambda e: [m.value for m in e]
    )


product_categories = Table(
    "product_categories",
    Base.metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("name", String(100), nullable=False),
    Column("description", Text),
    Column("is_active", Boolean, nullable=False, server_default=text("true")),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("deleted_at", DateTime(timezone=True)),
    Column("deleted_by", UUID(as_uuid=True), ForeignKey("users.id")),
    Index(
        "uq_product_categories_name",
        func.lower(text("name")),
        unique=True,
        postgresql_where=text("deleted_at IS NULL"),
    ),
)

products = Table(
    "products",
    Base.metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column(
        "category_id",
        UUID(as_uuid=True),
        ForeignKey("product_categories.id"),
        nullable=False,
        index=True,
    ),
    Column("sku", String(40), nullable=False, unique=True),
    Column("name", String(200), nullable=False),
    Column("description", Text),
    Column("type", _enum(ProductType, 10), nullable=False),
    Column("unit_price", Numeric(14, 2), nullable=False),
    Column("vat_rate", Numeric(5, 2), nullable=False),
    Column("stock", Integer),
    Column("is_active", Boolean, nullable=False, server_default=text("true")),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("deleted_at", DateTime(timezone=True)),
    Column("deleted_by", UUID(as_uuid=True), ForeignKey("users.id")),
    CheckConstraint("type IN ('physical', 'service')", name="type"),
    CheckConstraint("unit_price >= 0", name="unit_price"),
    CheckConstraint("vat_rate BETWEEN 0 AND 100", name="vat_rate"),
    CheckConstraint("stock >= 0", name="stock_non_negative"),
    CheckConstraint(
        "(type = 'physical' AND stock IS NOT NULL) OR (type = 'service' AND stock IS NULL)",
        name="stock_by_type",
    ),
    Index("ix_products_active", "is_active", postgresql_where=text("deleted_at IS NULL")),
    Index(
        "ix_products_name_trgm",
        "name",
        postgresql_using="gin",
        postgresql_ops={"name": "gin_trgm_ops"},
    ),
)

stock_movements = Table(
    "stock_movements",
    Base.metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("product_id", UUID(as_uuid=True), ForeignKey("products.id"), nullable=False),
    Column("movement_type", _enum(MovementType, 20), nullable=False),
    Column("quantity_delta", Integer, nullable=False),
    Column("stock_after", Integer, nullable=False),
    Column("sale_id", UUID(as_uuid=True), ForeignKey("sales.id", use_alter=True), index=True),
    Column("reason", Text),
    Column("created_by", UUID(as_uuid=True), ForeignKey("users.id")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("movement_type IN ('sale', 'cancel_return', 'manual_adjustment')", name="type"),
    CheckConstraint("quantity_delta <> 0", name="delta"),
    CheckConstraint("stock_after >= 0", name="stock_after"),
    CheckConstraint("movement_type <> 'manual_adjustment' OR reason IS NOT NULL", name="reason"),
    CheckConstraint("movement_type = 'manual_adjustment' OR sale_id IS NOT NULL", name="sale"),
    Index("ix_stock_movements_product_created", "product_id", text("created_at DESC")),
)

Base.registry.map_imperatively(Category, product_categories)
Base.registry.map_imperatively(Product, products)
