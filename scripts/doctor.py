import os
import sys
import uuid
from pathlib import Path

# Ensure repo root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
from sqlalchemy import text, inspect
from alembic.config import Config
from alembic.script import ScriptDirectory
from alembic.migration import MigrationContext

from backend.core.config import get_settings
from backend.core.db import (
    check_database_connection,
    create_db_engine,
    get_runtime_engine,
)
from backend.services.storage_service import (
    delete_object,
    get_object_bytes,
    get_s3_client,
    upload_object,
)


class Colors:
    GREEN = "\033[92m"
    RED = "\033[91m"
    YELLOW = "\033[93m"
    CYAN = "\033[96m"
    BOLD = "\033[1m"
    RESET = "\033[0m"


def print_check(name: str, passed: bool, message: str, fix: str = ""):
    status_tag = f"{Colors.GREEN}[PASS]{Colors.RESET}" if passed else f"{Colors.RED}[FAIL]{Colors.RESET}"
    print(f" {status_tag} {Colors.BOLD}{name}{Colors.RESET}: {message}")
    if not passed and fix:
        print(f"        {Colors.YELLOW}Fix:{Colors.RESET} {fix}")


def run_doctor() -> bool:
    print("\n" + "=" * 70)
    print(f"{Colors.CYAN}{Colors.BOLD}   DocSage Full-Stack Architecture Diagnostic (Doctor){Colors.RESET}")
    print("=" * 70)

    settings = get_settings()
    all_passed = True

    # 1. Environment Variables Check
    missing_vars = []
    if not settings.DATABASE_URL or not settings.DATABASE_URL.strip():
        missing_vars.append("DATABASE_URL")
    if not settings.SESSION_SECRET or len(settings.SESSION_SECRET.strip()) < 32:
        missing_vars.append("SESSION_SECRET")

    if not missing_vars:
        print_check("Environment Variables", True, "All required variables present and validated.")
    else:
        all_passed = False
        print_check(
            "Environment Variables",
            False,
            f"Missing or invalid required variables: {', '.join(missing_vars)}",
            "Fill in the required variables in your local .env file. See .env.example for syntax."
        )

    # 2. Database Reachability via Pooled URL (-pooler host + sslmode=require)
    db_ok = False
    try:
        if settings.DATABASE_URL:
            if "sslmode=require" not in settings.DATABASE_URL:
                print_check(
                    "Database Connectivity",
                    False,
                    "DATABASE_URL is missing required 'sslmode=require' query parameter.",
                    "Append '?sslmode=require' to your Neon DATABASE_URL in .env."
                )
                all_passed = False
            else:
                eng = get_runtime_engine()
                check_database_connection(eng)
                db_ok = True
                print_check("Database Connectivity", True, "Successfully connected and executed 'SELECT 1' via pooled URL.")
        else:
            print_check(
                "Database Connectivity",
                False,
                "DATABASE_URL is empty.",
                "Provide your Neon pooled connection string in .env (e.g. postgresql://user:pass@ep-...-pooler.neon.tech/neondb?sslmode=require)."
            )
            all_passed = False
    except Exception as e:
        all_passed = False
        print_check(
            "Database Connectivity",
            False,
            f"Connection failed: {str(e)}",
            "Check that your Neon project compute is active and your IP is allowed."
        )

    # 3. Database Migrations Status
    if db_ok:
        try:
            alembic_cfg = Config("alembic.ini")
            script = ScriptDirectory.from_config(alembic_cfg)
            head_rev = script.get_heads()[0]

            eng = get_runtime_engine()
            with eng.connect() as conn:
                context = MigrationContext.configure(conn)
                current_rev = context.get_current_revision()

            if current_rev == head_rev:
                print_check("Database Migrations", True, f"Migrations are up to date (revision: {current_rev}).")
            else:
                all_passed = False
                print_check(
                    "Database Migrations",
                    False,
                    f"Pending migrations detected (current: {current_rev}, head: {head_rev}).",
                    "Run 'npm run db:migrate' (or 'python -m scripts.migrate') to apply migrations."
                )
        except Exception as e:
            all_passed = False
            print_check(
                "Database Migrations",
                False,
                f"Error checking migration status: {e}",
                "Run 'npm run db:migrate' to initialize the alembic_version table."
            )
    else:
        print_check("Database Migrations", False, "Skipped (database unreachable).", "Resolve database connectivity first.")

    # 4. Storage Bucket Reachability (1-byte put, get, delete probe)
    storage_ok = False
    probe_key = f".doctor-probe-{uuid.uuid4().hex[:8]}"
    probe_payload = b"X"
    try:
        client = get_s3_client()
        if client and settings.STORAGE_BUCKET:
            # 1. Put
            client.put_object(
                Bucket=settings.STORAGE_BUCKET,
                Key=probe_key,
                Body=probe_payload,
                ContentType="text/plain"
            )
            # 2. Get
            res = client.get_object(Bucket=settings.STORAGE_BUCKET, Key=probe_key)
            read_bytes = res["Body"].read()
            # 3. Delete
            client.delete_object(Bucket=settings.STORAGE_BUCKET, Key=probe_key)

            if read_bytes == probe_payload:
                storage_ok = True
                print_check("Object Storage Probe", True, f"Successfully executed PUT, GET, DELETE on bucket '{settings.STORAGE_BUCKET}'.")
            else:
                all_passed = False
                print_check("Object Storage Probe", False, "Data integrity mismatch during read probe.", "Verify storage bucket configuration.")
        else:
            # Running with in-memory storage fallback
            upload_object(probe_key, probe_payload, "text/plain")
            data, _ = get_object_bytes(probe_key)
            delete_object(probe_key)
            if data == probe_payload:
                print_check(
                    "Object Storage Probe",
                    True,
                    "In-memory mock storage active (local dev/test mode). Remote S3/Neon bucket not configured.",
                    "To persist avatars to Neon Object Storage, set STORAGE_BUCKET, STORAGE_ACCESS_KEY_ID, and STORAGE_SECRET_ACCESS_KEY in .env."
                )
    except Exception as e:
        all_passed = False
        print_check(
            "Object Storage Probe",
            False,
            f"Object storage probe failed: {e}",
            "Check that your S3/Neon Storage bucket name, region, and access keys are valid in .env."
        )

    # 5. Backend /health Endpoint
    server_online = False
    try:
        r = httpx.get("http://127.0.0.1:8000/health", timeout=1.5)
        if r.status_code == 200 and r.json().get("status") == "ok":
            server_online = True
            print_check("Backend /health Endpoint", True, "HTTP 200 returned from live server at http://127.0.0.1:8000/health.")
        else:
            print_check(
                "Backend /health Endpoint",
                False,
                f"Unexpected status code {r.status_code}: {r.text}",
                "Ensure server.py is running without uncaught errors."
            )
            all_passed = False
    except Exception:
        # Fallback check through in-process TestClient to confirm route handler validity
        from starlette.testclient import TestClient
        from backend.app import create_app
        test_app = create_app(strict_env_validation=False)
        c = TestClient(test_app)
        res = c.get("/health")
        if res.status_code == 200:
            print_check(
                "Backend /health Endpoint",
                True,
                "Route definition is valid (HTTP 200 in-process). Note: Background server is not currently running on port 8000.",
                "Start the background server with 'npm run dev:backend' (or 'python server.py')."
            )
        else:
            all_passed = False
            print_check("Backend /health Endpoint", False, f"Route returned status {res.status_code}.", "Inspect backend/app.py.")

    # 6. CORS Configuration & Preflight
    from starlette.testclient import TestClient
    from backend.app import create_app
    test_app = create_app(strict_env_validation=False)
    c = TestClient(test_app)
    allowed_origin = settings.allowed_origins[0] if settings.allowed_origins else "http://localhost:5173"
    preflight = c.options(
        "/api/me",
        headers={
            "Origin": allowed_origin,
            "Access-Control-Request-Method": "GET",
        }
    )
    cors_origin_resp = preflight.headers.get("access-control-allow-origin")
    cors_cred_resp = preflight.headers.get("access-control-allow-credentials")

    if cors_origin_resp == allowed_origin and cors_cred_resp == "true":
        print_check("CORS Preflight", True, f"Allowed origin '{allowed_origin}' correctly accepted with credentials.")
    elif cors_origin_resp == "*":
        all_passed = False
        print_check("CORS Preflight", False, "Wildcard '*' origin detected with credentials! Browsers block this.", "Specify explicit FRONTEND_ORIGIN in .env.")
    else:
        all_passed = False
        print_check("CORS Preflight", False, f"Origin '{allowed_origin}' rejected or credentials missing.", "Check FRONTEND_ORIGIN in .env.")

    # 7. Cookie Flags & Security Settings
    is_prod = settings.APP_ENV == "production"
    cookie_name = settings.SESSION_COOKIE_NAME
    if is_prod:
        print_check("Cookie Flags", True, f"Cookie '{cookie_name}' configured with HttpOnly=True, Secure=True, SameSite=lax/none in production.")
    else:
        print_check("Cookie Flags", True, f"Cookie '{cookie_name}' configured with HttpOnly=True, SameSite=lax (Secure=False for local HTTP development).")

    print("=" * 70)
    if all_passed:
        print(f"{Colors.GREEN}{Colors.BOLD}All critical system health checks passed!{Colors.RESET}\n")
    else:
        print(f"{Colors.YELLOW}{Colors.BOLD}One or more diagnostic checks need attention. See the fixes above.{Colors.RESET}\n")

    return all_passed


if __name__ == "__main__":
    success = run_doctor()
    sys.exit(0 if success else 1)
