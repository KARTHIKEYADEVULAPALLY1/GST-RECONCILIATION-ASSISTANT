"""Audit log query router for session-level and organization-wide compliance trails."""

import math
from typing import Annotated, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import false, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies.auth import get_current_user, require_admin
from app.models.audit import AuditAction, AuditLog
from app.models.user import User
from app.schemas.audit import AuditLogResponse, PaginatedAuditLogs

router = APIRouter()


async def _paginated_audit_logs(
    db: AsyncSession,
    base_query,
    *,
    action: Optional[str],
    page: int,
    page_size: int,
) -> PaginatedAuditLogs:
    """Apply optional AuditAction filtering and paginate the audit query."""
    if action is not None and action.strip():
        wanted = {part.strip().lower() for part in action.split(",") if part.strip()}
        matched = [item for item in AuditAction if item.value in wanted]
        if matched:
            base_query = base_query.where(AuditLog.action.in_(matched))
        else:
            base_query = base_query.where(false())

    count_stmt = select(func.count()).select_from(base_query.subquery())
    total_count = (await db.execute(count_stmt)).scalar() or 0

    stmt = (
        base_query.order_by(AuditLog.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    result = await db.execute(stmt)
    logs = result.scalars().all()
    total_pages = math.ceil(total_count / page_size) if total_count > 0 else 0

    return PaginatedAuditLogs(
        items=[AuditLogResponse.model_validate(log) for log in logs],
        total=total_count,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/sessions/{session_id}/logs", response_model=PaginatedAuditLogs, summary="Get session audit logs")
async def get_session_audit_logs(
    session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    action: Optional[str] = Query(None, max_length=500, description="Filter by AuditAction value (comma-separated)"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
) -> PaginatedAuditLogs:
    """Chronological audit trail for one reconciliation session (read-only, any role)."""
    base_query = select(AuditLog).where(
        AuditLog.session_id == session_id,
        AuditLog.tenant_id == current_user.tenant_id,
    )
    return await _paginated_audit_logs(db, base_query, action=action, page=page, page_size=page_size)


@router.get("/logs", response_model=PaginatedAuditLogs, summary="Get tenant-wide audit logs")
async def get_tenant_audit_logs(
    current_user: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    action: Optional[str] = Query(None, max_length=500, description="Filter by AuditAction value (comma-separated)"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
) -> PaginatedAuditLogs:
    """Retrieve complete immutable audit history for the authenticated tenant (Admin only)."""
    base_query = select(AuditLog).where(
        AuditLog.tenant_id == current_user.tenant_id,
    )
    return await _paginated_audit_logs(db, base_query, action=action, page=page, page_size=page_size)
