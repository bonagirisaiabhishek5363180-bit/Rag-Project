from backend.core.db import get_runtime_engine
from sqlalchemy import text

engine = get_runtime_engine()
with engine.connect() as conn:
    tables = conn.execute(text("""
        SELECT table_name 
        FROM information_schema.tables 
        WHERE table_schema = 'neon_auth'
        ORDER BY table_name
    """)).all()
    print("Neon Auth Schema Tables in Postgres:")
    for t in tables:
        t_name = t[0]
        cnt = conn.execute(text(f'SELECT count(*) FROM neon_auth."{t_name}"')).scalar()
        print(f"  neon_auth.{t_name}: {cnt} rows")

    users = conn.execute(text('SELECT id, name, email, "emailVerified", "createdAt" FROM neon_auth."user" ORDER BY "createdAt" DESC LIMIT 5')).mappings().all()
    print("\nUsers inside neon_auth.user:")
    for u in users:
        print(" ", dict(u))
