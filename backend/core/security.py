import time
from collections import defaultdict
from typing import Dict, List, Tuple
from urllib.parse import urlsplit
import bcrypt
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse
from backend.core.config import get_settings
from backend.core.errors import PayloadTooLargeError, RateLimitExceededError


# 100 Most common passwords according to security datasets
COMMON_PASSWORDS = {
    "password", "12345678", "123456789", "1234567890", "123456", "qwerty123", "password123",
    "admin123", "welcome1", "iloveyou", "princess", "sunshine", "football", "monkey123",
    "charlie", "donald", "superman", "master123", "trustno1", "letmein1", "passw0rd",
    "shadow123", "dragon12", "mustang1", "baseball", "jordan12", "michael1", "starwars",
    "freedom1", "whatever", "hunter20", "killer12", "test1234", "login123", "change12"
}


def validate_password_strength(password: str) -> Tuple[bool, str]:
    """
    Enforces password rules:
    - Minimum 8 characters (at least 10 recommended)
    - Must contain at least one digit or special symbol
    - Not in list of most common dictionary passwords
    - No simple repeating characters
    """
    if not password or len(password) < 8:
        return False, "Password must be at least 8 characters in length."
    
    if password.lower() in COMMON_PASSWORDS:
        return False, "This password is too common and easily guessed. Please choose a more secure password."

    # Must contain at least one digit or symbol
    has_digit = any(c.isdigit() for c in password)
    has_symbol = any(not c.isalnum() for c in password)
    if not (has_digit or has_symbol):
        return False, "Password must contain at least one number or special character."

    # Reject trivial repeating strings like "11111111" or "aaaaaaaa"
    if len(set(password)) < 3:
        return False, "Password cannot consist of repeating characters."

    return True, ""


def hash_password(password: str) -> str:
    """Hashes a plaintext password using bcrypt with automatic salt."""
    salt = bcrypt.gensalt(rounds=12)
    hashed = bcrypt.hashpw(password.encode("utf-8"), salt)
    return hashed.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verifies a plaintext password against a bcrypt hash."""
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except Exception:
        return False


def _session_cookie_flags(settings) -> Tuple[str, bool]:
    is_prod = settings.APP_ENV == "production"
    # If frontend and backend are on different HTTPS domains in prod, browsers require SameSite=None + Secure.
    same_site = "none" if (is_prod and "localhost" not in settings.FRONTEND_ORIGIN) else "lax"
    secure = is_prod or same_site == "none"
    return same_site, secure


def set_session_cookie(response: Response, session_token: str):
    """Sets the secure httpOnly session cookie."""
    settings = get_settings()
    same_site, secure = _session_cookie_flags(settings)

    response.set_cookie(
        key=settings.SESSION_COOKIE_NAME,
        value=session_token,
        max_age=settings.SESSION_EXPIRY_DAYS * 86400,
        httponly=True,
        secure=secure,
        samesite=same_site,
        path="/",
    )


def clear_session_cookie(response: Response):
    """Clears the session cookie."""
    settings = get_settings()
    same_site, secure = _session_cookie_flags(settings)
    response.delete_cookie(
        key=settings.SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=secure,
        samesite=same_site,
    )


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Applies strict HTTP security headers (helmet equivalent)."""
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        settings = get_settings()

        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "media-src 'self' data: blob: https:; "
            "img-src 'self' data: blob: https:; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com data:; "
            "script-src 'self'; "
            "object-src 'none'; "
            "base-uri 'self'; "
            "frame-ancestors 'none'; "
            "worker-src 'self' blob:; "
            "child-src 'self' blob:; "
            "connect-src 'self' http://localhost:* http://127.0.0.1:* https:;"
        )
        is_https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
        if settings.APP_ENV == "production" and is_https:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

        return response


def _normalize_origin(raw_url: str) -> str:
    parsed = urlsplit(raw_url.strip())
    if not parsed.scheme or not parsed.netloc:
        return ""
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


class OriginCSRFMiddleware(BaseHTTPMiddleware):
    """Enforces Origin / Referer / Sec-Fetch-Site checks on state-changing requests."""

    UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

    async def dispatch(self, request: Request, call_next):
        if request.method in self.UNSAFE_METHODS:
            settings = get_settings()
            trusted = {_normalize_origin(o) for o in settings.allowed_origins if _normalize_origin(o)}
            self_origin = _normalize_origin(f"{request.url.scheme}://{request.url.netloc}")
            if self_origin:
                trusted.add(self_origin)

            origin_hdr = request.headers.get("origin")
            referer_hdr = request.headers.get("referer")
            origin_trusted = (
                origin_hdr is not None
                and origin_hdr.strip().lower() != "null"
                and _normalize_origin(origin_hdr) in trusted
            )

            sec_fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
            if sec_fetch_site == "cross-site" and not origin_trusted:
                return JSONResponse(
                    status_code=403,
                    content={
                        "error": {
                            "code": "CSRF_BLOCKED",
                            "message": "Cross-site state-changing requests are not permitted.",
                        }
                    },
                )

            if origin_hdr is not None:
                if not origin_trusted:
                    return JSONResponse(
                        status_code=403,
                        content={
                            "error": {
                                "code": "CSRF_BLOCKED",
                                "message": "Untrusted request origin.",
                            }
                        },
                    )
            elif referer_hdr is not None:
                if _normalize_origin(referer_hdr) not in trusted:
                    return JSONResponse(
                        status_code=403,
                        content={
                            "error": {
                                "code": "CSRF_BLOCKED",
                                "message": "Untrusted request referer.",
                            }
                        },
                    )

        return await call_next(request)


class RequestSizeLimitMiddleware(BaseHTTPMiddleware):
    """Enforces request payload size limits to protect against DoS/buffer overflows."""
    def __init__(self, app, max_size_bytes: int = 5 * 1024 * 1024):
        super().__init__(app)
        self.max_size_bytes = max_size_bytes

    async def dispatch(self, request: Request, call_next):
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                length = int(content_length)
                if length > self.max_size_bytes:
                    return JSONResponse(
                        status_code=413,
                        content={
                            "error": {
                                "code": "PAYLOAD_TOO_LARGE",
                                "message": f"Request payload ({length} bytes) exceeds maximum limit of {self.max_size_bytes} bytes."
                            }
                        }
                    )
            except ValueError:
                pass
        elif request.method in ("POST", "PUT", "PATCH"):
            # Enforce limit for chunked transfer encoding where Content-Length is omitted
            transfer_encoding = request.headers.get("transfer-encoding", "").lower()
            if "chunked" in transfer_encoding:
                received = 0
                original_receive = request._receive

                async def limited_receive():
                    nonlocal received
                    message = await original_receive()
                    if message.get("type") == "http.request":
                        body = message.get("body", b"")
                        received += len(body)
                        if received > self.max_size_bytes:
                            raise PayloadTooLargeError(
                                f"Chunked request payload exceeded limit of {self.max_size_bytes} bytes."
                            )
                    return message

                request._receive = limited_receive

        return await call_next(request)


# In-memory sliding window rate limiter for auth endpoints
class SimpleRateLimiter:
    def __init__(self):
        self._history: Dict[str, List[float]] = defaultdict(list)

    def check_rate_limit(self, key: str, max_attempts: int, window_seconds: int):
        now = time.time()
        cutoff = now - window_seconds
        
        # Prune older entries
        self._history[key] = [t for t in self._history[key] if t > cutoff]

        if len(self._history[key]) >= max_attempts:
            raise RateLimitExceededError(
                f"Too many attempts from this IP. Please wait {int(window_seconds)} seconds before trying again."
            )

        self._history[key].append(now)

    def reset(self, key: str):
        if key in self._history:
            del self._history[key]


auth_rate_limiter = SimpleRateLimiter()
