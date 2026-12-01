"""Katalog uçları (rest.md §2.5)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from crm.modules.catalog.application.use_cases import ProductData, ProductFilters
from crm.modules.catalog.domain.model import ProductType
from crm.platform.auth import CurrentActor
from crm.shared.application.pagination import PageRequest

router = APIRouter(tags=["catalog"])


def use_cases(request: Request):
    return request.app.state.container.catalog


UseCases = Annotated[Any, Depends(use_cases)]


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    description: str | None
    is_active: bool


class CategoryIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=1000)


class CategoryPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    is_active: bool | None = None


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    category_id: uuid.UUID
    sku: str
    name: str
    description: str | None
    type: ProductType
    unit_price: Decimal
    vat_rate: Decimal
    stock: int | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ProductPage(BaseModel):
    items: list[ProductOut]
    page: int
    page_size: int
    total: int


class ProductIn(BaseModel):
    category_id: uuid.UUID
    sku: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    type: ProductType
    unit_price: Decimal
    vat_rate: Decimal
    stock: int | None = None


class ProductPatch(BaseModel):
    category_id: uuid.UUID | None = None
    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    unit_price: Decimal | None = None
    vat_rate: Decimal | None = None


class StockAdjustIn(BaseModel):
    quantity_delta: int
    reason: str = Field(max_length=1000)


class MovementOut(BaseModel):
    id: int
    movement_type: str
    quantity_delta: int
    stock_after: int
    sale_id: uuid.UUID | None
    reason: str | None
    created_by: uuid.UUID | None
    created_at: datetime


class MovementPage(BaseModel):
    items: list[MovementOut]
    page: int
    page_size: int
    total: int


@router.get("/categories", response_model=list[CategoryOut])
def list_categories(actor: CurrentActor, uc: UseCases):
    return uc.categories.list(actor)


@router.post("/categories", response_model=CategoryOut, status_code=201)
def create_category(body: CategoryIn, actor: CurrentActor, uc: UseCases):
    return uc.categories.create(actor, body.name, body.description)


@router.patch("/categories/{category_id}", response_model=CategoryOut)
def update_category(category_id: uuid.UUID, body: CategoryPatch, actor: CurrentActor, uc: UseCases):
    return uc.categories.update(actor, category_id, body.model_dump(exclude_unset=True))


@router.delete("/categories/{category_id}", status_code=204)
def delete_category(category_id: uuid.UUID, actor: CurrentActor, uc: UseCases) -> Response:
    uc.categories.delete(actor, category_id)
    return Response(status_code=204)


@router.get("/products", response_model=ProductPage)
def list_products(
    actor: CurrentActor,
    uc: UseCases,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    category_id: uuid.UUID | None = None,
    type: ProductType | None = None,
    is_active: bool | None = None,
    q: Annotated[str | None, Query(min_length=2, max_length=100)] = None,
    sort: Annotated[str, Query(pattern="^-?(name|unit_price)$")] = "name",
):
    result = uc.products.list(
        actor, ProductFilters(category_id, type, is_active, q, sort), PageRequest(page, page_size)
    )
    return ProductPage(
        items=[ProductOut.model_validate(p) for p in result.items],
        page=result.page,
        page_size=result.page_size,
        total=result.total,
    )


@router.post("/products", response_model=ProductOut, status_code=201)
def create_product(body: ProductIn, actor: CurrentActor, uc: UseCases, response: Response):
    product = uc.products.create(actor, ProductData(**body.model_dump()))
    response.headers["Location"] = f"/api/v1/products/{product.id}"
    return product


@router.get("/products/{product_id}", response_model=ProductOut)
def get_product(product_id: uuid.UUID, actor: CurrentActor, uc: UseCases):
    return uc.products.get(actor, product_id)


@router.patch("/products/{product_id}", response_model=ProductOut)
def update_product(product_id: uuid.UUID, body: ProductPatch, actor: CurrentActor, uc: UseCases):
    return uc.products.update(actor, product_id, body.model_dump(exclude_unset=True))


@router.post("/products/{product_id}/activate", response_model=ProductOut)
def activate_product(product_id: uuid.UUID, actor: CurrentActor, uc: UseCases):
    return uc.products.set_active(actor, product_id, True)


@router.post("/products/{product_id}/deactivate", response_model=ProductOut)
def deactivate_product(product_id: uuid.UUID, actor: CurrentActor, uc: UseCases):
    return uc.products.set_active(actor, product_id, False)


@router.delete("/products/{product_id}", status_code=204)
def delete_product(product_id: uuid.UUID, actor: CurrentActor, uc: UseCases) -> Response:
    uc.products.delete(actor, product_id)
    return Response(status_code=204)


@router.get("/products/{product_id}/stock-movements", response_model=MovementPage)
def stock_movements(
    product_id: uuid.UUID,
    actor: CurrentActor,
    uc: UseCases,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    result = uc.products.movements(actor, product_id, PageRequest(page, page_size))
    return MovementPage(
        items=[MovementOut(**m) for m in result.items],
        page=result.page,
        page_size=result.page_size,
        total=result.total,
    )


@router.post("/products/{product_id}/stock-adjustments", response_model=ProductOut)
def adjust_stock(product_id: uuid.UUID, body: StockAdjustIn, actor: CurrentActor, uc: UseCases):
    return uc.products.adjust_stock(actor, product_id, body.quantity_delta, body.reason)
