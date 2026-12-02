"""Belge kuralları: taslak/resmi/önizleme ayrımı ve yetki (ADR-0028, ADR-0026, ADR-0015)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from enum import StrEnum

MAX_PREVIEW_BYTES = 5 * 1024 * 1024


class DocumentType(StrEnum):
    QUOTE = "quote"
    SALE = "sale"


class Variant(StrEnum):
    DRAFT = "draft"  # QuoteCreated/QuoteRevised: her sayfada "TASLAK – ONAYLANMAMIŞTIR"
    FINAL = "final"  # yalnızca onaylı versiyon (QuoteDecided approved) ve satış belgesi
    PREVIEW = "preview"  # RPC önizleme; saklanmaz


WATERMARKS = {
    Variant.DRAFT: "TASLAK – ONAYLANMAMIŞTIR",
    Variant.PREVIEW: "ÖNİZLEME",
    Variant.FINAL: None,
}


def watermark(variant: Variant) -> str | None:
    return WATERMARKS[variant]


def file_path(
    document_type: DocumentType, entity_id: uuid.UUID, version_no: int, variant: Variant
) -> str:
    """Deterministik yol: aynı mesaj tekrar işlenirse aynı dosyanın üzerine yazılır."""
    return f"{document_type}/{entity_id}/v{version_no}-{variant}.pdf"


@dataclass(frozen=True, slots=True)
class Viewer:
    """JWT claim'lerinden gelen kişi; yardımcı servis CRM'e sormaz (ADR-0005)."""

    user_id: uuid.UUID
    role: str
    team_id: uuid.UUID | None

    def can_see(self, owner_id: uuid.UUID, team_id: uuid.UUID | None) -> bool:
        if self.role == "admin":
            return True
        if self.role == "manager":
            return self.team_id is not None and team_id == self.team_id
        return owner_id == self.user_id


@dataclass(frozen=True, slots=True)
class Document:
    id: uuid.UUID
    document_type: DocumentType
    entity_id: uuid.UUID
    version_no: int
    variant: Variant
    document_number: str
    file_path: str
    file_size: int
    owner_id: uuid.UUID
    team_id: uuid.UUID | None


def best_quote_document(documents: list[Document]) -> Document | None:
    """Resmi belge varsa o, yoksa filigranlı taslak (ADR-0028)."""
    by_variant = {d.variant: d for d in documents}
    return by_variant.get(Variant.FINAL) or by_variant.get(Variant.DRAFT)
