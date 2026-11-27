import os
import sys
from alembic import command
from alembic.config import Config
from backend.core.config import get_settings
from backend.core.db import create_db_engine, normalize_db_url
from backend.models import Base

def reset_test_database():
    settings = get_settings()
    url = settings.DATABASE_URL_TEST
    if not url:
        print("[DocSage Test DB] DATABASE_URL_TEST not set. Falling back to SQLite memory test mode.")
        return

    print(f"[DocSage Test DB] Resetting test database on Neon test branch...")
    engine = create_db_engine(url=url, unpooled=True)
    
    # Drop all existing tables
    with engine.begin() as conn:
        print("[DocSage Test DB] Dropping all test tables...")
        Base.metadata.drop_all(conn)

    # Re-apply migrations cleanly
    print("[DocSage Test DB] Re-applying migrations cleanly...")
    alembic_cfg = Config("alembic.ini")
    command.upgrade(alembic_cfg, "head")
    print("[DocSage Test DB] Test database is fresh and ready!")


if __name__ == "__main__":
    reset_test_database()
