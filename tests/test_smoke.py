"""Phase 0 smoke tests.

These prove the skeleton holds together: settings load, secrets stay hidden,
logs are structured and redacted, and both entrypoints import. The real test
suite (dedupe, matching, digest logic, impact formulas) arrives in Phase 10.
"""

from __future__ import annotations

import json
import logging

import pytest

from app.config import Settings
from app.logging import JsonFormatter, _Redactor


def test_defaults_are_safe_for_development() -> None:
    settings = Settings(_env_file=None)
    assert settings.environment == "development"
    # Nothing emails a real person unless you ask for it.
    assert settings.email_provider == "console"
    assert settings.timezone == "Asia/Karachi"
    assert settings.respect_robots_txt is True


def test_secrets_are_not_printable() -> None:
    settings = Settings(_env_file=None, secret_key="super-secret-value")
    assert "super-secret-value" not in repr(settings)
    assert "super-secret-value" not in str(settings.secret_key)
    assert settings.secret_key.get_secret_value() == "super-secret-value"


def test_bare_postgres_url_is_pointed_at_psycopg3() -> None:
    settings = Settings(_env_file=None, database_url="postgresql://u:p@db:5432/x")
    assert settings.database_url.startswith("postgresql+psycopg://")


def test_production_refuses_to_start_without_secrets() -> None:
    with pytest.raises(ValueError) as err:
        Settings(_env_file=None, environment="production", email_provider="resend")
    message = str(err.value)
    assert "SECRET_KEY" in message and "GROQ_API_KEY" in message


def test_unknown_timezone_is_rejected() -> None:
    with pytest.raises(ValueError):
        Settings(_env_file=None, timezone="Asia/Karrachi")


def test_log_lines_are_json_with_our_extra_fields() -> None:
    record = logging.LogRecord(
        name="collector", level=logging.INFO, pathname=__file__, lineno=1,
        msg="fetched source", args=(), exc_info=None,
    )
    record.source = "brecorder"
    record.items = 12

    payload = json.loads(JsonFormatter().format(record))
    assert payload["component"] == "collector"
    assert payload["message"] == "fetched source"
    assert payload["source"] == "brecorder"
    assert payload["items"] == 12
    assert payload["level"] == "INFO"


def test_a_leaked_secret_is_redacted_from_the_log() -> None:
    record = logging.LogRecord(
        name="groq", level=logging.ERROR, pathname=__file__, lineno=1,
        msg="auth failed for key gsk_abcdefghijklmnop", args=(), exc_info=None,
    )
    _Redactor(["gsk_abcdefghijklmnop"]).filter(record)
    assert "gsk_abcdefghijklmnop" not in record.getMessage()
    assert "[REDACTED]" in record.getMessage()


def test_entrypoints_import() -> None:
    from app.main import app
    from app.worker import build_scheduler

    assert app.title == "MarketGrind"
    jobs = {job.id for job in build_scheduler().get_jobs()}
    assert {"heartbeat", "collect"} <= jobs
