"""IMS action list: what to accept, reject or keep pending on the GST portal for each
GSTR-2B record, plus carry-forward of earlier months' open items. Decision support only."""

import asyncio
from datetime import datetime, timezone
from io import BytesIO
import re
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.dependencies.auth import get_current_user, require_reviewer_or_admin
from app.models.audit import AuditAction
from app.models.reconciliation import GSTR2BRecord, MatchResult, MatchStatus, PRRecord, ReconciliationSession
from app.models.user import User
from app.schemas.ims import CarryForwardItem, ImsActionList, ImsItem, ImsOverrideRequest, ImsSummary
from app.services.audit_service import client_ip, write_audit_log
from app.services.ims import (
    CarryMatch,
    carry_forward_status,
    is_credit_note,
    period_label,
    recommend,
    record_key,
    summarise,
)
from app.services.reporting.ims_workbook import build_ims_workbook
from app.services.session_service import ensure_editable, get_session_or_404

router = APIRouter()


def _period_index(month: int, year: int) -> int:
    return year * 12 + month


async def _carry_items(db: AsyncSession, session: ReconciliationSession) -> list[CarryMatch]:
    """Open "in books, not in GSTR-2B" items from the client's earlier months that were not
    found in any GSTR-2B between their month and this one."""
    current = _period_index(session.period_month, session.period_year)
    period = ReconciliationSession.period_year * 12 + ReconciliationSession.period_month
    earlier = (
        await db.execute(
            select(ReconciliationSession.id, ReconciliationSession.period_month, ReconciliationSession.period_year)
            .where(
                ReconciliationSession.client_id == session.client_id,
                ReconciliationSession.tenant_id == session.tenant_id,
                period < current,
            )
        )
    ).all()
    if not earlier:
        return []
    periods = {sid: (m, y) for sid, m, y in earlier}

    engine_status = func.coalesce(MatchResult.original_status, MatchResult.match_status)
    rows = (
        await db.execute(
            select(MatchResult.session_id, PRRecord)
            .join(PRRecord, PRRecord.id == MatchResult.pr_record_id)
            .where(
                MatchResult.session_id.in_(list(periods)),
                MatchResult.tenant_id == session.tenant_id,
                MatchResult.gstr2b_record_id.is_(None),
                engine_status == MatchStatus.PR_ONLY,
                MatchResult.match_status.not_in([MatchStatus.ACCEPTED_BY_REVIEWER, MatchStatus.MANUALLY_LINKED]),
            )
        )
    ).all()
    if not rows:
        return []

    # GSTR-2B keys reported in months strictly between an item's month and this one.
    between = (
        await db.execute(
            select(
                ReconciliationSession.period_month,
                ReconciliationSession.period_year,
                GSTR2BRecord.supplier_gstin,
                GSTR2BRecord.invoice_number_normalized,
                GSTR2BRecord.document_type,
                GSTR2BRecord.taxable_value,
            )
            .join(ReconciliationSession, ReconciliationSession.id == GSTR2BRecord.session_id)
            .where(
                ReconciliationSession.client_id == session.client_id,
                ReconciliationSession.tenant_id == session.tenant_id,
                period < current,
            )
        )
    ).all()
    reported_in: dict[tuple[str, str, str], list[int]] = {}
    for m, y, gstin, number, doc_type, taxable in between:
        reported_in.setdefault(record_key(gstin, number, doc_type, taxable), []).append(_period_index(m, y))

    items: list[CarryMatch] = []
    for session_id, pr in rows:
        month, year = periods[session_id]
        key = record_key(pr.supplier_gstin, pr.invoice_number_normalized, pr.document_type, pr.taxable_value)
        origin = _period_index(month, year)
        if any(origin < p < current for p in reported_in.get(key, [])):
            continue  # reported (and handled) in an intermediate month
        items.append(CarryMatch(
            origin_session_id=str(session_id),
            origin_month=month,
            origin_year=year,
            invoice_number=pr.invoice_number,
            invoice_date=pr.invoice_date,
            supplier_gstin=pr.supplier_gstin,
            supplier_name=pr.supplier_name,
            taxable_value=pr.taxable_value,
            total_tax=pr.total_tax,
            key=key,
        ))
    return items


async def _build(db: AsyncSession, session: ReconciliationSession) -> ImsActionList:
    rows = (
        await db.execute(
            select(MatchResult)
            .options(selectinload(MatchResult.gstr2b_record))
            .where(
                MatchResult.session_id == session.id,
                MatchResult.tenant_id == session.tenant_id,
                MatchResult.gstr2b_record_id.is_not(None),
            )
        )
    ).scalars().all()

    carry_items = await _carry_items(db, session)
    by_key = {c.key: c for c in carry_items}

    current_keys: dict[tuple[str, str, str], str] = {}
    items: list[ImsItem] = []
    for m in rows:
        g = m.gstr2b_record
        key = record_key(g.supplier_gstin, g.invoice_number_normalized, g.document_type, g.taxable_value)
        current_keys.setdefault(key, str(g.id))
        engine_status = m.original_status or m.match_status
        carry = by_key.get(key) if engine_status == MatchStatus.GSTR2B_ONLY else None
        rec = recommend(
            match_status=m.match_status,
            engine_status=engine_status,
            reverse_charge=g.reverse_charge,
            is_credit_note=is_credit_note(g.invoice_number_normalized, g.document_type, g.taxable_value),
            itc_availability=g.itc_availability,
            override_action=g.ims_action,
            override_note=g.ims_note,
            carry=carry,
        )
        items.append(ImsItem(
            gstr2b_record_id=g.id,
            supplier_gstin=g.supplier_gstin,
            supplier_name=g.supplier_name,
            invoice_number=g.invoice_number,
            invoice_date=g.invoice_date,
            document_type=g.document_type,
            taxable_value=g.taxable_value,
            total_tax=g.total_tax,
            reverse_charge=g.reverse_charge,
            action=rec.action,
            recommended_action=rec.recommended_action,
            source=rec.source,
            reason=rec.reason,
            warnings=rec.warnings,
            override_action=g.ims_action,
            override_note=g.ims_note,
            override_at=g.ims_updated_at,
        ))
    order = {"reject": 0, "pending": 1, "not_in_ims": 2, "accept": 3}
    items.sort(key=lambda i: (order.get(i.action, 9), i.supplier_gstin, i.invoice_number))

    carry_status = carry_forward_status(
        carry_items, current_keys, current_month=session.period_month, current_year=session.period_year,
        today=datetime.now(timezone.utc).date(),
    )
    return ImsActionList(
        period_label=period_label(session.period_month, session.period_year),
        client_name=session.client_name,
        client_gstin=session.client_gstin,
        summary=ImsSummary(**summarise([i.action for i in items])),
        items=items,
        carry_forward=[
            CarryForwardItem(
                origin_session_id=UUID(c.item.origin_session_id),
                origin_period=period_label(c.item.origin_month, c.item.origin_year),
                supplier_gstin=c.item.supplier_gstin,
                supplier_name=c.item.supplier_name,
                invoice_number=c.item.invoice_number,
                invoice_date=c.item.invoice_date,
                taxable_value=c.item.taxable_value,
                total_tax=c.item.total_tax,
                months_outstanding=c.months_outstanding,
                status=c.status,
                found_record_id=UUID(c.found_record_id) if c.found_record_id else None,
                itc_deadline=c.deadline,
                days_to_deadline=c.days_to_deadline,
                deadline_status=c.deadline_status,
            )
            for c in carry_status
        ],
    )


@router.get("/sessions/{session_id}", response_model=ImsActionList, summary="IMS action list for a session")
async def get_ims_actions(
    session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ImsActionList:
    """Recommended IMS action (accept / reject / pending) for every GSTR-2B record, with the
    reason, plus the client's open items from earlier months. Nothing is sent to the portal."""
    session = await get_session_or_404(db, session_id, current_user.tenant_id)
    return await _build(db, session)


@router.patch("/records/{record_id}", response_model=ImsItem, summary="Set or clear the IMS action for a record")
async def set_ims_action(
    record_id: UUID,
    payload: ImsOverrideRequest,
    current_user: Annotated[User, Depends(require_reviewer_or_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> ImsItem:
    record = (
        await db.execute(
            select(GSTR2BRecord).where(GSTR2BRecord.id == record_id, GSTR2BRecord.tenant_id == current_user.tenant_id)
        )
    ).scalar_one_or_none()
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="GSTR-2B record not found")
    session = await get_session_or_404(db, record.session_id, current_user.tenant_id)
    ensure_editable(session)

    old = {"action": record.ims_action, "note": record.ims_note}
    record.ims_action = payload.action
    record.ims_note = ((payload.note or "").strip() or None) if payload.action else None
    record.ims_updated_by = current_user.id
    record.ims_updated_at = datetime.now(timezone.utc)
    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.IMS_ACTION_SET,
        entity_type="GSTR2BRecord",
        entity_id=record.id,
        session_id=session.id,
        old_value=old,
        new_value={"action": record.ims_action, "note": record.ims_note, "invoice": record.invoice_number},
        ip_address=client_ip(request),
    )
    await db.commit()

    result = await _build(db, session)
    return next(i for i in result.items if i.gstr2b_record_id == record.id)


@router.get("/sessions/{session_id}/download", summary="Download the IMS action list (.xlsx)")
async def download_ims_actions(
    session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
):
    session = await get_session_or_404(db, session_id, current_user.tenant_id)
    data_model = await _build(db, session)
    data = await asyncio.to_thread(build_ims_workbook, data_model)
    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.REPORT_GENERATED,
        entity_type="ImsActionList",
        session_id=session.id,
        new_value={"format": "xlsx", "records": len(data_model.items), "size_bytes": len(data)},
        ip_address=client_ip(request),
    )
    await db.commit()
    slug = re.sub(r"[^A-Za-z0-9]+", "_", session.client_name or "").strip("_")[:40]
    filename = f"IMS_Actions_{slug + '_' if slug else ''}{session.period_year}_{session.period_month:02d}.xlsx"
    return StreamingResponse(
        BytesIO(data),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"},
    )

