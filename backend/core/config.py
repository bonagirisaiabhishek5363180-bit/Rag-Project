import os
from typing import List, Optional
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class MissingEnvironmentVariableError(ValueError):
    """Raised when a required environment variable is missing or invalid."""
    pass


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    # Core environment
    APP_ENV: str = Field(default="development", description="Application environment: development | production | test")
    PORT: int = Field(default=8000, description="Server port")
    HOST: str = Field(default="127.0.0.1", description="Server host")

    # CORS & Frontend
    FRONTEND_ORIGIN: str = Field(
        default="http://localhost:5173",
        description="Allowed frontend origin(s), comma-separated"
    )

    # Session authentication
    SESSION_SECRET: str = Field(
        default="",
        description="Secret key used for signing session tokens (min 32 characters)"
    )
    SESSION_COOKIE_NAME: str = Field(default="docsage_session", description="Cookie name for auth session")
    SESSION_EXPIRY_DAYS: int = Field(default=14, description="Session expiration in days")

    # Neon Auth (Managed Better Auth)
    NEON_AUTH_BASE_URL: Optional[str] = Field(
        default=None,
        description="Neon Managed Better Auth URL"
    )
    NEON_AUTH_JWKS_URL: Optional[str] = Field(
        default=None,
        description="Neon Auth JWKS endpoint for JWT verification"
    )

    # Password reset email delivery (required outside development/test)
    SMTP_HOST: Optional[str] = None
    SMTP_PORT: int = 587
    SMTP_USERNAME: Optional[str] = None
    SMTP_PASSWORD: Optional[str] = Field(default=None, repr=False)
    SMTP_FROM_EMAIL: Optional[str] = None
    SMTP_USE_TLS: bool = True
    SMTP_USE_SSL: bool = False
    SMTP_TIMEOUT_SECONDS: int = 10

    # Neon PostgreSQL database
    # DATABASE_URL is the pooled connection string (-pooler host) for runtime
    DATABASE_URL: str = Field(
        default="",
        description="Neon pooled PostgreSQL connection string (must include sslmode=require)"
    )
    # DATABASE_URL_UNPOOLED is the direct connection string for migrations
    DATABASE_URL_UNPOOLED: str = Field(
        default="",
        description="Neon direct (unpooled) PostgreSQL connection string for migrations"
    )
    # DATABASE_URL_TEST is used exclusively for the automated test suite
    DATABASE_URL_TEST: str = Field(
        default="",
        description="Test database connection string on the Neon 'test' branch"
    )

    # Database connection tuning & cold start retries
    DB_CONNECT_TIMEOUT_SECONDS: int = Field(default=10, description="Postgres connection timeout in seconds")
    DB_MAX_RETRIES: int = Field(default=3, description="Maximum retry attempts on initial connection failure")
    DB_INITIAL_RETRY_DELAY_SECONDS: float = Field(default=1.0, description="Initial retry delay in seconds (exponential backoff)")

    # Object Storage (S3-compatible / Neon Object Storage)
    STORAGE_BUCKET: str = Field(default="", description="Name of the S3/Neon object storage bucket")
    STORAGE_REGION: str = Field(default="us-east-2", description="Storage region")
    STORAGE_ENDPOINT_URL: Optional[str] = Field(default=None, description="Custom S3 endpoint URL (e.g. for Neon Object Storage)")
    STORAGE_ACCESS_KEY_ID: str = Field(default="", description="Storage access key ID")
    STORAGE_SECRET_ACCESS_KEY: str = Field(default="", description="Storage secret access key")
    STORAGE_PUBLIC_URL_BASE: Optional[str] = Field(
        default=None,
        description="Optional public URL prefix if bucket has public read enabled"
    )

    # Limits
    MAX_REQUEST_SIZE_BYTES: int = Field(default=5 * 1024 * 1024, description="Max general request body size (5 MB)")
    MAX_AVATAR_SIZE_BYTES: int = Field(default=2 * 1024 * 1024, description="Max avatar file size (2 MB)")

    # Rate limiting
    LOGIN_RATE_LIMIT_MAX_ATTEMPTS: int = Field(default=5, description="Max login attempts allowed within window")
    LOGIN_RATE_LIMIT_WINDOW_SECONDS: int = Field(default=60, description="Window in seconds for login rate limiting")

    @property
    def allowed_origins(self) -> List[str]:
        origins = [o.strip().rstrip("/") for o in self.FRONTEND_ORIGIN.split(",") if o.strip()]
        defaults = [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8000",
            "http://127.0.0.1:8000",
        ]
        for d in defaults:
            if d not in origins:
                origins.append(d)
        return origins

    def validate_runtime_env(self, strict: bool = True):
        """
        Validates required environment variables on startup.
        Fails fast with a clear message naming the missing variable.
        """
        if self.APP_ENV == "test":
            # Test suite manages test-specific configuration
            return

        missing = []
        if not self.DATABASE_URL or not self.DATABASE_URL.strip():
            missing.append("DATABASE_URL (Pooled Neon connection string, e.g. postgresql://user:pass@ep-...-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require)")
        elif "sslmode=require" not in self.DATABASE_URL:
            missing.append("DATABASE_URL must require SSL (must include 'sslmode=require')")

        if not self.SESSION_SECRET or len(self.SESSION_SECRET.strip()) < 32:
            missing.append("SESSION_SECRET (Cryptographically secure secret key, at least 32 characters)")

        if strict and missing:
            err_msg = (
                "FATAL: Application failed to start due to missing or invalid environment variables:\n"
                + "\n".join(f"  - {m}" for m in missing)
                + "\nPlease define these in your local '.env' file. Refer to '.env.example' for templates."
            )
            raise MissingEnvironmentVariableError(err_msg)


_SETTINGS_INSTANCE: Optional[Settings] = None


def get_settings() -> Settings:
    global _SETTINGS_INSTANCE
    current_env = os.getenv("APP_ENV")
    if _SETTINGS_INSTANCE is not None and current_env and _SETTINGS_INSTANCE.APP_ENV != current_env:
        _SETTINGS_INSTANCE = None

    if _SETTINGS_INSTANCE is None:
        _SETTINGS_INSTANCE = Settings()
        if os.getenv("PYTEST_CURRENT_TEST") or current_env == "test":
            _SETTINGS_INSTANCE.APP_ENV = "test"
    return _SETTINGS_INSTANCE
