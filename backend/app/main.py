"""FastAPI application factory and middleware configuration."""

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.middleware.error_handler import (
    generic_exception_handler,
    validation_exception_handler,
)
from app.middleware.tenant_context import TenantContextMiddleware
from app.routers import audit, auth, reconciliations, reports, review, tenants


def create_app() -> FastAPI:
    """Create and configure FastAPI application instance."""
    application = FastAPI(
        title=settings.APP_NAME,
        description="GST Purchase Register to GSTR-2B reconciliation assistant for CA firms.",
        version="1.0.0",
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.add_middleware(TenantContextMiddleware)

    application.add_exception_handler(RequestValidationError, validation_exception_handler)
    application.add_exception_handler(Exception, generic_exception_handler)

    application.include_router(auth.router, prefix="/api/auth", tags=["Authentication"])
    application.include_router(tenants.router, prefix="/api/tenants", tags=["Tenants"])
    application.include_router(reconciliations.router, prefix="/api/reconciliations", tags=["Reconciliations"])
    application.include_router(review.router, prefix="/api/review", tags=["Review"])
    application.include_router(reports.router, prefix="/api/reports", tags=["Reports"])
    application.include_router(audit.router, prefix="/api/audit", tags=["Audit"])

    @application.get("/api/health", tags=["Health"])
    async def health_check():
        return {"status": "ok", "app": settings.APP_NAME}

    return application


app = create_app()
