import pytest
from starlette.testclient import TestClient
from backend.app import create_app
from backend.core.config import Settings, MissingEnvironmentVariableError


def test_health_check_returns_200():
    # Set APP_ENV=test so it passes validation in tests
    app = create_app(strict_env_validation=False)
    client = TestClient(app)
    
    res = client.get("/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert data["service"] == "mondroid-api"

    res_api = client.get("/api/health")
    assert res_api.status_code == 200
    assert res_api.json()["status"] == "ok"


def test_server_refuses_to_start_with_missing_env():
    # Construct Settings with missing DATABASE_URL
    broken_settings = Settings(
        APP_ENV="development",
        DATABASE_URL="",
        SESSION_SECRET="short"
    )
    
    with pytest.raises(MissingEnvironmentVariableError) as exc_info:
        broken_settings.validate_runtime_env(strict=True)

    err_str = str(exc_info.value)
    assert "DATABASE_URL" in err_str
    assert "SESSION_SECRET" in err_str


def test_server_refuses_to_start_with_insecure_database_url():
    # Missing sslmode=require
    broken_settings = Settings(
        APP_ENV="development",
        DATABASE_URL="postgresql://user:pass@ep-cool-1234.us-east-2.aws.neon.tech/neondb",
        SESSION_SECRET="this_is_a_sufficiently_long_session_secret_key_12345"
    )
    with pytest.raises(MissingEnvironmentVariableError) as exc_info:
        broken_settings.validate_runtime_env(strict=True)

    assert "sslmode=require" in str(exc_info.value)


def test_security_headers_present():
    app = create_app(strict_env_validation=False)
    client = TestClient(app)

    res = client.get("/health")
    assert res.headers.get("x-content-type-options") == "nosniff"
    assert res.headers.get("x-frame-options") == "DENY"
    assert res.headers.get("x-xss-protection") == "1; mode=block"
    assert "content-security-policy" in res.headers


def test_consistent_json_error_format_on_404():
    app = create_app(strict_env_validation=False)
    client = TestClient(app)

    res = client.get("/api/non-existent-endpoint-12345")
    assert res.status_code == 404
    data = res.json()
    assert "error" in data
    assert data["error"]["code"] == "NOT_FOUND"
    assert "message" in data["error"]


def test_request_size_limit_rejection():
    app = create_app(strict_env_validation=False)
    client = TestClient(app)

    # Simulate request with Content-Length exceeding 5 MB
    headers = {"Content-Length": str(10 * 1024 * 1024)}
    res = client.post("/health", headers=headers, content=b"x")
    assert res.status_code == 413
    data = res.json()
    assert data["error"]["code"] == "PAYLOAD_TOO_LARGE"
