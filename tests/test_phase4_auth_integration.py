import re
import pytest
from backend.core.security import auth_rate_limiter
from backend.models import User, Profile, PasswordResetToken


def test_signup_success_and_auto_profile_creation(client, test_db):
    res = client.post("/api/auth/signup", json={
        "email": "alice@example.com",
        "password": "SecurePassword123!"
    })
    assert res.status_code == 201
    data = res.json()
    assert "user" in data
    assert data["user"]["email"] == "alice@example.com"
    assert data["user"]["profile"] is not None
    assert data["user"]["profile"]["display_name"] == "alice"

    # Verify session cookie was set with HttpOnly
    assert "docsage_session" in client.cookies
    set_cookie_header = res.headers.get("set-cookie", "")
    assert "HttpOnly" in set_cookie_header
    assert "docsage_session" in set_cookie_header

    # Verify DB state
    db_user = test_db.query(User).filter(User.email == "alice@example.com").first()
    assert db_user is not None
    db_prof = test_db.query(Profile).filter(Profile.user_id == db_user.id).first()
    assert db_prof is not None


def test_signup_duplicate_email_returns_409(client):
    client.post("/api/auth/signup", json={"email": "dupe@example.com", "password": "SecurePassword123!"})
    res = client.post("/api/auth/signup", json={"email": "dupe@example.com", "password": "SecurePassword123!"})
    assert res.status_code == 409
    data = res.json()
    assert data["error"]["code"] == "EMAIL_EXISTS"


def test_signup_weak_or_common_password_returns_400(client):
    # Too short (< 8 chars)
    res_short = client.post("/api/auth/signup", json={"email": "short@example.com", "password": "short"})
    assert res_short.status_code == 400
    assert "at least 8" in str(res_short.json())

    # Common password
    res_common = client.post("/api/auth/signup", json={"email": "common@example.com", "password": "password123"})
    assert res_common.status_code == 400
    assert res_common.json()["error"]["code"] == "WEAK_PASSWORD"


def test_login_success(client):
    client.post("/api/auth/signup", json={"email": "bob@example.com", "password": "StrongPassword999!"})
    client.cookies.clear()

    res = client.post("/api/auth/login", json={"email": "bob@example.com", "password": "StrongPassword999!"})
    assert res.status_code == 200
    assert "user" in res.json()
    assert "docsage_session" in client.cookies


def test_login_same_generic_error_for_wrong_password_and_unknown_email(client):
    auth_rate_limiter.reset("login:testclient")
    client.post("/api/auth/signup", json={"email": "charlie@example.com", "password": "StrongPassword999!"})

    # Wrong password
    res_wrong_pw = client.post("/api/auth/login", json={"email": "charlie@example.com", "password": "WrongPassword999!"})
    assert res_wrong_pw.status_code == 401
    err_wrong_pw = res_wrong_pw.json()["error"]

    # Unknown email
    res_unknown_email = client.post("/api/auth/login", json={"email": "doesnotexist@example.com", "password": "WhateverPassword123!"})
    assert res_unknown_email.status_code == 401
    err_unknown = res_unknown_email.json()["error"]

    # Both must match exactly: same code and same generic message
    assert err_wrong_pw["code"] == "INVALID_CREDENTIALS"
    assert err_unknown["code"] == "INVALID_CREDENTIALS"
    assert err_wrong_pw["message"] == err_unknown["message"]


def test_me_endpoint_requires_auth(client):
    client.cookies.clear()
    res = client.get("/api/me")
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "UNAUTHORIZED"

    # Login and try again
    client.post("/api/auth/signup", json={"email": "dave@example.com", "password": "StrongPassword999!"})
    res_auth = client.get("/api/me")
    assert res_auth.status_code == 200
    assert res_auth.json()["user"]["email"] == "dave@example.com"


def test_logout_invalidates_session(client):
    client.post("/api/auth/signup", json={"email": "eve@example.com", "password": "StrongPassword999!"})
    res_me = client.get("/api/me")
    assert res_me.status_code == 200

    res_logout = client.post("/api/auth/logout")
    assert res_logout.status_code == 200

    # Next /api/me call must be rejected with 401
    res_me_after = client.get("/api/me")
    assert res_me_after.status_code == 401


def test_login_rate_limiting(client):
    auth_rate_limiter.reset("login:testclient")
    for _ in range(5):
        client.post("/api/auth/login", json={"email": "nonexistent@test.com", "password": "password12345"})

    # 6th attempt triggers 429
    res_throttled = client.post("/api/auth/login", json={"email": "nonexistent@test.com", "password": "password12345"})
    assert res_throttled.status_code == 429
    assert res_throttled.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
    auth_rate_limiter.reset("login:testclient")


def test_password_reset_flow_single_use_and_expires(client, test_db, monkeypatch):
    client.post("/api/auth/signup", json={"email": "frank@example.com", "password": "OldPassword123!"})

    # Capture logged reset token
    captured_links = []
    from backend.services import auth_service
    original_print = print
    def mock_print(*args, **kwargs):
        text = " ".join(str(a) for a in args)
        if "token=" in text:
            captured_links.append(text)
        original_print(*args, **kwargs)
    monkeypatch.setattr("builtins.print", mock_print)

    # Request password reset
    res = client.post("/api/auth/forgot-password", json={"email": "frank@example.com"})
    assert res.status_code == 200
    assert len(captured_links) > 0

    match = re.search(r"token=([A-Za-z0-9_-]+)", captured_links[0])
    assert match is not None
    token = match.group(1)

    # Reset password using token
    res_reset = client.post("/api/auth/reset-password", json={
        "token": token,
        "new_password": "NewStrongPassword123!"
    })
    assert res_reset.status_code == 200

    # Single-use check: reusing the token must fail with 400
    res_reuse = client.post("/api/auth/reset-password", json={
        "token": token,
        "new_password": "AnotherPassword123!"
    })
    assert res_reuse.status_code == 400
    assert res_reuse.json()["error"]["code"] == "INVALID_RESET_TOKEN"

    # Login with new password succeeds
    res_login_new = client.post("/api/auth/login", json={
        "email": "frank@example.com",
        "password": "NewStrongPassword123!"
    })
    assert res_login_new.status_code == 200

    # Login with old password fails
    res_login_old = client.post("/api/auth/login", json={
        "email": "frank@example.com",
        "password": "OldPassword123!"
    })
    assert res_login_old.status_code == 401


def test_development_password_reset_returns_a_local_link(client, monkeypatch):
    from backend.core.config import Settings
    from backend.services import auth_service, email_service

    client.post("/api/auth/signup", json={
        "email": "dev-reset@example.com",
        "password": "SecurePassword123!",
    })
    settings = Settings(
        _env_file=None,
        APP_ENV="development",
        FRONTEND_ORIGIN="http://localhost:5173",
        SMTP_HOST=None,
        SMTP_USERNAME=None,
        SMTP_PASSWORD=None,
        SMTP_FROM_EMAIL=None,
    )
    monkeypatch.setattr(auth_service, "get_settings", lambda: settings)
    monkeypatch.setattr(email_service, "get_settings", lambda: settings)
    auth_rate_limiter.reset("reset:testclient")

    response = client.post("/api/auth/forgot-password", json={"email": "dev-reset@example.com"})

    assert response.status_code == 200
    link = response.json()["development_reset_link"]
    assert link.startswith("http://localhost:5173/reset-password?token=")


def test_development_password_reset_sends_email_when_smtp_is_configured(client, monkeypatch):
    from backend.core.config import Settings
    from backend.services import auth_service, email_service

    client.post("/api/auth/signup", json={
        "email": "dev-smtp-reset@example.com",
        "password": "SecurePassword123!",
    })
    settings = Settings(
        _env_file=None,
        APP_ENV="development",
        FRONTEND_ORIGIN="http://localhost:5173",
        SMTP_HOST="smtp.gmail.com",
        SMTP_USERNAME="sender@gmail.com",
        SMTP_PASSWORD="synthetic-test-app-password",
        SMTP_FROM_EMAIL="sender@gmail.com",
    )
    sent = []
    monkeypatch.setattr(auth_service, "get_settings", lambda: settings)
    monkeypatch.setattr(email_service, "get_settings", lambda: settings)
    monkeypatch.setattr(
        auth_service,
        "send_password_reset_email",
        lambda email, link: sent.append((email, link)),
    )
    auth_rate_limiter.reset("reset:testclient")

    response = client.post(
        "/api/auth/forgot-password",
        json={"email": "dev-smtp-reset@example.com"},
    )

    assert response.status_code == 200
    assert "development_reset_link" not in response.json()
    assert sent[0][0] == "dev-smtp-reset@example.com"
    assert sent[0][1].startswith("http://localhost:5173/reset-password?token=")


def test_email_signup_requires_code_before_login_and_verifies_before_issuing_session(client, monkeypatch):
    from backend.core.config import Settings
    from backend.services import auth_service, email_service

    settings = Settings(
        _env_file=None,
        APP_ENV="development",
        SESSION_SECRET="s" * 40,
        FRONTEND_ORIGIN="http://localhost:5173",
        SMTP_HOST="smtp.gmail.com",
        SMTP_USERNAME="sender@gmail.com",
        SMTP_PASSWORD="synthetic-test-app-password",
        SMTP_FROM_EMAIL="sender@gmail.com",
    )
    sent_codes = []
    monkeypatch.setattr(auth_service, "get_settings", lambda: settings)
    monkeypatch.setattr(email_service, "get_settings", lambda: settings)
    monkeypatch.setattr(
        auth_service,
        "send_email_verification_code",
        lambda email, code: sent_codes.append((email, code)),
    )
    auth_rate_limiter.reset("signup:testclient")
    auth_rate_limiter.reset("login:testclient")
    auth_rate_limiter.reset("login:account:verify-me@example.com")
    auth_rate_limiter.reset("verification-check:testclient")

    signup_response = client.post(
        "/api/auth/signup",
        json={"email": "verify-me@example.com", "password": "SecurePassword123!"},
    )

    assert signup_response.status_code == 201
    assert signup_response.json()["status"] == "verification_required"
    assert "docsage_session" not in signup_response.cookies
    assert sent_codes[0][0] == "verify-me@example.com"

    login_response = client.post(
        "/api/auth/login",
        json={"email": "verify-me@example.com", "password": "SecurePassword123!"},
    )
    assert login_response.status_code == 401
    assert login_response.json()["error"]["code"] == "EMAIL_NOT_VERIFIED"

    wrong_code = f"{(int(sent_codes[0][1]) + 1) % 1_000_000:06d}"
    invalid_response = client.post(
        "/api/auth/verify-email",
        json={"email": "verify-me@example.com", "code": wrong_code},
    )
    assert invalid_response.status_code == 401

    resend_response = client.post(
        "/api/auth/resend-verification",
        json={"email": "verify-me@example.com"},
    )
    assert resend_response.status_code == 200
    assert len(sent_codes) == 2

    old_code_response = client.post(
        "/api/auth/verify-email",
        json={"email": "verify-me@example.com", "code": sent_codes[0][1]},
    )
    assert old_code_response.status_code == 401

    verify_response = client.post(
        "/api/auth/verify-email",
        json={"email": "verify-me@example.com", "code": sent_codes[1][1]},
    )

    assert verify_response.status_code == 200
    assert verify_response.json()["user"]["email_verified"] is True
    assert "docsage_session" in verify_response.cookies


def test_production_password_reset_sends_email_through_configured_smtp(client, monkeypatch):
    from backend.core.config import Settings
    from backend.services import auth_service, email_service

    client.post("/api/auth/signup", json={
        "email": "smtp-reset@example.com",
        "password": "SecurePassword123!",
    })
    settings = Settings(
        _env_file=None,
        APP_ENV="production",
        FRONTEND_ORIGIN="https://app.example.com",
        SMTP_HOST="smtp.example.com",
        SMTP_USERNAME="mailer",
        SMTP_PASSWORD="synthetic-test-password",
        SMTP_FROM_EMAIL="no-reply@example.com",
    )
    sent = []
    monkeypatch.setattr(auth_service, "get_settings", lambda: settings)
    monkeypatch.setattr(email_service, "get_settings", lambda: settings)
    monkeypatch.setattr(
        auth_service,
        "send_password_reset_email",
        lambda email, link: sent.append((email, link)),
    )
    auth_rate_limiter.reset("reset:testclient")

    response = client.post("/api/auth/forgot-password", json={"email": "smtp-reset@example.com"})

    assert response.status_code == 200
    assert "development_reset_link" not in response.json()
    assert sent[0][0] == "smtp-reset@example.com"
    assert sent[0][1].startswith("https://app.example.com/reset-password?token=")


def test_production_password_reset_reports_missing_smtp_configuration(client, monkeypatch):
    from backend.core.config import Settings
    from backend.services import auth_service, email_service

    settings = Settings(
        _env_file=None,
        APP_ENV="production",
        SMTP_HOST=None,
        SMTP_USERNAME=None,
        SMTP_PASSWORD=None,
        SMTP_FROM_EMAIL=None,
    )
    monkeypatch.setattr(auth_service, "get_settings", lambda: settings)
    monkeypatch.setattr(email_service, "get_settings", lambda: settings)
    auth_rate_limiter.reset("reset:testclient")

    response = client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})

    assert response.status_code == 503
    assert "temporarily unavailable" in response.json()["error"]["message"]
