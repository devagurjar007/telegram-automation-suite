"""Structured logging with automatic redaction of Telegram bot tokens and secrets."""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime

_REDACTION_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # Telegram bot token: <digits>:<alnum_- 30+>
    (re.compile(r"\b\d{6,14}:[A-Za-z0-9_-]{30,}\b"), "[REDACTED_BOT_TOKEN]"),
    # Telegram API URL path embedding token
    (re.compile(r"/bot\d{6,14}:[A-Za-z0-9_-]{30,}"), "/bot[REDACTED_BOT_TOKEN]"),
    # Bearer tokens
    (re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-+=]+"), "Bearer [REDACTED]"),
    # Fernet ciphertext prefix (gAAAA...)
    (re.compile(r"\bgAAAA[A-Za-z0-9_\-=]{20,}"), "[REDACTED_CIPHERTEXT]"),
    # Generic secret key-value patterns
    (
        re.compile(r"(?i)(password|token|secret|api_key|authorization)\s*[=:]\s*['\"]?[^\s'\",}]+"),
        r"\1=[REDACTED]",
    ),
]


def redact_secrets(text: str) -> str:
    if not text:
        return text
    result = text
    for pattern, replacement in _REDACTION_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


class SecretRedactionFilter(logging.Filter):
    """Sanitizes log messages and formatted arguments before output."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            formatted = record.getMessage()
        except Exception:
            formatted = str(record.msg)
        record.msg = redact_secrets(formatted)
        record.args = ()
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_secrets(record.getMessage()),
        }
        if hasattr(record, "request_id"):
            payload["request_id"] = record.request_id
        if record.exc_info:
            payload["exception"] = redact_secrets(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


class RedactingConsoleFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        return redact_secrets(text)


def configure_logging(level: str = "INFO", fmt: str = "console") -> None:
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    root.handlers.clear()

    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(SecretRedactionFilter())
    if fmt == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(
            RedactingConsoleFormatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s")
        )
    root.addHandler(handler)

    # Silence noisy httpx/aiogram URL logs that might embed bot tokens
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
