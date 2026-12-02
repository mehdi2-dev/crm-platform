"""PDF use case'leri: event'ten belge üretimi, önizleme, yetkili indirme."""

from __future__ import annotations

import hashlib
import uuid
from typing import Any, Protocol

from pdf_service.domain.model import (
    MAX_PREVIEW_BYTES,
    Document,
    DocumentType,
    Variant,
    Viewer,
    best_quote_document,
    file_path,
    watermark,
)


class Renderer(Protocol):
    def render(self, kind: DocumentType, data: dict[str, Any], watermark: str | None) -> bytes: ...


class FileStorage(Protocol):
    def write(self, path: str, content: bytes) -> None:
        """Atomik yazar (geçici dosya + rename): yarım dosya görünmez."""
        ...

    def read(self, path: str) -> bytes: ...


class DocumentRepository(Protocol):
    def exists(
        self, document_type: DocumentType, entity_id: uuid.UUID, version_no: int, variant: Variant
    ) -> bool: ...
    def add(
        self, document: Document, *, sha256: str, message_id: uuid.UUID, correlation_id: str | None
    ) -> None: ...
    def find(
        self, document_type: DocumentType, entity_id: uuid.UUID, version_no: int
    ) -> list[Document]: ...


class DocumentNotFound(Exception):
    """Belge yok, henüz üretilmedi veya kapsam dışı (ayırt edilmez, rest.md §3)."""


class PreviewTooLarge(Exception):
    pass


# Event → (belge tipi, varyant). QuoteDecided routing key'i yalnızca onaylıları getirir.
EVENT_DOCUMENTS: dict[str, tuple[DocumentType, Variant]] = {
    "QuoteCreated": (DocumentType.QUOTE, Variant.DRAFT),
    "QuoteRevised": (DocumentType.QUOTE, Variant.DRAFT),
    "QuoteDecided": (DocumentType.QUOTE, Variant.FINAL),
    "SaleCompleted": (DocumentType.SALE, Variant.FINAL),
}


def _identity(kind: DocumentType, payload: dict[str, Any]) -> tuple[uuid.UUID, int, str]:
    if kind is DocumentType.QUOTE:
        return (
            uuid.UUID(str(payload["quote_id"])),
            int(payload["version_no"]),
            payload["quote_number"],
        )
    return uuid.UUID(str(payload["sale_id"])), 1, payload["sale_number"]


def generate_document(
    repo: DocumentRepository,
    storage: FileStorage,
    renderer: Renderer,
    *,
    event_type: str,
    payload: dict[str, Any],
    message_id: uuid.UUID,
    correlation_id: str | None,
) -> Document | None:
    """Belgeyi üretir ve kaydeder. Reddedilen teklif veya zaten var olan belge için None."""
    kind, variant = EVENT_DOCUMENTS[event_type]
    if event_type == "QuoteDecided" and payload.get("decision") != "approved":
        return None
    entity_id, version_no, number = _identity(kind, payload)
    if repo.exists(kind, entity_id, version_no, variant):
        return None
    content = renderer.render(kind, payload, watermark(variant))
    path = file_path(kind, entity_id, version_no, variant)
    storage.write(path, content)
    owner = payload["owner"]
    document = Document(
        id=uuid.uuid4(),
        document_type=kind,
        entity_id=entity_id,
        version_no=version_no,
        variant=variant,
        document_number=number,
        file_path=path,
        file_size=len(content),
        owner_id=uuid.UUID(str(owner["user_id"])),
        team_id=uuid.UUID(str(owner["team_id"])) if owner.get("team_id") else None,
    )
    repo.add(
        document,
        sha256=hashlib.sha256(content).hexdigest(),
        message_id=message_id,
        correlation_id=correlation_id,
    )
    return document


def render_preview(renderer: Renderer, quote: dict[str, Any]) -> bytes:
    """Saklanmayan, "ÖNİZLEME" filigranlı teklif PDF'i (ADR-0026)."""
    content = renderer.render(DocumentType.QUOTE, quote, watermark(Variant.PREVIEW))
    if len(content) > MAX_PREVIEW_BYTES:
        raise PreviewTooLarge(f"{len(content)} bayt")
    return content


def open_document(
    repo: DocumentRepository,
    storage: FileStorage,
    viewer: Viewer,
    kind: DocumentType,
    entity_id: uuid.UUID,
    version_no: int,
) -> tuple[Document, bytes]:
    documents = repo.find(kind, entity_id, version_no)
    document = (
        best_quote_document(documents)
        if kind is DocumentType.QUOTE
        else (documents[0] if documents else None)
    )
    if document is None or not viewer.can_see(document.owner_id, document.team_id):
        raise DocumentNotFound()
    return document, storage.read(document.file_path)
