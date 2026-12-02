"""Tenant context management using Python contextvars.

Each request runs in its own asyncio task (and therefore its own context copy), so the
tenant id set by the authentication dependency never leaks between requests.
"""

from contextvars import ContextVar
from typing import Optional
from uuid import UUID

_current_tenant_id: ContextVar[Optional[UUID]] = ContextVar("current_tenant_id", default=None)


def get_current_tenant_id() -> Optional[UUID]:
    """Retrieve the current tenant UUID from the async execution context."""
    return _current_tenant_id.get()


def set_current_tenant_id(tenant_id: Optional[UUID]) -> None:
    """Store the active tenant UUID in the contextvar."""
    _current_tenant_id.set(tenant_id)
