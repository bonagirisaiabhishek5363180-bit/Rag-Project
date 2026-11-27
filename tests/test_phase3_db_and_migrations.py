import pytest
from sqlalchemy import create_engine, text, inspect
from sqlalchemy.exc import OperationalError
from alembic import command
from alembic.config import Config
from backend.core.db import (
    check_database_connection,
    execute_with_cold_start_retry,
    normalize_db_url,
)
from backend.models import Base


def test_migrations_apply_cleanly_and_idempotently(tmp_path):
    # Use a temporary SQLite database to test migration execution & idempotency
    db_file = tmp_path / "test_migration.db"
    db_url = f"sqlite:///{db_file}"

    alembic_cfg = Config("alembic.ini")
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    # 1. First run: apply on empty database
    command.upgrade(alembic_cfg, "head")

    # Verify tables created
    engine = create_engine(db_url)
    inspector = inspect(engine)
    table_names = inspector.get_table_names()
    assert "users" in table_names
    assert "sessions" in table_names
    assert "password_reset_tokens" in table_names
    assert "profiles" in table_names

    # Verify profile columns (avatar_key, no image bytes)
    profile_cols = {c["name"]: c for c in inspector.get_columns("profiles")}
    assert "user_id" in profile_cols
    assert "avatar_key" in profile_cols
    assert "avatar_content_type" in profile_cols
    assert "avatar_size_bytes" in profile_cols
    assert "avatar_updated_at" in profile_cols
    assert "image_bytes" not in profile_cols
    assert "avatar_data" not in profile_cols

    # 2. Second run: re-running migrations must be a clean no-op (idempotent)
    command.upgrade(alembic_cfg, "head")
    table_names_re = inspect(engine).get_table_names()
    assert "profiles" in table_names_re


def test_select_1_works():
    engine = create_engine("sqlite:///:memory:")
    res = check_database_connection(engine)
    assert res is True


def test_cold_start_retry_recovers_from_temporary_disconnect():
    attempts = 0

    def flaky_query():
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise OperationalError("connection timeout: serverless compute is warming up", None, None)
        return "SUCCESS"

    result = execute_with_cold_start_retry(flaky_query, max_retries=3, initial_delay=0.01)
    assert result == "SUCCESS"
    assert attempts == 3


def test_cold_start_retry_raises_when_retries_exhausted():
    attempts = 0

    def permanently_broken():
        nonlocal attempts
        attempts += 1
        raise OperationalError("connection refused: could not connect to server", None, None)

    with pytest.raises(OperationalError):
        execute_with_cold_start_retry(permanently_broken, max_retries=3, initial_delay=0.01)

    assert attempts == 3
