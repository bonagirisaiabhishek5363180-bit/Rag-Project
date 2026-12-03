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


def test_csp_header_blocks_unsafe_inline_scripts_and_objects(client):
    res = client.get("/health")
    csp = res.headers.get("content-security-policy", "")
    directives = {
        part.strip().split()[0]: part.strip()
        for part in csp.split(";")
        if part.strip()
    }
    assert "'unsafe-inline'" not in directives.get("script-src", "")
    assert "'unsafe-eval'" not in directives.get("script-src", "")
    assert "object-src 'none'" in csp
    assert "frame-ancestors 'none'" in csp


def test_csrf_blocks_untrusted_origin_and_cross_site_posts(client):
    bad_origin = client.post(
        "/api/auth/login",
        json={"email": "nobody@example.com", "password": "Password123!"},
        headers={"Origin": "https://evil-attacker.example"},
    )
    assert bad_origin.status_code == 403
    assert bad_origin.json()["error"]["code"] == "CSRF_BLOCKED"

    null_origin = client.post(
        "/api/auth/login",
        json={"email": "nobody@example.com", "password": "Password123!"},
        headers={"Origin": "null"},
    )
    assert null_origin.status_code == 403

    cross_site = client.post(
        "/api/auth/login",
        json={"email": "nobody@example.com", "password": "Password123!"},
        headers={"Sec-Fetch-Site": "cross-site"},
    )
    assert cross_site.status_code == 403

    cross_site_evil = client.post(
        "/api/auth/login",
        json={"email": "nobody@example.com", "password": "Password123!"},
        headers={"Origin": "https://evil-attacker.example", "Sec-Fetch-Site": "cross-site"},
    )
    assert cross_site_evil.status_code == 403

    cross_site_trusted = client.post(
        "/api/auth/login",
        json={"email": "nobody@example.com", "password": "Password123!"},
        headers={"Origin": "http://localhost:5173", "Sec-Fetch-Site": "cross-site"},
    )
    assert cross_site_trusted.status_code != 403

    allowed = client.post(
        "/api/auth/login",
        json={"email": "nobody@example.com", "password": "Password123!"},
        headers={"Origin": "http://localhost:5173", "Sec-Fetch-Site": "same-site"},
    )
    assert allowed.status_code != 403


def test_avatar_view_blocks_cross_user_idor_and_anonymous_fetch(client):
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color="red").save(buf, format="PNG")
    client.post("/api/auth/signup", json={"email": "owner_avatar@example.com", "password": "Password123!"})
    up = client.put("/api/profile/avatar", files={"avatar": ("a.png", buf.getvalue(), "image/png")})
    assert up.status_code == 200
    avatar_url = up.json()["profile"]["avatar_url"]

    # Owner succeeds with private caching
    own_res = client.get(avatar_url)
    assert own_res.status_code == 200
    assert "private" in own_res.headers.get("cache-control", "")

    # Logged-out caller cannot fetch User A's avatar
    client.post("/api/auth/logout")
    anon_res = client.get(avatar_url)
    assert anon_res.status_code == 403

    # Different authenticated user cannot fetch User A's avatar (IDOR blocked)
    client.post("/api/auth/signup", json={"email": "attacker_avatar@example.com", "password": "Password123!"})
    other_res = client.get(avatar_url)
    assert other_res.status_code == 403


def test_document_upload_validates_magic_bytes_and_zip_bombs():
    import zipfile
    import pytest
    from backend.core.errors import AppError, PayloadTooLargeError, UnsupportedMediaTypeError
    from backend.services.storage_service import validate_document_upload

    # Spoofed PDF
    with pytest.raises(UnsupportedMediaTypeError):
        validate_document_upload("evil.pdf", b"not a real pdf document")

    # Binary executable renamed to .txt
    with pytest.raises(UnsupportedMediaTypeError):
        validate_document_upload("payload.txt", b"MZ\x90\x00\x03\x00binary")

    # Invalid ZIP disguised as .docx
    with pytest.raises(UnsupportedMediaTypeError):
        validate_document_upload("corrupt.docx", b"plain bytes")

    # Zip-slip path traversal inside OOXML archive
    slip_buf = io.BytesIO()
    with zipfile.ZipFile(slip_buf, "w") as zf:
        zf.writestr("../../outside.xml", "bad")
    with pytest.raises(AppError) as exc_info:
        validate_document_upload("slip.docx", slip_buf.getvalue())
    assert exc_info.value.code == "INVALID_ARCHIVE"

    # Simulated high-ratio ZIP bomb
    bomb_buf = io.BytesIO()
    with zipfile.ZipFile(bomb_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", b"A" * (12 * 1024 * 1024))
    with pytest.raises(PayloadTooLargeError):
        validate_document_upload("bomb.docx", bomb_buf.getvalue())

    # Valid PDF header passes
    validate_document_upload("valid.pdf", b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n")
    validate_document_upload("notes.txt", b"Clean UTF-8 study notes.")


def test_server_upload_endpoint_rejects_spoofed_pdf_and_rate_limits():
    from types import SimpleNamespace
    import server

    server.app.dependency_overrides.clear()
    user = SimpleNamespace(id="rate-limit-upload-user")
    server.app.dependency_overrides[server.require_ingest_user] = lambda: user
    key = f"upload:user:{user.id}"
    server.rag_rate_limiter.reset(key)
    try:
        c = TestClient(server.app)
        res = c.post("/api/upload", files={"file": ("fake.pdf", io.BytesIO(b"<html>bad</html>"), "application/pdf")})
        assert res.status_code == 415

        # Exhaust upload quota (1 done above + 14 more = 15 allowed, 16th rejected)
        for _ in range(14):
            r = c.post("/api/upload", files={"file": ("empty.txt", io.BytesIO(b""), "text/plain")})
            assert r.status_code == 400
        limited = c.post("/api/upload", files={"file": ("empty.txt", io.BytesIO(b""), "text/plain")})
        assert limited.status_code == 429
    finally:
        server.rag_rate_limiter.reset(key)
        server.app.dependency_overrides.clear()


