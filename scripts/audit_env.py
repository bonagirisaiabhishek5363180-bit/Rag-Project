import os
from dotenv import load_dotenv

load_dotenv(override=True)

with open(".env", "r", encoding="utf-8") as f:
    raw_lines = f.readlines()

print("======================================================================")
print("                    .env Environment Audit                            ")
print("======================================================================")
print(f"Total lines in .env: {len(raw_lines)}")

checks = []

def record(name, ok, note=""):
    checks.append((name, ok, note))

# 1. App & Security
app_env = os.getenv("APP_ENV")
record("APP_ENV", app_env in ("development", "production", "test"), f"Value: {app_env}")
session_secret = os.getenv("SESSION_SECRET", "")
record("SESSION_SECRET", len(session_secret) >= 32, f"Length: {len(session_secret)} chars (min 32 required)")
record("FRONTEND_ORIGIN", bool(os.getenv("FRONTEND_ORIGIN")), f"Origin: {os.getenv('FRONTEND_ORIGIN')}")
record("PORT", bool(os.getenv("PORT")), f"Port: {os.getenv('PORT')}")
record("HOST", bool(os.getenv("HOST")), f"Host: {os.getenv('HOST')}")

# 2. Database
db_url = os.getenv("DATABASE_URL", "")
db_ssl = "sslmode=require" in db_url
record("DATABASE_URL", bool(db_url and db_ssl), "Configured with sslmode=require" if db_ssl else "Missing or missing sslmode=require")

db_unpooled = os.getenv("DATABASE_URL_UNPOOLED", "")
db_unpooled_ssl = "sslmode=require" in db_unpooled
record("DATABASE_URL_UNPOOLED", bool(db_unpooled and db_unpooled_ssl), "Configured with sslmode=require" if db_unpooled_ssl else "Missing or missing sslmode=require")

# 3. Storage
aws_endpoint = os.getenv("AWS_ENDPOINT_URL_S3", "")
record("AWS_ENDPOINT_URL_S3", bool(aws_endpoint), f"Neon S3 endpoint: {'Present' if aws_endpoint else 'Missing'}")
record("AWS_ACCESS_KEY_ID", bool(os.getenv("AWS_ACCESS_KEY_ID")), f"Token configured (length: {len(os.getenv('AWS_ACCESS_KEY_ID', ''))})")
record("AWS_SECRET_ACCESS_KEY", bool(os.getenv("AWS_SECRET_ACCESS_KEY")), f"Secret key configured (length: {len(os.getenv('AWS_SECRET_ACCESS_KEY', ''))})")
record("STORAGE_BUCKET", bool(os.getenv("STORAGE_BUCKET")), f"Bucket: {os.getenv('STORAGE_BUCKET')}")

# 4. Neon Auth
auth_base = os.getenv("NEON_AUTH_BASE_URL", "")
record("NEON_AUTH_BASE_URL", bool(auth_base and auth_base.startswith("https://")), f"Auth base URL: {'Present' if auth_base else 'Missing'}")
jwks = os.getenv("NEON_AUTH_JWKS_URL", "")
record("NEON_AUTH_JWKS_URL", bool(jwks and jwks.startswith("https://")), f"JWKS endpoint: {'Present' if jwks else 'Missing'}")
vite_auth = os.getenv("VITE_NEON_AUTH_URL", "")
record("VITE_NEON_AUTH_URL", bool(vite_auth and vite_auth.startswith("https://")), f"Vite Auth URL: {'Present' if vite_auth else 'Missing'}")

# 5. Model APIs
gemini_key = os.getenv("GEMINI_API_KEY", "")
record("GEMINI_API_KEY", bool(gemini_key and gemini_key != "your_gemini_api_key_here"), f"Configured (length: {len(gemini_key)})")
gemini_key_2 = os.getenv("GEMINI_API_KEY_2", "")
record("GEMINI_API_KEY_2", bool(gemini_key_2 and gemini_key_2 != "your_secondary_gemini_api_key_here"), f"Configured (length: {len(gemini_key_2)})")
groq_key = os.getenv("GROQ_API_KEY", "")
record("GROQ_API_KEY", bool(groq_key and groq_key != "your_groq_api_key_here"), f"Configured (length: {len(groq_key)})")

# 6. RAG Parameters
record("GENERATOR", bool(os.getenv("GENERATOR")), f"Value: {os.getenv('GENERATOR')}")
record("GEMINI_GEN_MODEL", bool(os.getenv("GEMINI_GEN_MODEL")), f"Value: {os.getenv('GEMINI_GEN_MODEL')}")
record("USE_STAIR", bool(os.getenv("USE_STAIR")), f"Value: {os.getenv('USE_STAIR')}")
record("ROUTE_MARGIN", bool(os.getenv("ROUTE_MARGIN")), f"Value: {os.getenv('ROUTE_MARGIN')}")
record("ABSTAIN_MIN_SCORE", bool(os.getenv("ABSTAIN_MIN_SCORE")), f"Value: {os.getenv('ABSTAIN_MIN_SCORE')}")

all_ok = True
for name, ok, note in checks:
    if not ok:
        all_ok = False
    status = "[PASS]" if ok else "[WARN/FAIL]"
    print(f" {status:12} {name:25} {note}")

print("======================================================================")
if all_ok:
    print(" Result: All audited configuration parameters look HEALTHY and VALID.")
else:
    print(" Result: Some parameters require attention (see WARN/FAIL above).")
print("======================================================================")
