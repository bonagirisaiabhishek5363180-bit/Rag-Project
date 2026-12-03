import logging
import uuid
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, File, Response, UploadFile, status
from fastapi.responses import Response as StarletteResponse
from sqlalchemy.orm import Session as DBSession

from backend.core.config import get_settings
from backend.core.db import get_db
from backend.core.security import clear_session_cookie
from backend.core.errors import AppError, NotFoundError, PayloadTooLargeError
from backend.models import User
from backend.routes.auth import get_current_user, get_optional_user
from backend.schemas.profile import DeleteProfileRequest, ProfileUpdateRequest
from backend.services.auth_service import ensure_profile
from backend.services.profile_data_service import delete_profile_account
from backend.services.storage_service import (
    delete_object,
    get_avatar_url,
    get_object_bytes,
    process_and_optimize_avatar,
    upload_object,
)

logger = logging.getLogger("docsage.profile")

router = APIRouter(prefix="/api/profile", tags=["Profile"])


@router.delete("", status_code=status.HTTP_200_OK)
def remove_profile(
    payload: DeleteProfileRequest,
    response: Response,
    user: User = Depends(get_current_user),
    db: DBSession = Depends(get_db),
):
    """Permanently deletes the authenticated user's DocSage account and stored data."""
    delete_profile_account(db, user)
    clear_session_cookie(response)
    return {"status": "ok", "message": "Your DocSage account and data have been deleted."}


def serialize_profile(profile, user_email: str) -> dict:
    return {
        "user_id": profile.user_id,
        "email": user_email,
        "display_name": profile.display_name,
        "bio": profile.bio,
        "avatar_url": get_avatar_url(profile.avatar_key) if profile.avatar_key else None,
        "avatar_content_type": profile.avatar_content_type,
        "avatar_size_bytes": profile.avatar_size_bytes,
        "avatar_updated_at": profile.avatar_updated_at.isoformat() if profile.avatar_updated_at else None,
        "created_at": profile.created_at.isoformat() if profile.created_at else None,
        "updated_at": profile.updated_at.isoformat() if profile.updated_at else None,
    }


@router.get("", status_code=status.HTTP_200_OK)
def get_profile(user: User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    """Fetches profile for current user (user ID strictly derived from session; prevents IDOR)."""
    prof = ensure_profile(db, user)
    return {"profile": serialize_profile(prof, user.email)}


@router.patch("", status_code=status.HTTP_200_OK)
def update_profile(
    payload: ProfileUpdateRequest,
    user: User = Depends(get_current_user),
    db: DBSession = Depends(get_db),
):
    """Updates text fields (display_name, bio)."""
    prof = ensure_profile(db, user)

    if payload.display_name is not None:
        prof.display_name = payload.display_name
    if payload.bio is not None:
        prof.bio = payload.bio

    prof.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(prof)

    return {"profile": serialize_profile(prof, user.email)}


@router.put("/avatar", status_code=status.HTTP_200_OK)
async def upload_avatar(
    avatar: UploadFile = File(..., description="Multipart image file with field name 'avatar'"),
    user: User = Depends(get_current_user),
    db: DBSession = Depends(get_db),
):
    """
    Uploads and processes avatar:
    1. Reads in-memory bytes (never writes to local disk)
    2. Validates magic bytes (JPEG/PNG/WebP only -> 415, SVG -> 415)
    3. Enforces 2 MB limit -> 413
    4. Re-encodes to WebP at max 512x512 with stripped EXIF
    5. Order: upload new object -> DB transaction -> delete old object.
       On DB error: delete new object and keep old avatar intact.
    """
    settings = get_settings()
    
    # Read with hard streaming size limit to prevent chunked DoS (DOCSAGE-006)
    raw_bytes = b""
    while True:
        chunk = await avatar.read(65536)
        if not chunk:
            break
        raw_bytes += chunk
        if len(raw_bytes) > settings.MAX_AVATAR_SIZE_BYTES:
            raise PayloadTooLargeError(
                f"Avatar file exceeds the maximum allowed size of {settings.MAX_AVATAR_SIZE_BYTES // (1024 * 1024)} MB."
            )

    # Process and validate
    webp_bytes, content_type, size_bytes = process_and_optimize_avatar(
        raw_bytes,
        max_size_bytes=settings.MAX_AVATAR_SIZE_BYTES
    )

    prof = ensure_profile(db, user)
    old_key = prof.avatar_key
    new_key = f"avatars/{user.id}/{uuid.uuid4()}.webp"

    # 1. Upload new object to storage with safe fallback
    try:
        upload_object(key=new_key, data=webp_bytes, content_type=content_type)
    except Exception as storage_err:
        logger.error(f"Failed to upload avatar to storage: {storage_err}")
        raise AppError(code="STORAGE_ERROR", message="Failed to store avatar image. Please try again.", status_code=500)

    # 2. Update DB row in transaction
    try:
        now = datetime.now(timezone.utc)
        prof.avatar_key = new_key
        prof.avatar_content_type = content_type
        prof.avatar_size_bytes = size_bytes
        prof.avatar_updated_at = now
        prof.updated_at = now
        db.commit()
        db.refresh(prof)
    except Exception as db_err:
        # Roll back DB and clean up the newly uploaded object
        db.rollback()
        delete_object(new_key)
        raise AppError(code="DB_UPDATE_FAILED", message=f"Failed to update avatar in database: {db_err}", status_code=500)

    # 3. Clean up the old avatar object if it existed
    if old_key and old_key != new_key:
        delete_object(old_key)

    return {
        "status": "ok",
        "message": "Avatar uploaded and updated successfully.",
        "profile": serialize_profile(prof, user.email),
    }


@router.delete("/avatar", status_code=status.HTTP_200_OK)
def remove_avatar(user: User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    """Deletes avatar object from storage and resets DB profile avatar columns to NULL."""
    prof = ensure_profile(db, user)
    old_key = prof.avatar_key

    if old_key:
        delete_object(old_key)
        prof.avatar_key = None
        prof.avatar_content_type = None
        prof.avatar_size_bytes = None
        prof.avatar_updated_at = None
        prof.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(prof)

    return {
        "status": "ok",
        "message": "Avatar removed successfully.",
        "profile": serialize_profile(prof, user.email),
    }


@router.get("/avatar/view", include_in_schema=False)
def view_avatar(key: str, user: Optional[User] = Depends(get_optional_user)):
    """Owner-restricted streaming fallback for viewing uploaded avatar objects."""
    clean_key = key.replace("\\", "/").strip().lstrip("/")
    if ".." in clean_key or not clean_key.startswith("avatars/"):
        raise AppError(code="FORBIDDEN", message="Access denied to requested resource.", status_code=403)
    if not user or not clean_key.startswith(f"avatars/{user.id}/"):
        raise AppError(code="FORBIDDEN", message="Access denied to requested resource.", status_code=403)

    res = get_object_bytes(clean_key)
    if not res:
        raise NotFoundError(message="Avatar image not found.")
    data, content_type = res
    return StarletteResponse(
        content=data,
        media_type=content_type,
        headers={"Cache-Control": "private, max-age=3600"},
    )
