"""Centralized structured logging with request correlation and secret scrubbing."""

from __future__ import annotations

import contextvars
import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import Any

request_id_ctx_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")

_SECRET_PATTERN = re.compile(
    r"(?i)(api[_-]?key|token|secret|password|authorization)\s*[:=]\s*([^\s,;\"']+)"
)


def scrub_secrets(text: str) -> str:
    """Redact potential credentials from log messages."""
    return _SECRET_PATTERN.sub(r"\1=[REDACTED]", text)


class RequestIdFilter(logging.Filter):
    """Attach the active request correlation ID to every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_ctx_var.get("-")
        return True


class JsonLogFormatter(logging.Formatter):
    """Format log records as single-line JSON for observability."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", "-"),
            "message": scrub_secrets(record.getMessage()),
        }
        if record.exc_info:
            payload["exception"] = scrub_secrets(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


class TextLogFormatter(logging.Formatter):
    """Human-readable log formatter for local debugging."""

    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
        request_id = getattr(record, "request_id", "-")
        message = scrub_secrets(record.getMessage())
        base = f"{timestamp} | {record.levelname:<8} | {request_id} | {record.name} | {message}"
        if record.exc_info:
            base += "\n" + scrub_secrets(self.formatException(record.exc_info))
        return base


def configure_logging(log_level: str = "INFO", log_format: str = "json") -> None:
    """Configure root and uvicorn loggers consistently."""
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, log_level.upper(), logging.INFO))

    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(RequestIdFilter())
    if log_format == "text":
        handler.setFormatter(TextLogFormatter())
    else:
        handler.setFormatter(JsonLogFormatter())

    root_logger.handlers.clear()
    root_logger.addHandler(handler)

    for logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uv_logger = logging.getLogger(logger_name)
        uv_logger.handlers.clear()
        uv_logger.propagate = True
