"""JSON logging with a request-id context variable and secret redaction."""

from __future__ import annotations

import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

#: Set by the request-context middleware, read by every log record.
request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

_SENSITIVE = re.compile(
    r"(?i)\b(token|api[_-]?key|apikey|authorization|secret|password)\b(\s*[=:]\s*)(\"?[^\s\",}]+)"
)

_CONFIGURED = False


def redact(text: str) -> str:
    """Remove anything that looks like a credential from a log line."""
    return _SENSITIVE.sub(r"\1\2[redacted]", text)


class JsonFormatter(logging.Formatter):
    """One JSON object per line, stable keys, redacted message."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": redact(record.getMessage()),
            "request_id": request_id_var.get(),
        }
        for key in ("event", "method", "path", "status_code", "duration_ms", "stage"):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        if record.exc_info:
            payload["exception"] = redact(self.formatException(record.exc_info))[-4000:]
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Idempotently install the JSON handler on the root logger."""
    global _CONFIGURED
    root = logging.getLogger()
    root.setLevel(level)
    if _CONFIGURED:
        return

    handler = logging.StreamHandler(stream=sys.stdout)
    handler.setFormatter(JsonFormatter())
    root.handlers = [handler]
    # uvicorn installs its own handlers; route them through ours instead.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers = []
        logger.propagate = True
    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
