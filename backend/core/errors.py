import logging
from typing import Any, Dict, Optional
from fastapi import Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("docsage.errors")


class AppError(Exception):
    """Base application exception with standardized code and status."""
    def __init__(self, code: str, message: str, status_code: int = 400, details: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}


class NotFoundError(AppError):
    def __init__(self, message: str = "Resource not found", code: str = "NOT_FOUND"):
        super().__init__(code=code, message=message, status_code=status.HTTP_404_NOT_FOUND)


class UnauthorizedError(AppError):
    def __init__(self, message: str = "Authentication required", code: str = "UNAUTHORIZED"):
        super().__init__(code=code, message=message, status_code=status.HTTP_401_UNAUTHORIZED)


class ForbiddenError(AppError):
    def __init__(self, message: str = "Access forbidden", code: str = "FORBIDDEN"):
        super().__init__(code=code, message=message, status_code=status.HTTP_403_FORBIDDEN)


class ConflictError(AppError):
    def __init__(self, message: str = "Resource already exists", code: str = "CONFLICT"):
        super().__init__(code=code, message=message, status_code=status.HTTP_409_CONFLICT)


class PayloadTooLargeError(AppError):
    def __init__(self, message: str = "File or payload exceeds maximum allowed size", code: str = "PAYLOAD_TOO_LARGE"):
        super().__init__(code=code, message=message, status_code=getattr(status, "HTTP_413_CONTENT_TOO_LARGE", 413))


class UnsupportedMediaTypeError(AppError):
    def __init__(self, message: str = "Unsupported media type", code: str = "UNSUPPORTED_MEDIA_TYPE"):
        super().__init__(code=code, message=message, status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE)


class RateLimitExceededError(AppError):
    def __init__(self, message: str = "Too many requests. Please try again later.", code: str = "RATE_LIMIT_EXCEEDED"):
        super().__init__(code=code, message=message, status_code=status.HTTP_429_TOO_MANY_REQUESTS)


def format_error_response(code: str, message: str, status_code: int = 400) -> JSONResponse:
    """Builds the canonical JSON error structure: { 'error': { 'code', 'message' } }."""
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
            }
        }
    )


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    return format_error_response(code=exc.code, message=exc.message, status_code=exc.status_code)


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    code_map = {
        400: "BAD_REQUEST",
        401: "UNAUTHORIZED",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        409: "CONFLICT",
        413: "PAYLOAD_TOO_LARGE",
        415: "UNSUPPORTED_MEDIA_TYPE",
        429: "RATE_LIMIT_EXCEEDED",
        500: "INTERNAL_SERVER_ERROR",
    }
    code = code_map.get(exc.status_code, "HTTP_ERROR")
    msg = str(exc.detail) if exc.detail else "An HTTP error occurred"
    return format_error_response(code=code, message=msg, status_code=exc.status_code)


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = exc.errors()
    first_msg = "Invalid request payload"
    if errors:
        loc = " -> ".join(str(p) for p in errors[0].get("loc", []))
        msg = errors[0].get("msg", "Validation error")
        first_msg = f"{loc}: {msg}" if loc else msg
    return format_error_response(code="VALIDATION_ERROR", message=first_msg, status_code=400)


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    # Log detailed traceback internally for diagnostics while protecting client from stack leakage
    logger.exception(f"Unhandled error on {request.method} {request.url}: {exc}")
    return format_error_response(
        code="INTERNAL_SERVER_ERROR",
        message="An unexpected server error occurred. Please try again later.",
        status_code=500
    )


def register_error_handlers(app):
    """Registers unified error handlers on a FastAPI application instance."""
    app.add_exception_handler(AppError, app_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
