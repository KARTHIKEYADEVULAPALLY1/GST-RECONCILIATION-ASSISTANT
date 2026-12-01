"""Tenant context management using Python contextvars."""

from contextvars import ContextVar
from typing import Optional
from uuid import UUID
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

_current_tenant_id: ContextVar[Optional[UUID]] = ContextVar('current_tenant_id', default=None)


def get_current_tenant_id() -> Optional[UUID]:
    """Retrieve current tenant UUID from async execution context."""
    return _current_tenant_id.get()


def set_current_tenant_id(tenant_id: Optional[UUID]) -> None:
    """Store active tenant UUID into contextvar."""
    _current_tenant_id.set(tenant_id)


class TenantContextMiddleware(BaseHTTPMiddleware):
    """Middleware initializing and scoping tenant context per HTTP request."""

    async def dispatch(self, request: Request, call_next):
        _current_tenant_id.set(None)
        response = await call_next(request)
        return response
