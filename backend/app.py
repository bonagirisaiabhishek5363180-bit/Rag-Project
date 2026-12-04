import logging
import sys
from contextlib import asynccontextmanager
from typing import Callable, Optional
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from backend.core.config import get_settings
from backend.core.errors import register_error_handlers
from backend.core.security import OriginCSRFMiddleware, RequestSizeLimitMiddleware, SecurityHeadersMiddleware


# Configure structured logging without sensitive credentials
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger("docsage.api")


@asynccontextmanager
async def default_lifespan(app: FastAPI):
    """Default lifespan handler that initializes SQLite tables in development."""
    from backend.core.db import get_runtime_engine
    from backend.models.base import Base
    import backend.models.user  # noqa: F401
    import backend.models.profile  # noqa: F401
    try:
        engine = get_runtime_engine()
        if "sqlite" in str(engine.url):
            Base.metadata.create_all(bind=engine)
    except Exception as e:
        logger.warning(f"Could not auto-create tables on startup: {e}")
    yield


def create_app(strict_env_validation: bool = True, lifespan: Optional[Callable] = None) -> FastAPI:
    """
    Factory function to create and configure the FastAPI application.
    Validates required environment variables at boot.
    """
    settings = get_settings()

    # Fail fast if required environment variables are missing
    if strict_env_validation:
        settings.validate_runtime_env(strict=True)

    app = FastAPI(
        title="DocSage API",
        version="1.0.0",
        docs_url="/api/docs" if settings.APP_ENV != "production" else None,
        redoc_url=None,
        lifespan=lifespan or default_lifespan,
    )

    # Register security/size middlewares first so CORSMiddleware stays outermost
    # and attaches CORS headers even on 403/413 early rejections.
    # 1. Security Headers (Helmet equivalent)
    app.add_middleware(SecurityHeadersMiddleware)

    # 2. Cross-Site Request Forgery (Origin / Sec-Fetch-Site) Defense
    app.add_middleware(OriginCSRFMiddleware)

    # 3. Request Payload Size Limit
    app.add_middleware(RequestSizeLimitMiddleware, max_size_bytes=settings.MAX_REQUEST_SIZE_BYTES)

    # 4. Outermost CORS Configuration (Explicit origins, never '*' with credentials)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    # 4. Standardized JSON error handlers: { "error": { "code", "message" } }
    register_error_handlers(app)

    # 5. Core Health Check Endpoints
    @app.get("/health", tags=["System"])
    def root_health():
        return {
            "status": "ok",
            "service": "docsage-api",
            "environment": settings.APP_ENV,
        }

    @app.get("/api/health", tags=["System"])
    def api_health():
        return {
            "status": "ok",
            "service": "docsage-api",
            "environment": settings.APP_ENV,
        }

    # 6. Include Auth and Profile API Routers
    from backend.routes.auth import router as auth_router
    from backend.routes.profile import router as profile_router
    app.include_router(auth_router)
    app.include_router(profile_router)

    return app
