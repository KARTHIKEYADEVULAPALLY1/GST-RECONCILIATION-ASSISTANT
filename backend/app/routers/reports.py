"""Report generation router for exporting styled Excel reconciliation workbooks."""

from datetime import datetime, timezone
from io import BytesIO
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.dependencies.auth import get_current_user
from app.models.audit import AuditAction
from app.models.reconciliation import MatchResult, ReconciliationSession
from app.models.user import User
from app.routers.reconciliations import get_session_summary
from app.schemas.report import ReportGenerateRequest, ReportJobResponse
from app.services.audit_service import write_audit_log
from app.services.reporting.excel_generator import generate_reconciliation_report

router = APIRouter()

# In-memory storage for synchronously generated reports
_report_cache: dict[UUID, bytes] = {}


async def _generate_bytes_for_session(
    session: ReconciliationSession,
    user: User,
    db: AsyncSession,
) -> bytes:
    """Helper to query records and produce Excel bytes."""
    summary_obj = await get_session_summary(session.id, user, db)
    summary_dict = summary_obj.model_dump()

    stmt = (
        select(MatchResult)
        .options(
            selectinload(MatchResult.pr_record),
            selectinload(MatchResult.gstr2b_record),
        )
        .where(
            MatchResult.session_id == session.id,
            MatchResult.tenant_id == user.tenant_id,
        )
        .order_by(MatchResult.created_at.asc())
    )
    result = await db.execute(stmt)
    matches = result.scalars().all()

    match_dicts: list[dict] = []
    for m in matches:
        pr_dict = None
        if m.pr_record:
            pr_dict = {
                "supplier_gstin": m.pr_record.supplier_gstin,
                "supplier_name": m.pr_record.supplier_name,
                "invoice_number": m.pr_record.invoice_number,
                "invoice_date": m.pr_record.invoice_date,
                "taxable_value": m.pr_record.taxable_value,
                "total_tax": m.pr_record.total_tax,
            }

        gstr_dict = None
        if m.gstr2b_record:
            gstr_dict = {
                "supplier_gstin": m.gstr2b_record.supplier_gstin,
                "supplier_name": m.gstr2b_record.supplier_name,
                "invoice_number": m.gstr2b_record.invoice_number,
                "invoice_date": m.gstr2b_record.invoice_date,
                "taxable_value": m.gstr2b_record.taxable_value,
                "total_tax": m.gstr2b_record.total_tax,
            }

        match_dicts.append({
            "match_status": m.match_status.value,
            "taxable_diff": m.taxable_diff,
            "tax_diff": m.tax_diff,
            "mismatch_reason": m.mismatch_reason,
            "reviewer_note": m.reviewer_note,
            "pr_record": pr_dict,
            "gstr2b_record": gstr_dict,
        })

    period_str = f"{session.period_month:02d}/{session.period_year}"
    return generate_reconciliation_report(
        session_name=session.name,
        summary=summary_dict,
        match_results=match_dicts,
        period=period_str,
    )


@router.post("/sessions/{session_id}/generate", response_model=ReportJobResponse, summary="Generate Excel report")
async def generate_report(
    session_id: UUID,
    payload: ReportGenerateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> ReportJobResponse:
    """Synchronously generate styled Excel reconciliation report and cache in memory."""
    stmt = select(ReconciliationSession).where(
        ReconciliationSession.id == session_id,
        ReconciliationSession.tenant_id == current_user.tenant_id,
    )
    result = await db.execute(stmt)
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reconciliation session not found")

    report_bytes = await _generate_bytes_for_session(session, current_user, db)
    _report_cache[session.id] = report_bytes

    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.REPORT_GENERATED,
        entity_type="Report",
        session_id=session.id,
        new_value={"format": "xlsx", "size_bytes": len(report_bytes)},
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()

    return ReportJobResponse(
        job_id=session.id,
        session_id=session.id,
        status="ready",
        created_at=datetime.now(timezone.utc),
        download_url=f"/api/reports/sessions/{session.id}/download",
    )


@router.get("/sessions/{session_id}/download", summary="Download Excel report")
async def download_report(
    session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Stream generated Excel reconciliation file as browser download attachment."""
    stmt = select(ReconciliationSession).where(
        ReconciliationSession.id == session_id,
        ReconciliationSession.tenant_id == current_user.tenant_id,
    )
    result = await db.execute(stmt)
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reconciliation session not found")

    report_bytes = _report_cache.get(session.id)
    if not report_bytes:
        # Generate on demand if not cached
        report_bytes = await _generate_bytes_for_session(session, current_user, db)
        _report_cache[session.id] = report_bytes

    safe_name = f"Reconciliation_{session.period_year}_{session.period_month:02d}.xlsx"
    return StreamingResponse(
        BytesIO(report_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}"',
        },
    )
