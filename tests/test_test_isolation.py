"""Regression (audit 2026-12-02, TQ-01): the test suite must never use the developer's real database."""
import os


def test_suite_database_is_local_even_when_dotenv_has_a_real_url():
    from backend.core.config import get_settings
    url = get_settings().DATABASE_URL
    assert url.startswith("sqlite"), url
    assert "neon.tech" not in url and "postgres" not in url


def test_runtime_engine_used_by_server_app_is_local():
    from backend.core.db import get_runtime_engine
    assert str(get_runtime_engine().url).startswith("sqlite")
