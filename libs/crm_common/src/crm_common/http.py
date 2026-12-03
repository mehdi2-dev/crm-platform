"""FastAPI için ortak parçalar: correlation ID middleware ve problem+json hataları."""

from __future__ import annotations

import logging
import time
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from crm_common.context import correlation_id_var, new_correlation_id

CORRELATION_HEADER = "X-Correlation-ID"
PROBLEM_JSON = "application/problem+json"
logger = logging.getLogger(__name__)


access_logger = logging.getLogger("crm.http")


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """Correlation ID'yi alır veya üretir ve her isteği tek satırla loglar (ADR-0019).
    Sorgu dizesi loglanmaz (kişisel veri içerebilir); health uçları gürültü yapmasın
    diye atlanır."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get(CORRELATION_HEADER, "")
        value = incoming if 0 < len(incoming) <= 64 else new_correlation_id()
        token = correlation_id_var.set(value)
        started = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
        finally:
            path = request.url.path
            if not path.startswith("/health"):
                access_logger.log(
                    logging.WARNING if status >= 500 else logging.INFO,
                    "%s %s %s", request.method, path, status,
                    extra={"method": request.method, "path": path, "status": status,
                           "duration_ms": round((time.perf_counter() - started) * 1000, 1)},
                )  # fmt: skip
            correlation_id_var.reset(token)
        response.headers[CORRELATION_HEADER] = value
        return response


class AppError(Exception):
    """Uygulamanın HTTP'ye eşlenen hatası. `code` istemcinin dayandığı sabit koddur."""

    def __init__(
        self, status: int, code: str, detail: str = "", extra: dict[str, Any] | None = None
    ) -> None:
        super().__init__(detail or code)
        self.status = status
        self.code = code
        self.detail = detail
        self.extra = extra or {}


def problem(status: int, code: str, detail: str = "", **extra: Any) -> JSONResponse:
    body = {
        "type": f"https://crm.local/problems/{code}",
        "title": code,
        "status": status,
        "code": code,
        "detail": detail,
        "correlation_id": correlation_id_var.get(),
        **extra,
    }
    return JSONResponse(body, status_code=status, media_type=PROBLEM_JSON)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return problem(exc.status, exc.code, exc.detail, **exc.extra)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {"loc": list(e.get("loc", ())), "msg": e.get("msg"), "type": e.get("type")}
            for e in exc.errors()
        ]
        return problem(422, "validation_error", "İstek doğrulanamadı.", errors=errors)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return problem(exc.status_code, code, str(exc.detail))

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Beklenmeyen hata")
        return problem(500, "internal_error", "Beklenmeyen bir hata oluştu.")
