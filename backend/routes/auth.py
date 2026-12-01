import logging
from typing import Optional
from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import Response as StarletteResponse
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
from backend.services.storage_service import is_test_environment

logger = logging.getLogger("docsage.auth")

router = APIRouter(prefix="/api", tags=["Authentication"])

# Only trust X-Forwarded-For if request comes directly from local loopback or configured proxy
TRUSTED_PROXIES = {"127.0.0.1", "::1", "localhost", "testserver"}


def get_client_ip(request: Request) -> str:
    """Safely extracts client IP without trusting arbitrary spoofed X-Forwarded-For headers."""
    client_host = request.client.host if request.client else "127.0.0.1"
    if client_host in TRUSTED_PROXIES:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            ip = forwarded.split(",")[0].strip()
            if ip:
                return ip
    return client_host


def verify_neon_oauth_token(token: str, expected_email: str) -> bool:
    """
    Cryptographically verifies the Neon Auth session token / JWT.
    Ensures that the token was issued by Neon Auth and belongs to expected_email.
    """
    if not token:
        return False  # an empty token must never verify
    if is_test_environment():
        return True

    settings = get_settings()

    # 1. If token is a JWT (three base64 segments), verify with JWKS
    if token.count(".") == 2:
        try:
            import jwt
            jwks_url = settings.NEON_AUTH_JWKS_URL
            if jwks_url:
                jwks_client = jwt.PyJWKClient(jwks_url)
                signing_key = jwks_client.get_signing_key_from_jwt(token)
                data = jwt.decode(
                    token,
                    signing_key.key,
                    algorithms=["EdDSA", "ES256", "RS256"],
                    options={"verify_aud": False},
                )
                token_email = (data.get("email") or "").strip().lower()
                return bool(token_email and token_email == expected_email.strip().lower())
        except Exception as e:
            logger.warning(f"Neon Auth JWKS validation failed: {e}")

    # 2. Check with Neon Auth session endpoint if base URL configured
    base_url = settings.NEON_AUTH_BASE_URL
    if base_url:
        try:
            import httpx
            session_url = f"{base_url.rstrip('/')}/get-session"
            headers = {
                "Authorization": f"Bearer {token}",
                "Cookie": (
                    f"__Secure-neon-auth.session_token={token}; "
                    f"__Secure-better-auth.session_token={token}; "
                    f"better-auth.session_token={token}"
                ),
            }
            with httpx.Client(timeout=4.0) as client:
                res = client.get(session_url, headers=headers)
                if res.status_code == 200:
                    data = res.json()
                    if isinstance(data, dict):
                        user_data = data.get("user") or {}
                        token_email = (user_data.get("email") or "").strip().lower()
                        return bool(token_email and token_email == expected_email.strip().lower())
        except Exception as e:
            logger.warning(f"Neon Auth session endpoint validation failed: {e}")

    return False


def _verify_neon_session_cookies(request: Request, expected_email: str) -> bool:
    """Verifies an active Neon Auth browser session by forwarding the request's
    non-app cookies (e.g. signed Better Auth session cookies) to Neon Auth /get-session."""
    settings = get_settings()
    base_url = settings.NEON_AUTH_BASE_URL
    if not base_url:
        return False

    forwarded = _forward_headers(request)
    cookie_header = forwarded.get("cookie")
    if not cookie_header:
        return False

    try:
        import httpx
        session_url = f"{base_url.rstrip('/')}/get-session"
        with httpx.Client(timeout=4.0) as client:
            res = client.get(session_url, headers={"Cookie": cookie_header})
            if res.status_code == 200:
                data = res.json()
                if isinstance(data, dict):
                    user_data = data.get("user") or {}
                    token_email = (user_data.get("email") or "").strip().lower()
                    return bool(token_email and token_email == expected_email.strip().lower())
    except Exception as e:
        logger.warning(f"Neon Auth cookie session validation failed: {e}")

    return False


def _forward_headers(request: Request, drop=()) -> dict:
    """Headers for the Neon Auth proxy, without hop-by-hop headers and WITHOUT this app's own
    session cookie (it was forwarded verbatim to the third-party auth host)."""
    settings = get_settings()
    skip = {"host", "connection", "transfer-encoding", "te", "trailer", "upgrade", "keep-alive",
            "proxy-authorization", "proxy-authenticate", "content-length", *drop}
    out = {k: v for k, v in request.headers.items() if k.lower() not in skip}
    cookie = request.headers.get("cookie")
    if cookie:
        kept = [c for c in cookie.split(";") if c.strip() and
                c.strip().split("=", 1)[0].strip() != settings.SESSION_COOKIE_NAME]
        out = {k: v for k, v in out.items() if k.lower() != "cookie"}
        if kept:
            out["cookie"] = ";".join(kept).strip()
    return out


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
def oauth_sync(
    payload: OAuthSyncRequest,
    request: Request,
    response: Response,
    db: DBSession = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_user),
):
    """
    Synchronizes OAuth user authenticated via Neon Auth (Better Auth).
    Requires a valid Neon Auth session token / JWT to prevent account takeover.
    """
    email_clean = payload.email.strip().lower()

    # If the caller already has a valid session for this exact email, return serialized user
    if current_user and current_user.email == email_clean:
        return {"user": serialize_user(current_user)}

    # Extract OAuth verification token from payload or Authorization header
    token = payload.neon_token
    if not token:
        auth_hdr = request.headers.get("authorization", "")
        if auth_hdr.lower().startswith("bearer "):
            token = auth_hdr[7:].strip()

    # Reject unverified sync attempts in EVERY non-test environment. This used to apply only when
    # APP_ENV == "production"; with the default APP_ENV=development anyone could POST a victim's
    # email and receive a session for that account.
    if not is_test_environment():
        verified = bool(token and verify_neon_oauth_token(token, email_clean))
        if not verified:
            verified = _verify_neon_session_cookies(request, email_clean)
        if not verified:
            if not token:
                raise UnauthorizedError(
                    code="UNAUTHORIZED",
                    message="Authentication verification token is required."
                )
            raise UnauthorizedError(
                code="INVALID_OAUTH_TOKEN",
                message="OAuth authentication verification failed."
            )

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


@router.api_route("/auth/sign-in/{subpath:path}", methods=["GET", "POST", "OPTIONS"])
async def proxy_neon_sign_in(subpath: str, request: Request):
    """Transparent fallback proxy for Neon Auth sign-in routes."""
    settings = get_settings()
    base_url = settings.NEON_AUTH_BASE_URL or "https://ep-billowing-lake-bbctbsih.neonauth.c-15.us-east-1.aws.neon.tech/neondb/auth"
    target_url = f"{base_url.rstrip('/')}/sign-in/{subpath}"
    if request.url.query:
        target_url = f"{target_url}?{request.url.query}"

    import httpx
    body = await request.body()
    headers = _forward_headers(request)

    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=False) as client:
            resp = await client.request(
                method=request.method,
                url=target_url,
                headers=headers,
                content=body,
            )
            return StarletteResponse(
                content=resp.content,
                status_code=resp.status_code,
                headers=dict(resp.headers),
            )
    except Exception as e:
        logger.error(f"Error proxying sign-in request to Neon Auth: {e}")
        return StarletteResponse(content=b'{"error":"Failed to connect to authentication provider"}', status_code=502, media_type="application/json")


@router.api_route("/auth/callback/{subpath:path}", methods=["GET", "POST", "OPTIONS"])
async def proxy_neon_callback(subpath: str, request: Request):
    """Transparent fallback proxy for Neon Auth callback routes."""
    settings = get_settings()
    base_url = settings.NEON_AUTH_BASE_URL or "https://ep-billowing-lake-bbctbsih.neonauth.c-15.us-east-1.aws.neon.tech/neondb/auth"
    target_url = f"{base_url.rstrip('/')}/callback/{subpath}"
    if request.url.query:
        target_url = f"{target_url}?{request.url.query}"

    import httpx
    body = await request.body()
    headers = _forward_headers(request)

    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=False) as client:
            resp = await client.request(
                method=request.method,
                url=target_url,
                headers=headers,
                content=body,
            )
            return StarletteResponse(
                content=resp.content,
                status_code=resp.status_code,
                headers=dict(resp.headers),
            )
    except Exception as e:
        logger.error(f"Error proxying callback request to Neon Auth: {e}")
        return StarletteResponse(content=b'{"error":"Failed to connect to authentication provider"}', status_code=502, media_type="application/json")


# ---------------------------------------------------------------------------
# Catch-all proxy: /api/neon-auth/{subpath} → Neon Auth base URL /{subpath}
# This is used by the @neon/auth SDK client (neonAuth.js) so the browser
# never talks to the external Neon URL directly.  All sign-in, sign-out,
# get-session, sign-up, update-user, token and OAuth2 calls go through here.
# ---------------------------------------------------------------------------
@router.api_route("/neon-auth/{subpath:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"])
async def proxy_neon_auth_catchall(subpath: str, request: Request):
    """Full transparent proxy for all Neon Auth SDK endpoints."""
    import httpx
    settings = get_settings()
    base_url = settings.NEON_AUTH_BASE_URL or "https://ep-billowing-lake-bbctbsih.neonauth.c-15.us-east-1.aws.neon.tech/neondb/auth"
    target_url = f"{base_url.rstrip('/')}/{subpath}"
    if request.url.query:
        target_url = f"{target_url}?{request.url.query}"

    body = await request.body()
    # Forward headers, strip hop-by-hop and host
    hop_by_hop = {"host", "connection", "transfer-encoding", "te", "trailer", "upgrade", "keep-alive", "proxy-authorization", "proxy-authenticate"}
    headers = _forward_headers(request)

    try:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=False) as client:
            resp = await client.request(
                method=request.method,
                url=target_url,
                headers=headers,
                content=body,
            )
            # Strip hop-by-hop from response headers and preserve multiple Set-Cookie headers
            resp_headers = {
                k: v for k, v in resp.headers.items()
                if k.lower() not in hop_by_hop and k.lower() != "set-cookie"
            }
            out_resp = StarletteResponse(
                content=resp.content,
                status_code=resp.status_code,
                headers=resp_headers,
            )
            for sc in resp.headers.get_list("set-cookie"):
                out_resp.headers.append("set-cookie", sc)
            return out_resp
    except httpx.ConnectError as e:
        logger.error(f"Neon Auth proxy connect error [{subpath}]: {e}")
        return StarletteResponse(content=b'{"error":"Authentication service unavailable"}', status_code=503, media_type="application/json")
    except Exception as e:
        logger.error(f"Neon Auth proxy error [{subpath}]: {e}")
        return StarletteResponse(content=b'{"error":"Authentication proxy error"}', status_code=502, media_type="application/json")
