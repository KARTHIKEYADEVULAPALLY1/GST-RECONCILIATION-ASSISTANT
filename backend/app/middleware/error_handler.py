"""Global exception handlers for validation and unhandled runtime errors."""

import logging
from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


def _json_safe_errors(errors) -> list[dict]:
    """Pydantic puts the raised exception object in ``ctx`` for custom validators; it isn't
    JSON-serialisable, so render every ``ctx`` value as text."""
    safe = []
    for error in errors:
        error = dict(error)
        if isinstance(error.get("ctx"), dict):
            error["ctx"] = {k: v if isinstance(v, (str, int, float, bool, type(None))) else str(v) for k, v in error["ctx"].items()}
        safe.append(error)
    return safe


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Handle 422 RequestValidationError with structured JSON payload."""
    return JSONResponse(
        status_code=422,
        content={
            "detail": "Validation error",
            "errors": _json_safe_errors(exc.errors()),
        },
    )


async def generic_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Handle unexpected 500 runtime exceptions while passing through HTTPException status codes."""
    if isinstance(exc, StarletteHTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
            headers=getattr(exc, "headers", None),
        )

    logger.exception("Unhandled application exception at %s: %s", request.url.path, exc, exc_info=exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "An internal server error occurred. Please contact support."},
    )
