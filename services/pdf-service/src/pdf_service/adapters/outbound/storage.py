from __future__ import annotations

import os
import tempfile
import uuid
from pathlib import Path

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from pdf_service.adapters.outbound.models import documents
from pdf_service.domain.model import Document, DocumentType, Variant


class LocalFileStorage:
    """Docker volume'u (ADR: onay paketi §6/10). Geçici dosyaya yazılıp atomik `rename`
    edilir; okuyan taraf yarım dosya görmez, tekrar mesajda aynı yol üzerine yazılır."""

    def __init__(self, root: str) -> None:
        self._root = Path(root)

    def _resolve(self, path: str) -> Path:
        target = (self._root / path).resolve()
        if self._root.resolve() not in target.parents:
            raise ValueError("Geçersiz dosya yolu")
        return target

    def write(self, path: str, content: bytes) -> None:
        target = self._resolve(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".tmp-")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, target)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def read(self, path: str) -> bytes:
        return self._resolve(path).read_bytes()


def _document(row) -> Document:
    return Document(
        row.id, DocumentType(row.document_type), row.entity_id, row.version_no,
        Variant(row.variant),
        row.document_number, row.file_path, row.file_size, row.owner_id, row.team_id,
    )  # fmt: skip


class SqlDocumentRepository:
    def __init__(self, session: Session) -> None:
        self._s = session

    def exists(self, document_type, entity_id, version_no, variant) -> bool:
        return bool(self.find(document_type, entity_id, version_no, variant))

    def add(
        self, document: Document, *, sha256: str, message_id: uuid.UUID, correlation_id
    ) -> None:
        self._s.execute(
            insert(documents).values(
                id=document.id, document_type=str(document.document_type),
                entity_id=document.entity_id, version_no=document.version_no,
                variant=str(document.variant), document_number=document.document_number,
                file_path=document.file_path, file_size=document.file_size, sha256=sha256,
                owner_id=document.owner_id, team_id=document.team_id,
                source_message_id=message_id, correlation_id=correlation_id,
            )
        )  # fmt: skip

    def find(self, document_type, entity_id, version_no, variant=None) -> list[Document]:
        query = select(documents).where(
            documents.c.document_type == str(document_type),
            documents.c.entity_id == entity_id,
            documents.c.version_no == version_no,
        )
        if variant is not None:
            query = query.where(documents.c.variant == str(variant))
        return [_document(r) for r in self._s.execute(query)]
