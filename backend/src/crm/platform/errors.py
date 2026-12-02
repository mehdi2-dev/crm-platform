"""Domain hatalarının HTTP problem+json yanıtlarına eşlenmesi (rest.md §2)."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from crm.shared.domain.errors import (
    Conflict,
    DomainError,
    Forbidden,
    NotFound,
    ServiceUnavailable,
    TooManyAttempts,
    Unauthenticated,
    ValidationFailed,
)
from crm_common.http import problem

_STATUS: dict[type[DomainError], int] = {
    Unauthenticated: 401,
    TooManyAttempts: 429,
    ServiceUnavailable: 503,
    NotFound: 404,
    Forbidden: 403,
    Conflict: 409,
    ValidationFailed: 422,
}


def status_for(error: DomainError) -> int:
    for cls in type(error).__mro__:
        if cls in _STATUS:
            return _STATUS[cls]
    return 422


# DB kısıtları son savunma hattıdır (ör. iki eşzamanlı istek uygulama kontrolünü birlikte
# geçerse). İhlal edilen kısıt adına göre istemciye anlamlı hata kodu döner.
_CONSTRAINT_CODES: dict[str, tuple[int, str, str]] = {
    "uq_sales_quote_id": (409, "quote_already_converted", "Bu tekliften zaten satış yapılmış."),
    "ck_products_stock_non_negative": (409, "insufficient_stock", "Stok yetersiz."),
    "uq_leads_open_email": (409, "duplicate_lead", "Aynı e-postayla açık bir lead var."),
    "uq_leads_open_tax_number": (
        409,
        "duplicate_lead",
        "Aynı vergi numarasıyla açık bir lead var.",
    ),
    "uq_customers_email": (409, "duplicate_customer", "Aynı e-postayla bir müşteri var."),
    "uq_customers_tax_number": (
        409,
        "duplicate_customer",
        "Aynı vergi numarasıyla bir müşteri var.",
    ),
    "products_sku_key": (409, "sku_taken", "Bu SKU kullanılmış."),
    "uq_users_email": (409, "email_taken", "Bu e-posta adresi kullanılıyor."),
}


def install_domain_error_handler(app: FastAPI) -> None:
    @app.exception_handler(IntegrityError)
    async def _integrity(_: Request, exc: IntegrityError) -> JSONResponse:
        name = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        status, code, message = _CONSTRAINT_CODES.get(
            name or "", (409, "conflict", "Kayıt başka bir işlemle çakıştı; tekrar deneyin.")
        )
        return problem(status, code, message)

    @app.exception_handler(DomainError)
    async def _domain(_: Request, exc: DomainError) -> JSONResponse:
        response = problem(status_for(exc), exc.code, exc.message, **exc.extra)
        if isinstance(exc, TooManyAttempts):
            response.headers["Retry-After"] = str(exc.retry_after)
        if isinstance(exc, Unauthenticated):
            response.headers["WWW-Authenticate"] = "Bearer"
        return response
