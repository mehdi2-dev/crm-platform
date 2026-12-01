"""`UnitOfWork` portunun SQLAlchemy adaptörü.

Event'ler (outbox) ve audit kayıtları iş verisiyle aynı session'a, dolayısıyla aynı
transaction'a yazılır. Commit sonrası işler (cache invalidation) yalnızca commit başarılıysa
çalışır; rollback olan bir işlem cache'i boşa silmez (ADR-0023).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from types import TracebackType
from typing import Self

from sqlalchemy.orm import Session, sessionmaker

from crm.platform.outbox import OutboxEventPublisher
from crm.shared.application.ports import AuditLogger

logger = logging.getLogger(__name__)
AuditFactory = Callable[[Session], AuditLogger]


class SqlAlchemyUnitOfWork:
    def __init__(self, session_factory: sessionmaker[Session], audit_factory: AuditFactory) -> None:
        self._session_factory = session_factory
        self._audit_factory = audit_factory
        self._session: Session | None = None
        self._after_commit: list[Callable[[], None]] = []

    @property
    def session(self) -> Session:
        if self._session is None:
            raise RuntimeError("UnitOfWork 'with' bloğu dışında kullanıldı")
        return self._session

    def __enter__(self) -> Self:
        self._session = self._session_factory()
        self._after_commit = []
        self.events = OutboxEventPublisher(self._session)
        self.audit = self._audit_factory(self._session)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        try:
            # Döndürülen domain nesneleri blok dışında da okunabilsin: rollback nesneleri
            # "expire" eder, bu yüzden önce session'dan ayrılırlar (yüklü durumları korunur).
            self.session.expunge_all()
            self.rollback()  # commit edilmemiş her şey geri alınır
        finally:
            self.session.close()
            self._session = None

    def commit(self) -> None:
        self.session.commit()
        callbacks, self._after_commit = self._after_commit, []
        for callback in callbacks:
            try:
                callback()
            except Exception:  # noqa: BLE001 - commit olmuş işi bozmamalı
                logger.warning("Commit sonrası iş başarısız", exc_info=True)

    def rollback(self) -> None:
        self.session.rollback()
        self._after_commit = []

    def after_commit(self, callback: Callable[[], None]) -> None:
        self._after_commit.append(callback)
