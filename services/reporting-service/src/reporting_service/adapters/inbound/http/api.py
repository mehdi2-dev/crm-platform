"""Rapor indirme ucu (rest.md §3, ADR-0015). Yetki, işteki talep eden/ekip snapshot'ı ve JWT
claim'leriyle verilir; hazır değil, süresi dolmuş veya kapsam dışı aynı yanıtı alır (404)."""

from __future__ import annotations

import uuid
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from crm_common.context import user_id_var
from crm_common.http import AppError
from crm_common.jwt import TokenError
from reporting_service.adapters.outbound.jobs import SqlJobStore
from reporting_service.application.use_cases import ReportNotFound, open_report
from reporting_service.domain.model import Viewer

router = APIRouter(tags=["reports"])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def viewer(request: Request) -> Viewer:
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise AppError(401, "authentication_required", "Oturum açmanız gerekiyor.")
    try:
        claims = request.app.state.container.verifier.verify(token.strip())
    except TokenError as exc:
        raise AppError(401, exc.code, "Oturum geçersiz veya süresi dolmuş.") from exc
    user_id_var.set(str(claims.user_id))
    return Viewer(claims.user_id, claims.role, claims.team_id)


CurrentViewer = Annotated[Viewer, Depends(viewer)]


@router.get("/files/reports/{request_id}")
def download_report(request_id: uuid.UUID, request: Request, who: CurrentViewer):
    container = request.app.state.container
    with container.session_factory() as session:
        try:
            job, chunks = open_report(SqlJobStore(session), container.storage, who, request_id)
        except ReportNotFound as exc:
            raise AppError(404, "report_not_found", "Rapor hazır değil veya bulunamadı.") from exc
    name = job.file_name or f"{request_id}.xlsx"
    return StreamingResponse(chunks, media_type=XLSX, headers={
        "Content-Disposition": f"attachment; filename=\"{name}\"; filename*=UTF-8''{quote(name)}",
        "Content-Length": str(job.file_size or ""),
        "Cache-Control": "private, no-store",
    })  # fmt: skip
