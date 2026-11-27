import os
import sys
from alembic import command
from alembic.config import Config
from backend.core.config import get_settings

def run_migrations(target_revision: str = "head"):
    settings = get_settings()
    url = settings.DATABASE_URL_UNPOOLED or settings.DATABASE_URL
    if not url:
        print("ERROR: Cannot run migrations: neither DATABASE_URL_UNPOOLED nor DATABASE_URL is set.")
        sys.exit(1)

    print(f"[Mondroid DB] Running migrations against target: {target_revision}...")
    alembic_cfg = Config("alembic.ini")
    command.upgrade(alembic_cfg, target_revision)
    print("[Mondroid DB] Migrations successfully applied!")


if __name__ == "__main__":
    rev = sys.argv[1] if len(sys.argv) > 1 else "head"
    run_migrations(rev)
