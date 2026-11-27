from typing import Optional
from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session as DBSession

from backend.core.config import get_settings
from backend.core.db import get_db
from backend.core.errors import UnauthorizedError
from backend.core.security import clear_session_cookie, set_session_cookie
from backend.models import User
from backend.schemas.auth import (
    ForgotPasswordRequest,
    LoginRequest,
    OAuthSyncRequest,
    ProfileResponse,
    ResetPasswordRequest,
    SignupRequest,
    UserResponse,
)
from backend.services.auth_service import (
    get_user_from_session_token,
    login_user,
    logout_user,
    perform_password_reset,
    request_password_reset,
    signup_user,
    sync_oauth_user,
)

router = APIRouter(prefix="/api", tags=["Authentication"])


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "127.0.0.1"


def get_current_user(request: Request, db: DBSession = Depends(get_db)) -> User:
    """Dependency: retrieves the currently authenticated user from httpOnly session cookie."""
    settings = get_settings()
    session_token = request.cookies.get(settings.SESSION_COOKIE_NAME)
    if not session_token:
        raise UnauthorizedError(code="UNAUTHORIZED", message="Authentication required. Please log in.")

    user = get_user_from_session_token(db, session_token)
    if not user:
        raise UnauthorizedError(code="SESSION_EXPIRED", message="Your session has expired or is invalid. Please log in again.")

    return user


def get_optional_user(request: Request, db: DBSession = Depends(get_db)) -> Optional[User]:
    """Dependency: retrieves user if authenticated, else returns None without error."""
    settings = get_settings()
    session_token = request.cookies.get(settings.SESSION_COOKIE_NAME)
    if not session_token:
        return None
    return get_user_from_session_token(db, session_token)


def serialize_user(user: User) -> dict:
    """Serializes user with profile and dynamic avatar URL."""
    from backend.services.storage_service import get_avatar_url

    prof_data = None
    if user.profile:
        avatar_url = get_avatar_url(user.profile.avatar_key) if user.profile.avatar_key else None
        prof_data = {
            "user_id": user.profile.user_id,
            "display_name": user.profile.display_name,
            "bio": user.profile.bio,
            "avatar_url": avatar_url,
            "avatar_content_type": user.profile.avatar_content_type,
            "avatar_size_bytes": user.profile.avatar_size_bytes,
        }

    return {
        "id": user.id,
        "email": user.email,
        "email_verified": user.email_verified,
        "profile": prof_data,
    }


@router.post("/auth/signup", status_code=status.HTTP_201_CREATED)
def signup(payload: SignupRequest, response: Response, db: DBSession = Depends(get_db)):
    user, session_token = signup_user(db, email=payload.email, password=payload.password)
    set_session_cookie(response, session_token)
    return {"user": serialize_user(user)}


@router.post("/auth/login", status_code=status.HTTP_200_OK)
def login(payload: LoginRequest, request: Request, response: Response, db: DBSession = Depends(get_db)):
    client_ip = get_client_ip(request)
    user, session_token = login_user(db, email=payload.email, password=payload.password, client_ip=client_ip)
    set_session_cookie(response, session_token)
    return {"user": serialize_user(user)}


@router.post("/auth/oauth-sync", status_code=status.HTTP_200_OK)
def oauth_sync(payload: OAuthSyncRequest, response: Response, db: DBSession = Depends(get_db)):
    user, session_token = sync_oauth_user(
        db,
        email=payload.email,
        name=payload.name,
        avatar_url=payload.avatar_url,
    )
    set_session_cookie(response, session_token)
    return {"user": serialize_user(user)}


@router.post("/auth/logout", status_code=status.HTTP_200_OK)
def logout(request: Request, response: Response, db: DBSession = Depends(get_db)):
    settings = get_settings()
    session_token = request.cookies.get(settings.SESSION_COOKIE_NAME)
    logout_user(db, session_token)
    clear_session_cookie(response)
    return {"status": "ok", "message": "Successfully logged out."}


@router.get("/me", status_code=status.HTTP_200_OK)
def get_me(user: User = Depends(get_current_user)):
    return {"user": serialize_user(user)}


@router.post("/auth/forgot-password", status_code=status.HTTP_200_OK)
def forgot_password(payload: ForgotPasswordRequest, request: Request, db: DBSession = Depends(get_db)):
    client_ip = get_client_ip(request)
    request_password_reset(db, email=payload.email, client_ip=client_ip)
    return {
        "status": "ok",
        "message": "If that email address is in our system, we have sent a password reset link."
    }


@router.post("/auth/reset-password", status_code=status.HTTP_200_OK)
def reset_password(payload: ResetPasswordRequest, response: Response, db: DBSession = Depends(get_db)):
    user = perform_password_reset(db, raw_token=payload.token, new_password=payload.new_password)
    # Revoke cookies since password reset invalidated all sessions
    clear_session_cookie(response)
    return {
        "status": "ok",
        "message": "Your password has been reset successfully. Please log in with your new password."
    }
