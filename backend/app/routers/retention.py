"""Data retention (Admin only): retention periods, legal holds, deletion of expired sessions and
removal of former users' details."""

from datetime import date, datetime, timedelta, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Request, status
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.dependencies.auth import require_admin
from app.models.audit import AuditAction
from app.models.client import DEFAULT_RETENTION_MONTHS, Client
from app.models.reconciliation import ReconciliationSession
from app.models.retention import AnnualReturnDueDate
from app.models.tenant import Tenant
from app.models.user import User
from app.routers.clients import get_client_or_404
from app.schemas.retention import (
    AnonymiseUserRequest,
    FormerUserItem,
    ClientRetentionUpdate,
    DeleteSessionsRequest,
    DeletionResult,
    DueDateItem,
    DueDateUpdate,
    LegalHoldRequest,
    ReleaseHoldRequest,
    RetentionClient,
    RetentionOverview,
    RetentionSessionItem,
    RetentionSettingsUpdate,
)
from app.services.audit_service import client_ip, write_audit_log
from app.services.retention import (
    WARNING_DAYS,
    RetentionError,
    RetentionItem,
    delete_expired_sessions,
    due_date_overrides,
    financial_year_label,
    format_day,
    retention_items,
    statutory_due_date,
)
from app.services.session_service import get_session_or_404
from app.services.user_retention import FormerUser, UserRetentionError, anonymise_user, former_users

router = APIRouter()

# Retention is counted in Indian dates (India has no daylight saving time).
IST = timezone(timedelta(hours=5, minutes=30))


def today_ist() -> date:
    return datetime.now(IST).date()


def _item(item: RetentionItem) -> RetentionSessionItem:
    s, c, e = item.session, item.client, item.expiry_info
    return RetentionSessionItem(
        session_id=s.id, session_name=s.name, client_id=c.id, client_name=c.name, client_gstin=c.gstin,
        period_month=s.period_month, period_year=s.period_year, status=s.status.value,
        retention_months=c.retention_months, financial_year=e.financial_year, annual_return_due_date=e.due_date,
        due_date_extended=e.due_date_extended, normal_expiry_date=e.normal_expiry, hold_disposal_date=e.disposal_date,
        disposal_expiry_date=e.disposal_expiry, expiry_date=e.expiry, expiry_basis=e.basis,
        expired=item.expired, deletable=item.deletable,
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
    """Sessions past retention, those expiring within the warning window, and later ones on
    legal hold or kept after a proceeding was disposed of, with row counts
    and hold status, plus every client's retention period and the firm's auto-delete setting."""
    today = today_ist()
    tenant = await _tenant(db, current_user.tenant_id)
    items = await retention_items(db, current_user.tenant_id, today, include_holds=True)
    horizon = today + timedelta(days=WARNING_DAYS)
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
        expiring=[_item(i) for i in items if not i.expired and i.expiry <= horizon],
        held=[_item(i) for i in items if i.expiry > horizon],
        clients=[
            RetentionClient(id=c.id, name=c.name, gstin=c.gstin, is_active=c.is_active, retention_months=c.retention_months)
            for c in clients
        ],
        due_dates=await _due_dates(db, current_user.tenant_id),
        user_retention_months=tenant.user_retention_months,
        auth_link_keep_days=settings.AUTH_TOKEN_KEEP_DAYS,
        former_users=[_former(f) for f in await former_users(db, tenant.id, tenant.user_retention_months, today)],
    )


def _former(f: FormerUser) -> FormerUserItem:
    u = f.user
    return FormerUserItem(user_id=u.id, full_name=u.full_name, email=u.email, role=u.role.value,
                          deactivated_on=f.deactivated_on, remove_after=f.remove_after, due=f.due, basis=f.basis)


async def _due_dates(db: AsyncSession, tenant_id: UUID) -> list[DueDateItem]:
    """Every financial year the firm has sessions for, or has overridden, with its due date."""
    fy_expr = case((ReconciliationSession.period_month >= 4, ReconciliationSession.period_year),
                   else_=ReconciliationSession.period_year - 1)
    counts = dict(
        (await db.execute(
            select(fy_expr, func.count(ReconciliationSession.id))
            .where(ReconciliationSession.tenant_id == tenant_id)
            .group_by(fy_expr)
        )).all()
    )
    overrides = await due_date_overrides(db, tenant_id)
    items = []
    for fy in sorted(set(counts) | set(overrides), reverse=True):
        statutory = statutory_due_date(fy)
        due = max(statutory, overrides.get(fy, statutory))
        items.append(DueDateItem(
            financial_year_start=fy, financial_year=financial_year_label(fy), statutory_due_date=statutory,
            due_date=due, extended=due != statutory, session_count=counts.get(fy, 0),
        ))
    return items


@router.put("/due-dates/{fy_start}", response_model=DueDateItem, summary="Extend a financial year's annual return due date")
async def set_due_date(
    fy_start: Annotated[int, Path(ge=2017, le=2099, description="Year the FY starts in: 2024 for FY 2024-25")],
    payload: DueDateUpdate,
    current_user: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> DueDateItem:
    """Record a government extension of the annual return due date for one financial year.
    The date can only move later (than 31 December after the FY, or than an earlier override)."""
    statutory = statutory_due_date(fy_start)
    row = (
        await db.execute(
            select(AnnualReturnDueDate).where(
                AnnualReturnDueDate.tenant_id == current_user.tenant_id,
                AnnualReturnDueDate.financial_year_start == fy_start,
            )
        )
    ).scalar_one_or_none()
    current = max(statutory, row.due_date) if row else statutory
    if payload.due_date < current:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"The due date for FY {financial_year_label(fy_start)} can only move later: it is "
                f"{format_day(current)}, so the new date must be on or after that."
            ),
        )
    if payload.due_date != current:
        if row is None:
            row = AnnualReturnDueDate(tenant_id=current_user.tenant_id, financial_year_start=fy_start, due_date=payload.due_date)
            db.add(row)
        row.due_date = payload.due_date
        row.updated_by = current_user.id
        await db.flush()
        await write_audit_log(
            db, tenant_id=current_user.tenant_id, user_id=current_user.id, user_email=current_user.email,
            action=AuditAction.RETENTION_UPDATED, entity_type="AnnualReturnDueDate", entity_id=row.id,
            old_value={"financial_year": financial_year_label(fy_start), "due_date": current.isoformat()},
            new_value={"financial_year": financial_year_label(fy_start), "due_date": payload.due_date.isoformat()},
            ip_address=client_ip(request),
        )
        await db.commit()
    items = [d for d in await _due_dates(db, current_user.tenant_id) if d.financial_year_start == fy_start]
    return items[0]


@router.patch("/settings", response_model=RetentionOverview, summary="Automatic deletion and former-user retention")
async def update_settings(
    payload: RetentionSettingsUpdate,
    current_user: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> RetentionOverview:
    tenant = await _tenant(db, current_user.tenant_id)
    old, new = {}, {}
    for name in ("auto_delete_expired", "user_retention_months"):
        value = getattr(payload, name)
        if value is not None and value != getattr(tenant, name):
            old[name], new[name] = getattr(tenant, name), value
            setattr(tenant, name, value)
    if new:
        await write_audit_log(
            db, tenant_id=current_user.tenant_id, user_id=current_user.id, user_email=current_user.email,
            action=AuditAction.RETENTION_UPDATED, entity_type="Tenant", entity_id=tenant.id,
            old_value=old, new_value=new, ip_address=client_ip(request),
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
    payload: ReleaseHoldRequest,
    current_user: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> RetentionSessionItem:
    """Release a hold, recording when the proceeding was finally disposed of. The session is
    then kept until the later of its normal expiry and that date + 12 months (Section 36)."""
    session = await get_session_or_404(db, session_id, current_user.tenant_id, for_update=True)
    if not session.legal_hold:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This session is not on legal hold")
    if payload.disposal_date > today_ist():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The disposal date can't be in the future. Keep the hold until the proceeding is finally disposed of.",
        )
    old = {
        "legal_hold": True,
        "reason": session.legal_hold_reason,
        "since": session.legal_hold_at.isoformat() if session.legal_hold_at else None,
    }
    previous_disposal = session.hold_disposal_date
    session.legal_hold = False
    session.legal_hold_reason = None
    session.legal_hold_by = None
    session.legal_hold_at = None
    # Never shorten: an earlier release with a later disposal date keeps its effect.
    session.hold_disposal_date = max(payload.disposal_date, previous_disposal) if previous_disposal else payload.disposal_date
    item = await _single(db, current_user.tenant_id, session.id)
    await write_audit_log(
        db, tenant_id=current_user.tenant_id, user_id=current_user.id, user_email=current_user.email,
        action=AuditAction.LEGAL_HOLD_RELEASED, entity_type="ReconciliationSession", entity_id=session.id,
        session_id=session.id, old_value={**old, "hold_disposal_date": previous_disposal.isoformat() if previous_disposal else None},
        new_value={
            "legal_hold": False,
            "disposal_date": payload.disposal_date.isoformat(),
            "hold_disposal_date": session.hold_disposal_date.isoformat(),
            "keep_until": item.expiry_date.isoformat(),
        },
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


@router.post("/users/{user_id}/anonymise", response_model=RetentionOverview, summary="Remove a former user's details")
async def anonymise_former_user(
    user_id: UUID,
    payload: AnonymiseUserRequest,
    current_user: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> RetentionOverview:
    """Replace a deactivated user's name and email, make the password unusable and delete their
    email-link records, now (e.g. for an erasure request) or once the retention period ended.
    The account row and the audit log stay."""
    user = (
        await db.execute(select(User).where(User.id == user_id, User.tenant_id == current_user.tenant_id))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    tenant = await _tenant(db, current_user.tenant_id)
    try:
        await anonymise_user(
            db, user, actor_id=current_user.id, actor_email=current_user.email, reason=payload.reason,
            mode="manual", ip_address=client_ip(request), retention_months=tenant.user_retention_months,
        )
    except UserRetentionError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc
    await db.commit()
    return await retention_overview(current_user, db)
