import re
from pathlib import Path
from starlette.testclient import TestClient
from backend.app import create_app
from backend.core.config import Settings


def test_cors_preflight_allowed_vs_blocked():
    app = create_app(strict_env_validation=False)
    client = TestClient(app)

    # 1. Allowed origin preflight
    allowed_origin = "http://localhost:5173"
    res_allowed = client.options(
        "/api/me",
        headers={
            "Origin": allowed_origin,
            "Access-Control-Request-Method": "GET",
        }
    )
    assert res_allowed.status_code == 200
    assert res_allowed.headers.get("access-control-allow-origin") == allowed_origin
    assert res_allowed.headers.get("access-control-allow-credentials") == "true"

    # 2. Blocked / untrusted origin
    untrusted_origin = "http://malicious-attacker.com"
    res_blocked = client.options(
        "/api/me",
        headers={
            "Origin": untrusted_origin,
            "Access-Control-Request-Method": "GET",
        }
    )
    assert res_blocked.headers.get("access-control-allow-origin") != untrusted_origin


    # 3. Trailing slash in FRONTEND_ORIGIN is normalized
    s = Settings(FRONTEND_ORIGIN="https://app.vercel.app/, https://preview.vercel.app/ ")
    assert "https://app.vercel.app" in s.allowed_origins
    assert "https://preview.vercel.app" in s.allowed_origins


def test_env_example_lists_all_read_variables():
    env_example_path = Path(__file__).resolve().parent.parent / ".env.example"
    assert env_example_path.exists(), ".env.example must be committed"

    content = env_example_path.read_text(encoding="utf-8")
    example_vars = set(re.findall(r"^([A-Z0-9_]+)=", content, re.MULTILINE))

    # All fields declared in Settings must be listed in .env.example
    settings_fields = set(Settings.model_fields.keys())
    for f in settings_fields:
        assert f in example_vars, f"Field '{f}' from Settings is missing in .env.example!"
