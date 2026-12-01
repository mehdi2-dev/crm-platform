"""/health/live ve /health/ready uçları. Ready, verilen kontrollerin hepsi geçerse 200 döner."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import Engine, text

logger = logging.getLogger(__name__)
HealthCheck = Callable[[], None]


def database_check(engine: Engine) -> HealthCheck:
    def check() -> None:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))

    return check


def health_router(checks: Mapping[str, HealthCheck]) -> APIRouter:
    router = APIRouter(prefix="/health", tags=["health"])

    @router.get("/live")
    def live() -> dict[str, str]:
        return {"status": "ok"}

    @router.get("/ready")
    def ready() -> JSONResponse:
        results: dict[str, str] = {}
        for name, check in checks.items():
            try:
                check()
                results[name] = "ok"
            except Exception as exc:  # noqa: BLE001 - durum raporu, hata yutulur
                logger.warning("Hazırlık kontrolü başarısız", extra={"check": name})
                results[name] = f"down: {type(exc).__name__}"
        healthy = all(v == "ok" for v in results.values())
        return JSONResponse(
            {"status": "ok" if healthy else "down", "checks": results},
            status_code=200 if healthy else 503,
        )

    return router
