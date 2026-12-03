"""Data retention (Admin only): retention periods, legal holds and deletion of expired sessions."""

from datetime import date, datetime, timedelta, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies.auth import require_admin
from app.models.audit import AuditAction
from app.models.client import DEFAULT_RETENTION_MONTHS, Client
from app.models.tenant import Tenant
from app.models.user import User
from app.routers.clients import get_client_or_404
from app.schemas.retention import (
    ClientRetentionUpdate,
    DeleteSessionsRequest,
    DeletionResult,
    LegalHoldRequest,
    RetentionClient,
    RetentionOverview,
    RetentionSessionItem,
    RetentionSettingsUpdate,
)
from app.services.audit_service import client_ip, write_audit_log
from app.services.retention import WARNING_DAYS, RetentionError, RetentionItem, delete_expired_sessions, retention_items
from app.services.session_service import get_session_or_404

router = APIRouter()

# Retention is counted in Indian dates (India has no daylight saving time).
IST = timezone(timedelta(hours=5, minutes=30))


def today_ist() -> date:
    return datetime.now(IST).date()


def _item(item: RetentionItem) -> RetentionSessionItem:
    s, c = item.session, item.client
    return RetentionSessionItem(
        session_id=s.id, session_name=s.name, client_id=c.id, client_name=c.name, client_gstin=c.gstin,
        period_month=s.period_month, period_year=s.period_year, status=s.status.value,
        retention_months=c.retention_months, expiry_date=item.expiry, expired=item.expired, deletable=item.deletable,
        pr_records=item.pr_records, gstr2b_records=item.gstr2b_records, match_results=item.match_results,
        legal_hold=s.legal_hold, legal_hold_reason=s.legal_hold_reason, legal_hold_at=s.legal_hold_at,
    )


async def _tenant(db: AsyncSession, tenant_id: UUID) -> Tenant:
    tenant = (await db.execute(select(Tenant).where(Tenant.id == tenant_id))).scalar_one_or_none()
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")
    return tenant


@router.get("", response_model=RetentionOverview, summary="Sessions past or near their retention period")
async def retention_overview(
    current_user: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> RetentionOverview:
    """Sessions past retention and those expiring within the warning window, with row counts
    and hold status, plus every client's retention period and the firm's auto-delete setting."""
    today = today_ist()
    tenant = await _tenant(db, current_user.tenant_id)
    items = await retention_items(db, current_user.tenant_id, today)
    clients = (
        await db.execute(
            select(Client).where(Client.tenant_id == current_user.tenant_id).order_by(func.lower(Client.name), Client.id)
        )
    ).scalars().all()
    return RetentionOverview(
        today=today,
        warning_days=WARNING_DAYS,
        auto_delete_expired=tenant.auto_delete_expired,
        default_retention_months=DEFAULT_RETENTION_MONTHS,
        expired=[_item(i) for i in items if i.expired],
        expiring=[_item(i) for i in items if not i.expired],
        clients=[
            RetentionClient(id=c.id, name=c.name, gstin=c.gstin, is_active=c.is_active, retention_months=c.retention_months)
            for c in clients
        ],
    )


@router.patch("/settings", response_model=RetentionOverview, summary="Turn automatic deletion on or off")
async def update_settings(
    payload: RetentionSettingsUpdate,
    current_user: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> RetentionOverview:
    tenant = await _tenant(db, current_user.tenant_id)
    if tenant.auto_delete_expired != payload.auto_delete_expired:
        old = tenant.auto_delete_expired
        tenant.auto_delete_expired = payload.auto_delete_expired
        await write_audit_log(
            db, tenant_id=current_user.tenant_id, user_id=current_user.id, user_email=current_user.email,
            action=AuditAction.RETENTION_UPDATED, entity_type="Tenant", entity_id=tenant.id,
            old_value={"auto_delete_expired": old}, new_value={"auto_delete_expired": tenant.auto_delete_expired},
            ip_address=client_ip(request),
        )
        await db.commit()
    return await retention_overview(current_user, db)


@router.patch("/clients/{client_id}", response_model=RetentionClient, summary="Set a client's retention period")
async def update_client_retention(
    client_id: UUID,
    payload: ClientRetentionUpdate,
    current_user: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> RetentionClient:
    client = await get_client_or_404(db, client_id, current_user.tenant_id)
    if client.retention_months != payload.retention_months:
        old = client.retention_months
        client.retention_months = payload.retention_months
        await write_audit_log(
            db, tenant_id=current_user.tenant_id, user_id=current_user.id, user_email=current_user.email,
            action=AuditAction.RETENTION_UPDATED, entity_type="Client", entity_id=client.id,
            old_value={"client_name": client.name, "retention_months": old},
            new_value={"client_name": client.name, "retention_months": client.retention_months},
            ip_address=client_ip(request),
        )
        await db.commit()
    return RetentionClient(
        id=client.id, name=client.name, gstin=client.gstin, is_active=client.is_active,
        retention_months=client.retention_months,
    )


@router.post("/sessions/{session_id}/hold", response_model=RetentionSessionItem, summary="Place a legal hold")
async def set_legal_hold(
    session_id: UUID,
    payload: LegalHoldRequest,
    current_user: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> RetentionSessionItem:
    """Keep a session (e.g. "assessment pending"): it can't be deleted while on hold."""
    session = await get_session_or_404(db, session_id, current_user.tenant_id, for_update=True)
    if session.legal_hold:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This session is already on legal hold")
    session.legal_hold = True
    session.legal_hold_reason = payload.reason
    session.legal_hold_by = current_user.id
    session.legal_hold_at = datetime.now(timezone.utc)
    await write_audit_log(
        db, tenant_id=current_user.tenant_id, user_id=current_user.id, user_email=current_user.email,
        action=AuditAction.LEGAL_HOLD_SET, entity_type="ReconciliationSession", entity_id=session.id,
        session_id=session.id, new_value={"legal_hold": True, "reason": payload.reason},
        ip_address=client_ip(request),
    )
    await db.commit()
    return await _single(db, current_user.tenant_id, session.id)


@router.post("/sessions/{session_id}/release", response_model=RetentionSessionItem, summary="Release a legal hold")
async def release_legal_hold(
    session_id: UUID,
    current_user: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> RetentionSessionItem:
    session = await get_session_or_404(db, session_id, current_user.tenant_id, for_update=True)
    if not session.legal_hold:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This session is not on legal hold")
    old = {
        "legal_hold": True,
        "reason": session.legal_hold_reason,
        "since": session.legal_hold_at.isoformat() if session.legal_hold_at else None,
    }
    session.legal_hold = False
    session.legal_hold_reason = None
    session.legal_hold_by = None
    session.legal_hold_at = None
    await write_audit_log(
        db, tenant_id=current_user.tenant_id, user_id=current_user.id, user_email=current_user.email,
        action=AuditAction.LEGAL_HOLD_RELEASED, entity_type="ReconciliationSession", entity_id=session.id,
        session_id=session.id, old_value=old, new_value={"legal_hold": False},
        ip_address=client_ip(request),
    )
    await db.commit()
    return await _single(db, current_user.tenant_id, session.id)


async def _single(db: AsyncSession, tenant_id: UUID, session_id: UUID) -> RetentionSessionItem:
    items = await retention_items(db, tenant_id, today_ist(), session_ids=[session_id])
    return _item(items[0])


@router.post("/delete", response_model=DeletionResult, summary="Delete sessions past their retention period")
async def delete_sessions(
    payload: DeleteSessionsRequest,
    current_user: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> DeletionResult:
    """Delete the selected sessions and all their rows, all or nothing. Every session must
    belong to the caller's firm (404), be past retention (400) and not be on hold (409).
    One audit entry is written per session."""
    try:
        summary = await delete_expired_sessions(
            db, tenant_id=current_user.tenant_id, session_ids=payload.session_ids, user_id=current_user.id,
            user_email=current_user.email, reason=payload.reason, today=today_ist(), ip_address=client_ip(request),
        )
    except RetentionError as err:
        await db.rollback()
        raise HTTPException(status_code=err.status, detail=err.message) from None
    await db.commit()
    return DeletionResult(
        sessions=summary.sessions, pr_records=summary.pr_records, gstr2b_records=summary.gstr2b_records,
        match_results=summary.match_results, records=summary.records,
    )
