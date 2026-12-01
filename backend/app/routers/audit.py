"""Audit log query router for session-level and organization-wide compliance trails."""

import math
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies.auth import (
    require_admin,
    require_reviewer_or_admin,
)
from app.models.audit import AuditLog
from app.models.user import User
from app.schemas.audit import AuditLogResponse, PaginatedAuditLogs

router = APIRouter()


@router.get("/sessions/{session_id}/logs", response_model=PaginatedAuditLogs, summary="Get session audit logs")
async def get_session_audit_logs(
    session_id: UUID,
    current_user: Annotated[User, Depends(require_reviewer_or_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
) -> PaginatedAuditLogs:
    """Retrieve chronological audit trail for a specific reconciliation session."""
    base_query = select(AuditLog).where(
        AuditLog.session_id == session_id,
        AuditLog.tenant_id == current_user.tenant_id,
    )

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


@router.get("/logs", response_model=PaginatedAuditLogs, summary="Get tenant-wide audit logs")
async def get_tenant_audit_logs(
    current_user: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
) -> PaginatedAuditLogs:
    """Retrieve complete immutable audit history for the authenticated tenant (Admin only)."""
    base_query = select(AuditLog).where(
        AuditLog.tenant_id == current_user.tenant_id,
    )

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
