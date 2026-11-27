import io
from pathlib import Path
from fastapi.testclient import TestClient
from server import app
from backend.core.security import validate_password_strength
from backend.routes.auth import get_client_ip, TRUSTED_PROXIES
from starlette.requests import Request


def test_password_strength_policy_validation():
    """DOCSAGE-010: Weak passwords with no digits/symbols or repeating chars must be rejected."""
    # Too short
    ok, msg = validate_password_strength("short1!")
    assert not ok

    # Common passwords
    ok, msg = validate_password_strength("password123")
    assert not ok

    # No numbers or symbols
    ok, msg = validate_password_strength("AllLettersOnly")
    assert not ok
    assert "number or special character" in msg

    # Repeating chars
    ok, msg = validate_password_strength("1111111111")
    assert not ok

    # Valid strong passwords
    ok, msg = validate_password_strength("SuperSecret99!")
    assert ok


def test_avatar_view_path_traversal_blocked(client):
    """DOCSAGE-008: Avatar view endpoint must strictly reject non-avatar or traversal paths with 403."""
    # Path traversal attempt
    res = client.get("/api/profile/avatar/view?key=../backend/core/config.py")
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "FORBIDDEN"

    # Accessing document files via avatar view
    res2 = client.get("/api/profile/avatar/view?key=documents/secret.pdf")
    assert res2.status_code == 403

    # Backslash traversal
    res3 = client.get("/api/profile/avatar/view?key=..\\..\\server.py")
    assert res3.status_code == 403


def test_upload_filename_traversal_sanitized(client):
    """DOCSAGE-002: Path traversal filename in upload must not write outside sources/."""
    file_bytes = b"Hello test content"
    files = {"file": ("../../malicious.txt", file_bytes, "text/plain")}
    res = client.post("/api/upload", files=files)

    # Must either be rejected (400) or sanitized to 'malicious.txt' inside sources
    sources_dir = Path(__file__).resolve().parent.parent / "sources"
    assert not (Path(__file__).resolve().parent.parent / "malicious.txt").exists()

    if res.status_code == 200:
        # If accepted, file must reside strictly in sources/
        assert (sources_dir / "malicious.txt").exists()
        # Clean up
        (sources_dir / "malicious.txt").unlink(missing_ok=True)


def test_client_ip_untrusted_header():
    """DOCSAGE-004: X-Forwarded-For must NOT be trusted from untrusted client addresses."""
    # Mock request from untrusted external IP
    scope = {
        "type": "http",
        "client": ("203.0.113.195", 12345),
        "headers": [
            (b"x-forwarded-for", b"198.51.100.1, 10.0.0.1"),
        ],
    }
    req = Request(scope)
    ip = get_client_ip(req)
    # Must use client.host (203.0.113.195), NOT the spoofed header
    assert ip == "203.0.113.195"

    # From trusted proxy (127.0.0.1), header is trusted
    scope_trusted = {
        "type": "http",
        "client": ("127.0.0.1", 12345),
        "headers": [
            (b"x-forwarded-for", b"198.51.100.1"),
        ],
    }
    req_trusted = Request(scope_trusted)
    assert get_client_ip(req_trusted) == "198.51.100.1"


def test_csp_header_has_no_unsafe_eval(client):
    """DOCSAGE-005: Content-Security-Policy must not contain 'unsafe-eval'."""
    res = client.get("/health")
    csp = res.headers.get("content-security-policy", "")
    assert "'unsafe-eval'" not in csp


def test_rag_query_rate_limiting():
    """DOCSAGE-011: Verify rate limiting on /api/query endpoint."""
    import pytest
    from server import rag_rate_limiter
    from backend.core.errors import RateLimitExceededError

    test_key = "rag:ip:test_rate_client"
    rag_rate_limiter.reset(test_key)

    try:
        # 20 allowed within 60 seconds
        for _ in range(20):
            rag_rate_limiter.check_rate_limit(test_key, max_attempts=20, window_seconds=60)

        # 21st must raise RateLimitExceededError
        with pytest.raises(RateLimitExceededError):
            rag_rate_limiter.check_rate_limit(test_key, max_attempts=20, window_seconds=60)
    finally:
        rag_rate_limiter.reset(test_key)

