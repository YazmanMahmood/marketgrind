"""Logging setup.

Two things matter here:

1. In production every log line is one JSON object. Phase 9 adds an admin log
   viewer that filters by component and level; that is only possible if the
   fields are structured from the start rather than glued into a sentence.
2. Secrets are redacted on the way out. SecretStr already stops the obvious
   mistakes, but a key pasted into an error message from a third-party library
   would not be caught by that, so the formatter scrubs known secret values
   from every record as a last line of defence.

Use it like this:

    from app.logging import get_logger
    log = get_logger("collector")
    log.info("fetched source", extra={"source": "brecorder", "items": 12})

Anything passed in `extra` ends up as a top-level field in the JSON object.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import sys
from typing import Any

from app.config import get_settings

# Attributes the stdlib puts on every LogRecord. Anything *not* in this set was
# put there by us via `extra=`, and belongs in the structured output.
_STANDARD_RECORD_FIELDS = frozenset(
    {
        "args", "asctime", "created", "exc_info", "exc_text", "filename",
        "funcName", "levelname", "levelno", "lineno", "module", "msecs",
        "message", "msg", "name", "pathname", "process", "processName",
        "relativeCreated", "stack_info", "thread", "threadName", "taskName",
    }
)


class _Redactor(logging.Filter):
    """Replace any literal secret value with [REDACTED] before it is written."""

    def __init__(self, secrets: list[str]) -> None:
        super().__init__()
        # Longest first, so a key that contains another key is masked whole.
        self._secrets = sorted(secrets, key=len, reverse=True)

    def scrub(self, text: str) -> str:
        for secret in self._secrets:
            if secret in text:
                text = text.replace(secret, "[REDACTED]")
        return text

    def filter(self, record: logging.LogRecord) -> bool:
        if not self._secrets:
            return True
        if isinstance(record.msg, str):
            record.msg = self.scrub(record.msg)
        if record.args:
            record.args = tuple(
                self.scrub(a) if isinstance(a, str) else a
                for a in (record.args if isinstance(record.args, tuple) else (record.args,))
            )
        for key, value in list(record.__dict__.items()):
            if key not in _STANDARD_RECORD_FIELDS and isinstance(value, str):
                record.__dict__[key] = self.scrub(value)
        return True


class JsonFormatter(logging.Formatter):
    """One JSON object per line."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": dt.datetime.fromtimestamp(record.created, dt.UTC).isoformat(),
            "level": record.levelname,
            "component": record.name,
            "message": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key not in _STANDARD_RECORD_FIELDS:
                payload[key] = value
        if record.exc_info:
            payload["error"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str, ensure_ascii=False)


class TextFormatter(logging.Formatter):
    """Readable lines for local development."""

    def format(self, record: logging.LogRecord) -> str:
        stamp = dt.datetime.fromtimestamp(record.created).strftime("%H:%M:%S")
        line = f"{stamp} {record.levelname:<7} {record.name:<14} {record.getMessage()}"
        fields = {
            key: value
            for key, value in record.__dict__.items()
            if key not in _STANDARD_RECORD_FIELDS
        }
        if fields:
            line += "  " + " ".join(f"{k}={v}" for k, v in fields.items())
        if record.exc_info:
            line += "\n" + self.formatException(record.exc_info)
        return line


def configure_logging() -> None:
    """Install our handler on the root logger. Call once, at process start."""
    settings = get_settings()

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter() if settings.log_format == "json" else TextFormatter())
    handler.addFilter(_Redactor(settings.secret_values()))

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(settings.log_level)

    # These libraries log every request or statement at INFO, which would bury
    # our own lines. We want their warnings, not their chatter.
    for noisy in ("httpx", "httpcore", "urllib3", "sqlalchemy.engine", "apscheduler"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def get_logger(component: str) -> logging.Logger:
    """A logger named after the part of the system using it.

    The name becomes the "component" field, which is what the admin log viewer
    filters on, so keep them short and stable: "collector", "groq", "worker".
    """
    return logging.getLogger(component)
