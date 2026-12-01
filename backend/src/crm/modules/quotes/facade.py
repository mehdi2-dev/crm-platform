"""`quotes` modülünün diğer modüllere açılan tek girişi: satış için teklif kilidi ve
kullanım kontrolleri (müşteri/ürün silme engeli)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy.orm import Session

from crm.modules.quotes.adapters.outbound.sql import (
    SqlQuoteRepository,
    customer_has_quotes,
    product_in_quotes,
)
from crm.modules.quotes.domain.model import Quote, QuoteStatus, QuoteVersion
from crm.shared.domain.access import AccessScope


class QuoteForSale:
    """Satış use case'inin gördüğü teklif: güncel versiyon ve snapshot'ları."""

    def __init__(self, quote: Quote, version: QuoteVersion) -> None:
        self._quote = quote
        self._version = version

    id = property(lambda self: self._quote.id)
    number = property(lambda self: self._quote.quote_number)
    customer_id = property(lambda self: self._quote.customer_id)
    owner_id = property(lambda self: self._quote.owner_id)
    team_id = property(lambda self: self._quote.team_id)
    created_at = property(lambda self: self._quote.created_at)
    version_id = property(lambda self: self._version.id)
    version_no = property(lambda self: self._version.version_no)
    lines = property(lambda self: self._version.lines)

    @property
    def status(self) -> str:
        return str(QuoteStatus(self._version.status))

    def totals(self) -> dict[str, Any]:
        return self._version.totals()

    def expire_if_due(self, today: date, now: datetime) -> bool:
        return self._quote.expire_if_due(self._version, today, now)

    def mark_converted(self, now: datetime) -> None:
        self._quote.mark_converted(self._version, now)


class QuotesGateway:
    def __init__(self, session: Session) -> None:
        self._repo = SqlQuoteRepository(session)
        self._s = session

    def find(self, quote_id: uuid.UUID, scope: AccessScope) -> bool:
        return self._repo.get(quote_id, scope) is not None

    def lock_for_sale(self, quote_id: uuid.UUID, scope: AccessScope) -> QuoteForSale | None:
        quote = self._repo.get(quote_id, scope, for_update=True)
        if quote is None:
            return None
        return QuoteForSale(quote, self._repo.version(quote.id, quote.current_version_no))

    def customer_in_use(self, customer_id: uuid.UUID) -> bool:
        return customer_has_quotes(self._s, customer_id)

    def product_in_use(self, product_id: uuid.UUID) -> bool:
        return product_in_quotes(self._s, product_id)


def move_open_quotes(session: Session, owner_id: uuid.UUID, team_id: uuid.UUID | None) -> int:
    """Kullanıcının ekibi değişince açık (draft/pending_approval/approved) teklifleri taşınır;
    kapanmış teklif ve satışlar kapanış anındaki ekipte kalır (EK-12)."""
    from sqlalchemy import update

    from crm.modules.quotes.adapters.outbound.models import quotes

    result = session.execute(
        update(quotes)
        .where(
            quotes.c.owner_id == owner_id,
            quotes.c.status.in_(["draft", "pending_approval", "approved"]),
        )
        .values(team_id=team_id)
    )
    return result.rowcount
