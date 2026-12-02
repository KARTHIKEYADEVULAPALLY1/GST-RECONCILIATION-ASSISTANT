"""Audit logging service ensuring append-only records with exception resilience."""

import logging
from typing import Any, Optional
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request

from app.models.audit import AuditAction, AuditLog

logger = logging.getLogger(__name__)


async def write_audit_log(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    user_id: UUID,
    user_email: str,
    action: AuditAction,
    entity_type: str,
    entity_id: Optional[UUID] = None,
    old_value: Optional[dict[str, Any]] = None,
    new_value: Optional[dict[str, Any]] = None,
    session_id: Optional[UUID] = None,
    ip_address: Optional[str] = None,
) -> Optional[AuditLog]:
    """Write an immutable audit log entry.

    Appends the entry to the active AsyncSession unit of work.
    Never raises an uncaught exception so that audit recording does not abort business workflows.

    Returns:
        AuditLog instance if successfully attached, None on failure.
    """
    try:
        log = AuditLog(
            tenant_id=tenant_id,
            session_id=session_id,
            user_id=user_id,
            user_email=user_email,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            old_value=old_value,
            new_value=new_value,
            ip_address=ip_address,
        )
        db.add(log)
        return log
    except Exception as exc:
        logger.error(
            "Failed to create audit log for tenant %s action %s: %s",
            tenant_id,
            action,
            exc,
            exc_info=True,
        )
        return None


def client_ip(request: Optional[Request]) -> Optional[str]:
    """Best-effort client IP for audit records.

    Behind the bundled nginx proxy uvicorn runs with ``--proxy-headers`` so
    ``request.client.host`` already reflects ``X-Forwarded-For`` from trusted proxies.
    """
    if request is None or request.client is None:
        return None
    return request.client.host[:45]
