"""stdout'a tek satır JSON log (ADR-0019). Graylog'a GELF log driver'ı ile gider."""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import Any

from crm_common.context import correlation_id_var, user_id_var

_RESERVED = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}

# Hassas alanlar loga hiçbir zaman açık yazılmaz (ADR-0019): adı eşleşen her anahtar,
# iç içe sözlüklerde de maskelenir; mesaj metnindeki Bearer token'ları da gizlenir.
MASK = "***"
_SENSITIVE = re.compile(
    r"pass(word)?|secret|token|authorization|cookie|national_id|tckn|tc_kimlik", re.IGNORECASE
)
_BEARER = re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=-]+", re.IGNORECASE)


def redact(value: Any, key: str | None = None) -> Any:
    if key is not None and _SENSITIVE.search(key):
        return MASK
    if isinstance(value, dict):
        return {k: redact(v, str(k)) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [redact(v) for v in value]
    if isinstance(value, str):
        return _BEARER.sub(rf"\1{MASK}", value)
    return value


class JsonFormatter(logging.Formatter):
    def __init__(self, service: str) -> None:
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "service": self.service,
            "logger": record.name,
            "message": redact(record.getMessage()),
            "correlation_id": correlation_id_var.get(),
            "user_id": user_id_var.get(),
        }
        for key, value in vars(record).items():
            if key not in _RESERVED and not key.startswith("_"):
                entry[key] = redact(value, key)
        if record.exc_info:
            entry["exception"] = redact(self.formatException(record.exc_info))
        return json.dumps(entry, ensure_ascii=False, default=str)


def configure_logging(service: str, level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter(service))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level.upper())
    # Kütüphanelerin ayrıntılı INFO logları (ör. PDF üretiminde font alt kümeleri) önemli
    # satırları boğmasın.
    for noisy in ("pika", "apscheduler.executors.default", "uvicorn.access", "fontTools",
                  "weasyprint", "httpx", "httpcore"):  # fmt: skip
        logging.getLogger(noisy).setLevel(logging.WARNING)
