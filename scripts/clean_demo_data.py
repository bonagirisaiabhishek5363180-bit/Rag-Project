import os
from dotenv import load_dotenv
import boto3
from botocore.config import Config
from backend.core.db import get_runtime_engine
from sqlalchemy import text

load_dotenv(override=True)

print("=== Cleaning Demo & Test Data ===")

# 1. Clean Database
try:
    eng = get_runtime_engine()
    with eng.begin() as conn:
        r1 = conn.execute(text("DELETE FROM profiles WHERE user_id IN (SELECT id FROM users WHERE email LIKE '%example.com' OR email LIKE 'user_%')"))
        r2 = conn.execute(text("DELETE FROM users WHERE email LIKE '%example.com' OR email LIKE 'user_%'"))
        print(f"✓ Cleaned public users: {r2.rowcount} users, {r1.rowcount} profiles removed.")

        r3 = conn.execute(text('DELETE FROM neon_auth.session WHERE "userId" IN (SELECT id FROM neon_auth.user WHERE email LIKE \'neontest_%\' OR email LIKE \'%example.com\')'))
        r4 = conn.execute(text('DELETE FROM neon_auth.account WHERE "userId" IN (SELECT id FROM neon_auth.user WHERE email LIKE \'neontest_%\' OR email LIKE \'%example.com\')'))
        r5 = conn.execute(text("DELETE FROM neon_auth.user WHERE email LIKE 'neontest_%' OR email LIKE '%example.com'"))
        print(f"✓ Cleaned neon_auth: {r5.rowcount} users, {r4.rowcount} accounts, {r3.rowcount} sessions removed.")
except Exception as e:
    print(f"Database clean note: {e}")

# 2. Clean Neon Object Storage Bucket
try:
    s3 = boto3.client(
        "s3",
        region_name=os.getenv("AWS_REGION", "us-east-1"),
        endpoint_url=os.getenv("AWS_ENDPOINT_URL_S3"),
        aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
        aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"})
    )
    bucket = os.getenv("STORAGE_BUCKET", "uploads")
    res = s3.list_objects_v2(Bucket=bucket)
    objects = res.get("Contents", [])
    deleted_count = 0
    for obj in objects:
        key = obj["Key"]
        if (
            key.startswith("hello_neon_")
            or key.startswith("test_")
            or key.startswith(".doctor-probe")
            or key.startswith("avatars/")
        ):
            s3.delete_object(Bucket=bucket, Key=key)
            deleted_count += 1
    print(f"✓ Cleaned {deleted_count} demo/test objects from storage bucket '{bucket}'.")
except Exception as e:
    print(f"Storage clean note: {e}")

print("=== Demo Data Cleanup Complete ===")
