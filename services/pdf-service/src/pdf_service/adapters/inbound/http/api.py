"""PDF indirme uçları (rest.md §3, ADR-0015). Yetki, belgedeki sahip/ekip snapshot'ı ve JWT
claim'leriyle verilir; kayıt yoksa ve kapsam dışıysa yanıt aynıdır (404)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from crm_common.context import user_id_var
from crm_common.http import AppError
from crm_common.jwt import TokenError
from pdf_service.adapters.outbound.storage import SqlDocumentRepository
from pdf_service.application.use_cases import DocumentNotFound, open_document
from pdf_service.domain.model import DocumentType, Viewer

router = APIRouter(tags=["pdf"])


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


def _serve(
    request: Request, who: Viewer, kind: DocumentType, entity_id: uuid.UUID, version_no: int
) -> Response:
    container = request.app.state.container
    with container.session_factory() as session:
        try:
            document, content = open_document(
                SqlDocumentRepository(session), container.storage, who, kind, entity_id, version_no
            )
        except (DocumentNotFound, FileNotFoundError) as exc:
            raise AppError(404, "document_not_found", "Belge hazır değil veya bulunamadı.") from exc
    name = (
        f"{document.document_number}-v{document.version_no}.pdf"
        if kind is DocumentType.QUOTE
        else f"{document.document_number}.pdf"
    )
    return Response(content, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{name}"',
        "X-Document-Variant": str(document.variant),
        "Cache-Control": "private, no-store",
    })  # fmt: skip


@router.get("/files/pdf/quotes/{quote_id}/versions/{version_no}")
def quote_pdf(
    quote_id: uuid.UUID, version_no: int, request: Request, who: CurrentViewer
) -> Response:
    """Onaylı versiyonda resmi belge, değilse filigranlı taslak (ADR-0028)."""
    return _serve(request, who, DocumentType.QUOTE, quote_id, version_no)


@router.get("/files/pdf/sales/{sale_id}")
def sale_pdf(sale_id: uuid.UUID, request: Request, who: CurrentViewer) -> Response:
    return _serve(request, who, DocumentType.SALE, sale_id, 1)
