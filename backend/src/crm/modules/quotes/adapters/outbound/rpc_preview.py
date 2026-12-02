"""`QuotePreviewRenderer` portunun RabbitMQ RPC adaptörü (ADR-0026)."""

from __future__ import annotations

import json
from typing import Any

from crm.platform.outbox import to_json
from crm.shared.domain.errors import ServiceUnavailable
from crm_messaging.rpc import RpcClient, RpcUnavailable

MAX_BYTES = 5 * 1024 * 1024


class RabbitRpcPreviewRenderer:
    def __init__(self, client: RpcClient) -> None:
        self._client = client

    def render(self, request: dict[str, Any], correlation_id: str | None) -> bytes:
        body = json.dumps(to_json(request), ensure_ascii=False).encode()
        try:
            reply = self._client.call(body, message_type="RenderQuotePreview",
                                      correlation_id=correlation_id)  # fmt: skip
        except RpcUnavailable as exc:
            raise ServiceUnavailable(
                "pdf_preview_unavailable", "Önizleme şu an üretilemiyor; birazdan tekrar deneyin."
            ) from exc
        if reply.content_type != "application/pdf" or len(reply.body) > MAX_BYTES:
            raise ServiceUnavailable("pdf_preview_unavailable", "Önizleme üretilemedi.")
        return reply.body
