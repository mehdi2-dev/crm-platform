"""Domain ve application hataları. HTTP'ye eşleme `crm.platform.errors`'tadır."""

from __future__ import annotations


class DomainError(Exception):
    """İş kuralı ihlali. `code` istemcinin dayandığı sabit hata kodudur (rest.md §2)."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code
        self.message = message


class NotFound(DomainError):
    """Kayıt yok veya kapsam dışı (ikisi bilerek ayırt edilmez, ADR-0005)."""


class Forbidden(DomainError):
    """Kayıt görünür ama işlem için izin yok."""


class Conflict(DomainError):
    """Durum geçişi veya benzersizlik çakışması."""


class ValidationFailed(DomainError):
    """Girdi iş kurallarına uymuyor."""
