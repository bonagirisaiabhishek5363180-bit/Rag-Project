import hmac
import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple
from sqlalchemy.orm import Session as DBSession
from backend.core.config import get_settings
from backend.core.errors import (
    AppError,
    ConflictError,
    UnauthorizedError,
    RateLimitExceededError,
)
from backend.services.email_service import (
    EmailConfigurationError,
    EmailDeliveryError,
    password_reset_email_is_configured,
    send_email_verification_code,
    send_password_reset_email,
    validate_password_reset_email_configuration,
    validate_smtp_configuration,
)
from backend.core.security import (
    auth_rate_limiter,
    hash_password,
    validate_password_strength,
    verify_password,
)
from backend.models import User, Session, PasswordResetToken, EmailVerificationCode, Profile

logger = logging.getLogger("docsage.auth")


def ensure_profile(db: DBSession, user: User) -> Profile:
    """Ensures a profile row exists for the given user, creating one safely if missing."""
    if user.profile:
        return user.profile

    # Look up directly in case relation cache is stale
    profile = db.query(Profile).filter(Profile.user_id == user.id).first()
    if profile:
        return profile

    profile = Profile(
        user_id=user.id,
        display_name=user.email.split("@")[0],
        bio="",
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def create_user_session(db: DBSession, user: User) -> str:
    """Generates a cryptographically secure session token and persists the session."""
    settings = get_settings()
    session_token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(days=settings.SESSION_EXPIRY_DAYS)

    session = Session(
        user_id=user.id,
        session_token=session_token,
        expires_at=expires_at,
    )
    db.add(session)
    db.commit()
    return session_token


def signup_user(
    db: DBSession,
    email: str,
    password: str,
    client_ip: str,
) -> Tuple[User, Optional[str]]:
    """
    Registers a new user:
    - Enforces password strength rules
    - Checks email uniqueness
    - Automatically creates profile row in the same transaction
    - Sends a verification code before granting a session
    """
    settings = get_settings()
    email_clean = email.strip().lower()

    if settings.APP_ENV != "test":
        auth_rate_limiter.check_rate_limit(
            key=f"signup:{client_ip}",
            max_attempts=3,
            window_seconds=600,
        )
        try:
            validate_smtp_configuration()
        except EmailConfigurationError as exc:
            raise AppError(
                code="EMAIL_DELIVERY_UNAVAILABLE",
                message="Email verification is temporarily unavailable.",
                status_code=503,
            ) from exc

    # Validate password rules
    is_valid, err_msg = validate_password_strength(password)
    if not is_valid:
        raise AppError(code="WEAK_PASSWORD", message=err_msg, status_code=400)

    # Check for duplicate email
    existing = db.query(User).filter(User.email == email_clean).first()
    if existing:
        raise ConflictError(code="EMAIL_EXISTS", message="A user with this email address already exists.")

    hashed_pw = hash_password(password)

    # Existing accounts are grandfathered by migration; only new registrations need verification.
    is_test_signup = settings.APP_ENV == "test"
    user = User(
        email=email_clean,
        hashed_password=hashed_pw,
        email_verified=is_test_signup,
    )
    db.add(user)
    db.flush()  # generates user.id

    # Automatically create profile
    profile = Profile(
        user_id=user.id,
        display_name=email_clean.split("@")[0],
        bio="",
    )
    db.add(profile)

    if not is_test_signup:
        code = _create_email_verification_code(db, user)
        db.commit()
        try:
            send_email_verification_code(email_clean, code)
        except EmailDeliveryError as exc:
            db.query(EmailVerificationCode).filter(
                EmailVerificationCode.user_id == user.id,
                EmailVerificationCode.used.is_(False),
            ).update({"used": True}, synchronize_session=False)
            db.commit()
            logger.exception("[Auth] Account verification email delivery failed.")
            raise AppError(
                code="EMAIL_DELIVERY_UNAVAILABLE",
                message="We could not send the verification code. Please try again.",
                status_code=503,
            ) from exc
        db.refresh(user)
        return user, None

    # Tests retain a direct session to keep unrelated integration fixtures lightweight.
    session_token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(days=settings.SESSION_EXPIRY_DAYS)
    session = Session(
        user_id=user.id,
        session_token=session_token,
        expires_at=expires_at,
    )
    db.add(session)

    db.commit()
    db.refresh(user)

    return user, session_token


def _verification_code_hash(user_id: str, code: str) -> str:
    secret = get_settings().SESSION_SECRET.encode("utf-8")
    return hmac.new(secret, f"{user_id}:{code}".encode("utf-8"), hashlib.sha256).hexdigest()


def _create_email_verification_code(db: DBSession, user: User) -> str:
    db.query(EmailVerificationCode).filter(
        EmailVerificationCode.user_id == user.id,
        EmailVerificationCode.used.is_(False),
    ).update({"used": True}, synchronize_session=False)

    code = f"{secrets.randbelow(1_000_000):06d}"
    db.add(
        EmailVerificationCode(
            user_id=user.id,
            code_hash=_verification_code_hash(user.id, code),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
            attempts=0,
            used=False,
        )
    )
    return code


def resend_email_verification(db: DBSession, email: str, client_ip: str) -> None:
    settings = get_settings()
    if settings.APP_ENV != "test":
        auth_rate_limiter.check_rate_limit(
            key=f"verification-resend:{client_ip}",
            max_attempts=3,
            window_seconds=600,
        )
        try:
            validate_smtp_configuration()
        except EmailConfigurationError as exc:
            raise AppError(
                code="EMAIL_DELIVERY_UNAVAILABLE",
                message="Email verification is temporarily unavailable.",
                status_code=503,
            ) from exc

    user = db.query(User).filter(User.email == email.strip().lower()).first()
    if not user or user.email_verified:
        return

    code = _create_email_verification_code(db, user)
    db.commit()
    try:
        send_email_verification_code(user.email, code)
    except EmailDeliveryError as exc:
        db.query(EmailVerificationCode).filter(
            EmailVerificationCode.user_id == user.id,
            EmailVerificationCode.used.is_(False),
        ).update({"used": True}, synchronize_session=False)
        db.commit()
        logger.exception("[Auth] Account verification email delivery failed.")
        raise AppError(
            code="EMAIL_DELIVERY_UNAVAILABLE",
            message="We could not send the verification code. Please try again.",
            status_code=503,
        ) from exc


def verify_email_address(
    db: DBSession,
    email: str,
    code: str,
    client_ip: str,
) -> Tuple[User, str]:
    settings = get_settings()
    if settings.APP_ENV != "test":
        auth_rate_limiter.check_rate_limit(
            key=f"verification-check:{client_ip}",
            max_attempts=10,
            window_seconds=600,
        )

    user = db.query(User).filter(User.email == email.strip().lower()).first()
    invalid_code = UnauthorizedError(
        code="INVALID_VERIFICATION_CODE",
        message="The verification code is invalid or expired. Request a new code and try again.",
    )
    if not user or user.email_verified:
        raise invalid_code

    record = (
        db.query(EmailVerificationCode)
        .filter(
            EmailVerificationCode.user_id == user.id,
            EmailVerificationCode.used.is_(False),
        )
        .order_by(EmailVerificationCode.created_at.desc())
        .first()
    )
    if not record or record.attempts >= 5:
        raise invalid_code

    now = datetime.now(timezone.utc)
    expires_at = record.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= now:
        record.used = True
        db.commit()
        raise invalid_code

    record.attempts += 1
    if not hmac.compare_digest(record.code_hash, _verification_code_hash(user.id, code)):
        if record.attempts >= 5:
            record.used = True
        db.commit()
        raise invalid_code

    record.used = True
    user.email_verified = True
    db.query(EmailVerificationCode).filter(
        EmailVerificationCode.user_id == user.id,
        EmailVerificationCode.id != record.id,
    ).update({"used": True}, synchronize_session=False)

    session_token = create_user_session(db, user)
    db.commit()
    db.refresh(user)
    return user, session_token


def sync_oauth_user(
    db: DBSession,
    email: str,
    name: Optional[str] = None,
    avatar_url: Optional[str] = None,
) -> Tuple[User, str]:
    """
    Finds or creates an OAuth user (e.g. from Google via Neon Auth)
    and establishes a valid local session with httpOnly cookie.
    """
    email_clean = email.strip().lower()
    user = db.query(User).filter(User.email == email_clean).first()

    if not user:
        user = User(
            email=email_clean,
            hashed_password=hash_password(secrets.token_urlsafe(32)),
            email_verified=True,
        )
        db.add(user)
        db.flush()

        profile = Profile(
            user_id=user.id,
            display_name=name.strip() if name and name.strip() else email_clean.split("@")[0],
            bio="",
        )
        db.add(profile)
        db.commit()
        db.refresh(user)
    else:
        if not user.email_verified:
            user.email_verified = True
            db.commit()
        prof = ensure_profile(db, user)
        if name and name.strip() and (not prof.display_name or prof.display_name == email_clean.split("@")[0]):
            prof.display_name = name.strip()
            db.commit()
            db.refresh(prof)

    session_token = create_user_session(db, user)
    return user, session_token


def login_user(db: DBSession, email: str, password: str, client_ip: str) -> Tuple[User, str]:
    """
    Authenticates a user:
    - Enforces rate limiting
    - Returns the EXACT SAME generic error for unknown email and wrong password
    - Generates new session token
    """
    settings = get_settings()
    email_clean = email.strip().lower()

    # Rate limit by client IP and email target to prevent brute-force attacks
    rate_key_ip = f"login:{client_ip}"
    rate_key_account = f"login:account:{email_clean}"
    
    auth_rate_limiter.check_rate_limit(
        key=rate_key_ip,
        max_attempts=settings.LOGIN_RATE_LIMIT_MAX_ATTEMPTS,
        window_seconds=settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS,
    )
    auth_rate_limiter.check_rate_limit(
        key=rate_key_account,
        max_attempts=settings.LOGIN_RATE_LIMIT_MAX_ATTEMPTS * 2,
        window_seconds=settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS,
    )

    user = db.query(User).filter(User.email == email_clean).first()

    # Generic error message regardless of whether user exists or password was wrong
    generic_err = "Invalid email or password."

    if not user:
        raise UnauthorizedError(code="INVALID_CREDENTIALS", message=generic_err)

    if not verify_password(password, user.hashed_password):
        raise UnauthorizedError(code="INVALID_CREDENTIALS", message=generic_err)

    if not user.email_verified:
        raise UnauthorizedError(
            code="EMAIL_NOT_VERIFIED",
            message="Verify your email address before logging in. Request a new verification code if needed.",
        )

    # Reset rate limit on success
    auth_rate_limiter.reset(rate_key_ip)
    auth_rate_limiter.reset(rate_key_account)

    # Ensure profile row exists
    ensure_profile(db, user)

    session_token = create_user_session(db, user)
    return user, session_token


def logout_user(db: DBSession, session_token: Optional[str]):
    """Invalidates the session token in the database."""
    if not session_token:
        return
    db.query(Session).filter(Session.session_token == session_token).delete()
    db.commit()


def get_user_from_session_token(db: DBSession, session_token: Optional[str]) -> Optional[User]:
    """Validates session token and returns the user if active and unexpired."""
    if not session_token:
        return None

    now = datetime.now(timezone.utc)
    session = db.query(Session).filter(
        Session.session_token == session_token,
        Session.expires_at > now
    ).first()

    if not session:
        return None

    user = db.query(User).filter(User.id == session.user_id).first()
    if user:
        ensure_profile(db, user)
    return user


def request_password_reset(db: DBSession, email: str, client_ip: str) -> Optional[str]:
    """
    Generates a single-use password reset token.
    Development returns the link for the local UI; production sends it by SMTP.
    """
    settings = get_settings()
    rate_key = f"reset:{client_ip}"
    auth_rate_limiter.check_rate_limit(
        key=rate_key,
        max_attempts=settings.LOGIN_RATE_LIMIT_MAX_ATTEMPTS,
        window_seconds=settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS,
    )

    if settings.APP_ENV != "test" and (
        settings.APP_ENV != "development"
        or password_reset_email_is_configured(settings)
    ):
        try:
            validate_password_reset_email_configuration()
        except EmailConfigurationError as exc:
            raise AppError(
                code="EMAIL_DELIVERY_UNAVAILABLE",
                message="Password reset email is temporarily unavailable.",
                status_code=503,
            ) from exc

    email_clean = email.strip().lower()
    user = db.query(User).filter(User.email == email_clean).first()
    if not user:
        # Do not reveal whether the address belongs to an account.
        return None

    # Invalidate previous unused reset tokens for this user
    db.query(PasswordResetToken).filter(
        PasswordResetToken.user_id == user.id,
        PasswordResetToken.used == False
    ).delete()

    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    expires_at = datetime.now(timezone.utc) + timedelta(hours=1)

    reset_record = PasswordResetToken(
        user_id=user.id,
        token_hash=token_hash,
        expires_at=expires_at,
        used=False,
    )
    db.add(reset_record)
    db.commit()

    reset_link = f"{settings.FRONTEND_ORIGIN.split(',')[0].strip()}/reset-password?token={raw_token}"
    try:
        send_password_reset_email(email_clean, reset_link)
    except EmailDeliveryError:
        reset_record.used = True
        db.commit()
        logger.exception("[Auth] Password reset email delivery failed.")
        return None

    logger.info("[Auth] Password reset link generated (token masked).")
    if settings.APP_ENV == "development" and not password_reset_email_is_configured(settings):
        return reset_link
    return None


def perform_password_reset(db: DBSession, raw_token: str, new_password: str) -> User:
    """
    Verifies single-use reset token and updates password.
    Invalidates the token and revokes all existing sessions.
    """
    is_valid, err_msg = validate_password_strength(new_password)
    if not is_valid:
        raise AppError(code="WEAK_PASSWORD", message=err_msg, status_code=400)

    token_hash = hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc)

    reset_record = db.query(PasswordResetToken).filter(
        PasswordResetToken.token_hash == token_hash,
        PasswordResetToken.used == False,
        PasswordResetToken.expires_at > now
    ).first()

    if not reset_record:
        raise AppError(
            code="INVALID_RESET_TOKEN",
            message="The password reset link is invalid or has expired. Please request a new one.",
            status_code=400
        )

    user = db.query(User).filter(User.id == reset_record.user_id).first()
    if not user:
        raise AppError(code="USER_NOT_FOUND", message="User account not found.", status_code=404)

    # 1. Update password
    user.hashed_password = hash_password(new_password)
    user.updated_at = now

    # 2. Mark token used
    reset_record.used = True

    # 3. Invalidate all active sessions for this user for security
    db.query(Session).filter(Session.user_id == user.id).delete()

    # 4. Clear any locked rate limit on this account
    auth_rate_limiter.reset(f"login:account:{user.email.strip().lower()}")

    db.commit()
    db.refresh(user)

    return user
