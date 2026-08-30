"""
Cartena Structured Logging & Correlation ID Management.

Provides contextvars-based correlation ID propagation across async tasks,
custom logging filters, sensitive data masking, and structured JSON / text formatting.
"""

from __future__ import annotations

import contextvars
import json
import logging
import re
import uuid
from typing import Any

# Global contextvar for tracking active correlation/request ID per async context
_correlation_id_ctx: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "correlation_id", default=None
)

_SENSITIVE_PATTERNS = [
    (re.compile(r"(?i)(bearer\s+)[a-zA-Z0-9_\-\.]{8,}"), r"\1***REDACTED***"),
    (re.compile(r"(?i)(api[_-]?key[\"'\s:=]+)[a-zA-Z0-9_\-\.]{8,}"), r"\1***REDACTED***"),
    (re.compile(r"(?i)(password[\"'\s:=]+)[^\"'\s,;]{4,}"), r"\1***REDACTED***"),
    (re.compile(r"(?i)(secret[\"'\s:=]+)[a-zA-Z0-9_\-\.]{8,}"), r"\1***REDACTED***"),
]


def sanitize_log_message(msg: str) -> str:
    """Masks authorization tokens, API keys, and passwords from log strings."""
    if not isinstance(msg, str):
        return msg
    for pattern, repl in _SENSITIVE_PATTERNS:
        msg = pattern.sub(repl, msg)
    return msg


def get_correlation_id() -> str | None:
    """Returns the active correlation ID or None if not set."""
    return _correlation_id_ctx.get()


def set_correlation_id(cid: str | None = None) -> tuple[str, contextvars.Token[str | None]]:
    """
    Sets or generates a correlation ID in the current async context.
    Returns (correlation_id, token).
    """
    new_id = cid or str(uuid.uuid4())
    token = _correlation_id_ctx.set(new_id)
    return new_id, token


def reset_correlation_id(token: contextvars.Token[str | None]) -> None:
    """Resets the correlation ID to its previous state."""
    _correlation_id_ctx.reset(token)


class CorrelationFilter(logging.Filter):
    """
    Logging filter that injects `correlation_id` into every LogRecord and sanitizes messages.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        cid = get_correlation_id()
        record.correlation_id = cid if cid else "-"
        if isinstance(record.msg, str):
            record.msg = sanitize_log_message(record.msg)
        return True


class StructuredJsonFormatter(logging.Formatter):
    """
    Formats log records as single-line structured JSON objects for observability.
    """

    def format(self, record: logging.LogRecord) -> str:
        raw_msg = sanitize_log_message(record.getMessage())
        log_obj: dict[str, Any] = {
            "timestamp": self.formatTime(record, self.datefmt),
            "level": record.levelname,
            "logger": record.name,
            "correlation_id": getattr(record, "correlation_id", "-"),
            "message": raw_msg,
        }

        if record.exc_info:
            log_obj["exception"] = self.formatException(record.exc_info)

        # Include custom extra fields if attached
        if hasattr(record, "extra_fields") and isinstance(record.extra_fields, dict):
            sanitized_extras = {}
            for k, v in record.extra_fields.items():
                if any(sec in k.lower() for sec in ("pass", "secret", "token", "auth", "key")):
                    sanitized_extras[k] = "***REDACTED***"
                else:
                    sanitized_extras[k] = v
            log_obj.update(sanitized_extras)

        return json.dumps(log_obj, default=str)


def setup_logging(
    log_level: str = "INFO",
    json_format: bool = False,
) -> None:
    """
    Initializes application-wide structured logging with correlation filter.
    """
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level.upper())

    # Clear existing handlers to avoid duplicates
    for handler in list(root_logger.handlers):
        root_logger.removeHandler(handler)

    console_handler = logging.StreamHandler()
    console_handler.addFilter(CorrelationFilter())

    if json_format:
        console_handler.setFormatter(StructuredJsonFormatter())
    else:
        text_format = "%(asctime)s | %(levelname)-8s | [%(correlation_id)s] | %(name)s | %(message)s"
        console_handler.setFormatter(logging.Formatter(text_format))

    root_logger.addHandler(console_handler)
