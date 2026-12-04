import io
import logging
import os
import sys
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Tuple
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from PIL import Image

from backend.core.config import get_settings
from backend.core.errors import (
    AppError,
    PayloadTooLargeError,
    UnsupportedMediaTypeError,
)

logger = logging.getLogger("docsage.storage")

# In-memory mock storage for testing and offline environments
_MOCK_STORAGE: dict[str, Tuple[bytes, str]] = {}


class StorageDeletionError(RuntimeError):
    """Raised when an object-storage prefix cannot be fully removed."""


def detect_image_type_from_magic_bytes(header: bytes) -> str:
    """
    Validates file format strictly by inspecting leading magic bytes.
    Does NOT trust file extension or the client-supplied Content-Type header.
    Rejects SVG and all non-(JPEG/PNG/WebP) formats with 415.
    """
    if len(header) < 12:
        raise UnsupportedMediaTypeError("Uploaded file is too small or corrupt.")

    # Reject XML / SVG immediately
    lowered = header[:200].lower()
    if b"<svg" in lowered or b"<?xml" in lowered or b"<!doctype svg" in lowered:
        raise UnsupportedMediaTypeError("SVG files are not permitted for security reasons.")

    # JPEG: starts with \xFF\xD8\xFF
    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"

    # PNG: starts with \x89PNG\r\n\x1a\n
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"

    # WebP: RIFF at byte 0-4 and WEBP at byte 8-12
    if header.startswith(b"RIFF") and header[8:12] == b"WEBP":
        return "image/webp"

    raise UnsupportedMediaTypeError(
        "Invalid image format. Only JPEG, PNG, and WebP images are permitted."
    )


def validate_document_upload(filename: str, content: bytes) -> None:
    """Validates document file contents against extension magic bytes and archive safety limits."""
    ext = Path(filename).suffix.lower()
    if not content:
        raise AppError(code="EMPTY_FILE", message="Uploaded file is empty.", status_code=400)

    if ext == ".pdf":
        if not content.lstrip().startswith(b"%PDF-"):
            raise UnsupportedMediaTypeError("Invalid PDF signature. File contents do not match .pdf format.")
        return

    if ext in (".docx", ".pptx"):
        if not content.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
            raise UnsupportedMediaTypeError(f"Invalid OOXML archive signature for {ext} file.")
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as zf:
                infos = zf.infolist()
                if len(infos) > 4096:
                    raise PayloadTooLargeError("Archive contains too many entries.")
                total_uncompressed = 0
                for info in infos:
                    if info.flag_bits & 0x1:
                        raise UnsupportedMediaTypeError("Password-protected or encrypted archives are not supported.")
                    entry_name = info.filename.replace("\\", "/")
                    if entry_name.startswith("/") or ".." in Path(entry_name).parts:
                        raise AppError(
                            code="INVALID_ARCHIVE",
                            message="Archive contains unsafe directory traversal entries.",
                            status_code=400,
                        )
                    total_uncompressed += max(0, int(info.file_size))
                    if total_uncompressed > 100 * 1024 * 1024:
                        raise PayloadTooLargeError("Archive uncompressed size exceeds security limit.")
                if total_uncompressed > 10 * 1024 * 1024 and total_uncompressed > max(len(content), 1) * 50:
                    raise PayloadTooLargeError("Archive compression ratio exceeds security limit.")
        except zipfile.BadZipFile:
            raise UnsupportedMediaTypeError(f"Corrupt or invalid archive for {ext} file.")
        return

    if ext in (".doc", ".ppt"):
        ole2_sig = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
        if not (content.startswith(ole2_sig) or (ext == ".doc" and content.lstrip().startswith(b"{\\rtf"))):
            raise UnsupportedMediaTypeError(f"Invalid binary signature for {ext} document.")
        return

    if ext in (".txt", ".md", ".csv"):
        if b"\x00" in content[:4096] or content.startswith((b"MZ", b"\x7fELF", b"\xfe\xed\xfa", b"\xcf\xfa\xed\xfe")):
            raise UnsupportedMediaTypeError("Binary or executable payload rejected for plain-text document.")
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            text = content.decode("latin-1")
        if text:
            non_printable = sum(1 for ch in text[:8192] if ord(ch) < 32 and ch not in ("\n", "\r", "\t"))
            if non_printable / min(len(text), 8192) > 0.10:
                raise UnsupportedMediaTypeError("Plain-text file contains excessive non-printable control characters.")
        return


def process_and_optimize_avatar(raw_bytes: bytes, max_size_bytes: int = 2 * 1024 * 1024) -> Tuple[bytes, str, int]:
    """
    1. Checks file size (max 2 MB -> 413)
    2. Validates magic bytes (JPEG/PNG/WebP only -> 415)
    3. Re-encodes to WebP at max 512x512
    4. Strips EXIF metadata
    5. Never touches local disk (all in-memory)
    """
    if len(raw_bytes) > max_size_bytes:
        raise PayloadTooLargeError(
            f"Avatar file exceeds the maximum allowed size of {max_size_bytes // (1024 * 1024)} MB."
        )

    # Magic bytes check
    detect_image_type_from_magic_bytes(raw_bytes[:32])

    try:
        # Open in Pillow from in-memory buffer
        img = Image.open(io.BytesIO(raw_bytes))
        img.load()  # Force decode into memory
    except Exception as e:
        raise UnsupportedMediaTypeError(f"Corrupt or invalid image data: {str(e)}")

    # Convert modes like P or CMYK to RGBA/RGB
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        converted = img.convert("RGBA")
    else:
        converted = img.convert("RGB")

    # Resize to max 512x512 while preserving aspect ratio
    max_dim = 512
    if converted.width > max_dim or converted.height > max_dim:
        converted.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)

    # Strip EXIF by pasting into fresh image object
    clean_image = Image.new(converted.mode, converted.size)
    clean_image.paste(converted)

    out_buffer = io.BytesIO()
    # Save as WebP
    clean_image.save(out_buffer, format="WEBP", quality=85, method=6)
    webp_bytes = out_buffer.getvalue()

    return webp_bytes, "image/webp", len(webp_bytes)


def is_test_environment() -> bool:
    settings = get_settings()
    return (
        settings.APP_ENV == "test"
        or os.getenv("APP_ENV") == "test"
        or "pytest" in sys.modules
        or bool(os.getenv("PYTEST_CURRENT_TEST"))
    )


def get_s3_client():
    if is_test_environment():
        return None

    settings = get_settings()
    access_key = settings.STORAGE_ACCESS_KEY_ID or os.getenv("AWS_ACCESS_KEY_ID")
    secret_key = settings.STORAGE_SECRET_ACCESS_KEY or os.getenv("AWS_SECRET_ACCESS_KEY")
    endpoint = settings.STORAGE_ENDPOINT_URL or os.getenv("AWS_ENDPOINT_URL_S3")
    region = settings.STORAGE_REGION or os.getenv("AWS_REGION") or "us-east-1"

    if not access_key or not secret_key:
        # Return None to signal in-memory fallback
        return None

    cfg = Config(
        signature_version="s3v4",
        s3={"addressing_style": "path"},
        retries={"max_attempts": 3, "mode": "standard"},
    )
    return boto3.client(
        "s3",
        region_name=region,
        endpoint_url=endpoint,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        config=cfg,
    )


def upload_object(key: str, data: bytes, content_type: str = "image/webp"):
    """Uploads object bytes directly to S3 / Neon Object Storage (or in-memory mock)."""
    settings = get_settings()
    bucket = settings.STORAGE_BUCKET or "uploads"
    client = get_s3_client()

    if client and bucket:
        try:
            client.put_object(
                Bucket=bucket,
                Key=key,
                Body=data,
                ContentType=content_type,
            )
            return
        except Exception as e:
            logger.error(f"S3 put_object failed for {key}: {e}")
            _MOCK_STORAGE[key] = (data, content_type)
    else:
        # In-memory mock storage (for local dev without S3 or for unit tests).
        # Never buffer raw uploaded RAG documents in production RAM when object storage is unconfigured.
        if not is_test_environment() and settings.APP_ENV == "production" and key.startswith("documents/"):
            logger.info("Skipping in-memory document mock storage in production without configured object storage.")
            return
        _MOCK_STORAGE[key] = (data, content_type)


def delete_object(key: Optional[str]):
    """Deletes object from storage."""
    if not key:
        return
    settings = get_settings()
    bucket = settings.STORAGE_BUCKET or "uploads"
    client = get_s3_client()

    if client and bucket:
        try:
            client.delete_object(Bucket=bucket, Key=key)
        except Exception as e:
            logger.warning(f"Failed to delete S3 object {key}: {e}")
    else:
        _MOCK_STORAGE.pop(key, None)


def get_object_bytes(key: str) -> Optional[Tuple[bytes, str]]:
    """Retrieves object bytes and content-type."""
    settings = get_settings()
    client = get_s3_client()

    if client and settings.STORAGE_BUCKET:
        try:
            resp = client.get_object(Bucket=settings.STORAGE_BUCKET, Key=key)
            return resp["Body"].read(), resp.get("ContentType", "image/webp")
        except Exception:
            return None
    else:
        return _MOCK_STORAGE.get(key)


def get_avatar_url(key: Optional[str]) -> Optional[str]:
    """
    Generates the avatar read URL.
    Never stores signed URLs in the database because they expire.
    """
    if not key:
        return None

    if is_test_environment():
        return f"/api/profile/avatar/view?key={key}"

    settings = get_settings()
    if settings.STORAGE_PUBLIC_URL_BASE:
        return f"{settings.STORAGE_PUBLIC_URL_BASE.rstrip('/')}/{key}"

    client = get_s3_client()
    if client and settings.STORAGE_BUCKET:
        try:
            # Generate short-lived presigned URL (1 hour)
            return client.generate_presigned_url(
                "get_object",
                Params={"Bucket": settings.STORAGE_BUCKET, "Key": key},
                ExpiresIn=3600,
            )
        except Exception as e:
            logger.warning(f"Error generating presigned URL for {key}: {e}")

    # Fallback to local streaming endpoint
    return f"/api/profile/avatar/view?key={key}"


def delete_objects_by_prefix(prefix: str):
    """Deletes every stored object under a user-owned prefix."""
    if not prefix or prefix.startswith("/") or not prefix.endswith("/") or ".." in prefix.split("/"):
        raise ValueError("A safe object-storage prefix is required.")

    client = get_s3_client()
    settings = get_settings()
    bucket = settings.STORAGE_BUCKET or "uploads"

    if not client:
        for key in list(_MOCK_STORAGE):
            if key.startswith(prefix):
                _MOCK_STORAGE.pop(key, None)
        return

    try:
        paginator = client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
            contents = page.get("Contents") or []
            for offset in range(0, len(contents), 1000):
                objects = [{"Key": item["Key"]} for item in contents[offset:offset + 1000]]
                if not objects:
                    continue
                result = client.delete_objects(
                    Bucket=bucket,
                    Delete={"Objects": objects, "Quiet": True},
                )
                if result.get("Errors"):
                    raise StorageDeletionError("Object storage reported incomplete deletion.")
    except Exception as exc:
        if isinstance(exc, StorageDeletionError):
            raise
        raise StorageDeletionError("Could not remove stored profile files.") from exc

    for key in list(_MOCK_STORAGE):
        if key.startswith(prefix):
            _MOCK_STORAGE.pop(key, None)
