"""FastAPI application factory and middleware configuration."""

import logging
import os

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import APP_VERSION, settings
from app.database import check_database_health
from app.db_url import redact_database_url
from app.middleware.error_handler import (
    generic_exception_handler,
    validation_exception_handler,
)
from app.middleware.security_headers import SecurityHeadersMiddleware
from app.routers import audit, auth, clients, ims, reconciliations, reports, retention, review, tenants
from app.services.email import log_email_configuration

logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("app")


def init_error_monitoring() -> bool:
    """Send unhandled errors to Sentry when SENTRY_DSN is set; otherwise do nothing.

    Uploaded files hold clients' invoice data, so request bodies, local variables and
    user details are never sent: only the error type, message and stack trace.
    """
    if not settings.SENTRY_DSN:
        return False
    import sentry_sdk

    sentry_sdk.init(
        dsn=settings.SENTRY_DSN,
        environment=settings.ENVIRONMENT,
        release=f"gst-reconciliation@{APP_VERSION}",
        send_default_pii=False,
        include_local_variables=False,
        max_request_body_size="never",
        traces_sample_rate=settings.SENTRY_TRACES_SAMPLE_RATE,
    )
    logger.info("Error monitoring enabled (Sentry).")
    return True


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    init_error_monitoring()
    docs = settings.api_docs_enabled
    application = FastAPI(
        title=settings.APP_NAME,
        description="GST Purchase Register to GSTR-2B reconciliation assistant for CA firms.",
        version=APP_VERSION,
        docs_url="/api/docs" if docs else None,
        redoc_url="/api/redoc" if docs else None,
        openapi_url="/api/openapi.json" if docs else None,
        debug=settings.DEBUG,
    )

    application.add_middleware(SecurityHeadersMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.ALLOWED_ORIGINS,
        allow_origin_regex=settings.ALLOWED_ORIGIN_REGEX,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=["Content-Disposition"],
    )

    application.add_exception_handler(RequestValidationError, validation_exception_handler)
    application.add_exception_handler(Exception, generic_exception_handler)

    application.include_router(auth.router, prefix="/api/auth", tags=["Authentication"])
    application.include_router(tenants.router, prefix="/api/tenants", tags=["Tenants"])
    application.include_router(clients.router, prefix="/api/clients", tags=["Clients"])
    application.include_router(reconciliations.router, prefix="/api/reconciliations", tags=["Reconciliations"])
    application.include_router(review.router, prefix="/api/review", tags=["Review"])
    application.include_router(reports.router, prefix="/api/reports", tags=["Reports"])
    application.include_router(audit.router, prefix="/api/audit", tags=["Audit"])
    application.include_router(ims.router, prefix="/api/ims", tags=["IMS"])
    application.include_router(retention.router, prefix="/api/retention", tags=["Data retention"])

    @application.get("/api/health", tags=["Health"], summary="Liveness probe")
    async def health_check():
        return {"status": "ok", "app": settings.APP_NAME, "version": APP_VERSION}

    @application.get("/api/health/ready", tags=["Health"], summary="Readiness probe (checks database)")
    async def readiness_check():
        if not await check_database_health():
            return JSONResponse(status_code=503, content={"status": "unavailable", "database": "down"})
        return {"status": "ok", "database": "up"}

    logger.info(
        "Starting %s v%s (environment=%s, docs=%s, db=%s)",
        settings.APP_NAME,
        APP_VERSION,
        settings.ENVIRONMENT,
        "on" if docs else "off",
        redact_database_url(settings.DATABASE_URL),
    )
    log_email_configuration()
    try:
        workers = int(os.environ.get("UVICORN_WORKERS", "1") or "1")
    except ValueError:
        workers = 1
    if settings.is_production and workers > 1:
        logger.warning(
            "UVICORN_WORKERS=%d: in-process auth rate limits are enforced per worker process; "
            "configure reverse-proxy rate limiting or set UVICORN_WORKERS=1 for strict single-bucket limits.",
            workers,
        )
    return application


app = create_app()
