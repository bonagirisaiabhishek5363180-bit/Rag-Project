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
    EmailVerificationRequest,
    ForgotPasswordRequest,
    LoginRequest,
    OAuthSyncRequest,
    ProfileResponse,
    ResendEmailVerificationRequest,
    ResetPasswordRequest,
    SignupRequest,
    UserResponse,
)
from backend.services.auth_service import (
    get_user_from_session_token,
    login_user,
    logout_user,
    perform_password_reset,
    resend_email_verification,
    request_password_reset,
    signup_user,
    sync_oauth_user,
    verify_email_address,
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


def _neon_session_user_matches(res, expected_email: str) -> bool:
    """Validates a Neon Auth /get-session response belongs to a verified expected_email."""
    if res.status_code != 200:
        return False
    data = res.json()
    if not isinstance(data, dict):
        return False
    user_data = data.get("user") or {}
    if user_data.get("emailVerified") is False:
        return False
    token_email = (user_data.get("email") or "").strip().lower()
    return bool(token_email and token_email == expected_email.strip().lower())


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
                return _neon_session_user_matches(res, expected_email)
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
            return _neon_session_user_matches(res, expected_email)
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
def signup(
    payload: SignupRequest,
    request: Request,
    response: Response,
    db: DBSession = Depends(get_db),
):
    user, session_token = signup_user(
        db,
        email=payload.email,
        password=payload.password,
        client_ip=get_client_ip(request),
    )
    if session_token:
        set_session_cookie(response, session_token)
        return {"user": serialize_user(user)}
    return {
        "status": "verification_required",
        "email": user.email,
        "message": "A verification code has been sent to your email address.",
    }


@router.post("/auth/verify-email", status_code=status.HTTP_200_OK)
def verify_email(
    payload: EmailVerificationRequest,
    request: Request,
    response: Response,
    db: DBSession = Depends(get_db),
):
    user, session_token = verify_email_address(
        db,
        email=payload.email,
        code=payload.code,
        client_ip=get_client_ip(request),
    )
    set_session_cookie(response, session_token)
    return {"user": serialize_user(user)}


@router.post("/auth/resend-verification", status_code=status.HTTP_200_OK)
def resend_verification(
    payload: ResendEmailVerificationRequest,
    request: Request,
    db: DBSession = Depends(get_db),
):
    resend_email_verification(
        db,
        email=payload.email,
        client_ip=get_client_ip(request),
    )
    return {
        "status": "ok",
        "message": "If that account needs verification, a code has been sent.",
    }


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
    development_reset_link = request_password_reset(
        db, email=payload.email, client_ip=client_ip
    )
    result = {
        "status": "ok",
        "message": "If that email address is in our system, we have sent a password reset link."
    }
    if development_reset_link:
        result["development_reset_link"] = development_reset_link
    return result


@router.post("/auth/reset-password", status_code=status.HTTP_200_OK)
def reset_password(payload: ResetPasswordRequest, response: Response, db: DBSession = Depends(get_db)):
    user = perform_password_reset(db, raw_token=payload.token, new_password=payload.new_password)
    # Revoke cookies since password reset invalidated all sessions
    clear_session_cookie(response)
    return {
        "status": "ok",
        "message": "Your password has been reset successfully. Please log in with your new password."
    }


def _rewrite_proxy_set_cookie(raw_cookie: str, settings) -> str:
    """Upgrades proxied Neon Auth cookies to SameSite=None; Secure for cross-origin prod frontends."""
    is_cross_origin_prod = settings.APP_ENV == "production" and "localhost" not in settings.FRONTEND_ORIGIN
    if not is_cross_origin_prod:
        return raw_cookie

    parts = [p.strip() for p in raw_cookie.split(";") if p.strip()]
    kept = []
    has_secure = False
    has_samesite = False
    for p in parts:
        low = p.lower()
        if low.startswith("domain="):
            continue
        if low.startswith("samesite="):
            kept.append("SameSite=None")
            has_samesite = True
        elif low == "secure":
            kept.append("Secure")
            has_secure = True
        else:
            kept.append(p)
    if not has_samesite:
        kept.append("SameSite=None")
    if not has_secure:
        kept.append("Secure")
    return "; ".join(kept)


async def _proxy_neon_auth_request(subpath: str, request: Request, timeout: float = 20.0):
    """Forwards a request transparently to Neon Auth while preserving Set-Cookie headers
    and stripping hop-by-hop or already-decompressed framing headers."""
    import httpx
    settings = get_settings()
    base_url = settings.NEON_AUTH_BASE_URL or "https://ep-billowing-lake-bbctbsih.neonauth.c-15.us-east-1.aws.neon.tech/neondb/auth"
    target_url = f"{base_url.rstrip('/')}/{subpath.lstrip('/')}"
    if request.url.query:
        target_url = f"{target_url}?{request.url.query}"

    body = await request.body()
    strip_resp = {
        "host",
        "connection",
        "transfer-encoding",
        "te",
        "trailer",
        "upgrade",
        "keep-alive",
        "proxy-authorization",
        "proxy-authenticate",
        "content-encoding",
        "content-length",
        "set-cookie",
        "access-control-allow-origin",
        "access-control-allow-credentials",
        "access-control-allow-methods",
        "access-control-allow-headers",
        "access-control-expose-headers",
        "access-control-max-age",
    }
    headers = _forward_headers(request, drop={"accept-encoding"})

    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
            resp = await client.request(
                method=request.method,
                url=target_url,
                headers=headers,
                content=body,
            )
            resp_headers = {
                k: v for k, v in resp.headers.items()
                if k.lower() not in strip_resp
            }
            out_resp = StarletteResponse(
                content=resp.content,
                status_code=resp.status_code,
                headers=resp_headers,
            )
            for sc in resp.headers.get_list("set-cookie"):
                out_resp.headers.append("set-cookie", _rewrite_proxy_set_cookie(sc, settings))
            return out_resp
    except httpx.ConnectError as e:
        logger.error(f"Neon Auth proxy connect error [{subpath}]: {e}")
        return StarletteResponse(content=b'{"error":"Authentication service unavailable"}', status_code=503, media_type="application/json")
    except Exception as e:
        logger.error(f"Neon Auth proxy error [{subpath}]: {e}")
        return StarletteResponse(content=b'{"error":"Authentication proxy error"}', status_code=502, media_type="application/json")


@router.api_route("/auth/sign-in/{subpath:path}", methods=["GET", "POST", "OPTIONS"])
async def proxy_neon_sign_in(subpath: str, request: Request):
    """Transparent fallback proxy for Neon Auth sign-in routes."""
    return await _proxy_neon_auth_request(f"sign-in/{subpath}", request, timeout=15.0)


@router.api_route("/auth/callback/{subpath:path}", methods=["GET", "POST", "OPTIONS"])
async def proxy_neon_callback(subpath: str, request: Request):
    """Transparent fallback proxy for Neon Auth callback routes."""
    return await _proxy_neon_auth_request(f"callback/{subpath}", request, timeout=15.0)


# ---------------------------------------------------------------------------
# Catch-all proxy: /api/neon-auth/{subpath} → Neon Auth base URL /{subpath}
# This is used by the @neon/auth SDK client (neonAuth.js) so the browser
# never talks to the external Neon URL directly.  All sign-in, sign-out,
# get-session, sign-up, update-user, token and OAuth2 calls go through here.
# ---------------------------------------------------------------------------
@router.api_route("/neon-auth/{subpath:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"])
async def proxy_neon_auth_catchall(subpath: str, request: Request):
    """Full transparent proxy for all Neon Auth SDK endpoints."""
    return await _proxy_neon_auth_request(subpath, request, timeout=20.0)
