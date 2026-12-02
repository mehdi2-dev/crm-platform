"""`GET /api/v1/admin/system-status` (rest.md §2.12)."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, Request

from crm.platform.auth import CurrentActor

router = APIRouter(tags=["admin"])


@router.get("/admin/system-status")
def system_status(request: Request, actor: CurrentActor) -> dict[str, Any]:
    """Servis ve kuyruk durumu. Ulaşılamayan servis `down` görünür; yanıt yine 200'dür."""
    status = request.app.state.container.system_status(actor)
    data = asdict(status)
    data["services"] = [
        {k: v for k, v in service.items() if v is not None} for service in data["services"]
    ]
    return data
