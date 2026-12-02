"""Domain ve application hataları. HTTP'ye eşleme `crm.platform.errors`'tadır."""

from __future__ import annotations


class DomainError(Exception):
    """İş kuralı ihlali. `code` istemcinin dayandığı sabit hata kodudur (rest.md §1.5)."""

    def __init__(self, code: str, message: str = "", **extra: object) -> None:
        super().__init__(message or code)
        self.code = code
        self.message = message
        self.extra = extra


class Unauthenticated(DomainError):
    """Kimlik doğrulanamadı (401)."""


class TooManyAttempts(DomainError):
    """Deneme sınırı aşıldı (429). `retry_after` saniye cinsindendir."""

    def __init__(self, retry_after: int) -> None:
        super().__init__("too_many_attempts", "Çok fazla başarısız deneme.")
        self.retry_after = retry_after


class NotFound(DomainError):
    """Kayıt yok, silinmiş veya kapsam dışı (ayırt edilmez, ADR-0005)."""

    def __init__(
        self, code: str = "resource_not_found", message: str = "Kayıt bulunamadı."
    ) -> None:
        super().__init__(code, message)


class Forbidden(DomainError):
    """Kayıt görünür ama işlem için izin yok (403)."""


class PermissionDenied(Forbidden):
    def __init__(self, permission: str) -> None:
        super().__init__("permission_denied", "Bu işlem için yetkiniz yok.")
        self.permission = permission


class Conflict(DomainError):
    """Durum geçişi veya benzersizlik çakışması (409)."""


class ValidationFailed(DomainError):
    """Girdi iş kurallarına uymuyor (422)."""


class ServiceUnavailable(DomainError):
    """Bağımlı bir servis şu an yanıt veremiyor (503); ana işlemler etkilenmez."""
