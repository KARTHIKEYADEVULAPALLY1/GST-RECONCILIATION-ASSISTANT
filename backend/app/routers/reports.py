"""Report generation router: styled Excel reconciliation workbooks.

Reports are generated on demand for every download, so they always reflect the latest
review decisions (an earlier version cached workbooks in process memory, which served
stale data after reviews and grew without bound).
"""

import asyncio
from datetime import datetime, timezone
import re
from io import BytesIO
from decimal import Decimal
from typing import Annotated, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.dependencies.auth import get_current_user
from app.models.audit import AuditAction
from app.models.reconciliation import MatchResult, ReconciliationSession, category_for_status
from app.models.tenant import Tenant
from app.models.user import User
from app.schemas.report import (
    ALL_REPORT_SECTIONS,
    ReportGenerateRequest,
    ReportJobResponse,
    ReportSection,
    SupplierFollowUpItemOut,
    SupplierFollowUpList,
    SupplierFollowUpOut,
)
from app.services.audit_service import client_ip, write_audit_log
from app.services.reporting.excel_generator import generate_reconciliation_report
from app.services.reporting.supplier_followup import build_followup_workbook, build_followups, email_text
from app.services.session_service import compute_session_summary, get_session_or_404

router = APIRouter()

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_RECORD_FIELDS = (
    "supplier_gstin", "supplier_name", "invoice_number", "invoice_date", "taxable_value",
    "igst", "cgst", "sgst", "cess", "total_tax",
)


def _record_dict(record, extra: tuple[str, ...] = ()) -> Optional[dict]:
    if record is None:
        return None
    return {name: getattr(record, name, None) for name in _RECORD_FIELDS + extra}


async def _build_report(session: ReconciliationSession, user: User, db: AsyncSession, sections: list[str]) -> bytes:
    summary = await compute_session_summary(db, session.id, user.tenant_id)
    matches = (
        await db.execute(
            select(MatchResult)
            .options(selectinload(MatchResult.pr_record), selectinload(MatchResult.gstr2b_record))
            .where(MatchResult.session_id == session.id, MatchResult.tenant_id == user.tenant_id)
            .order_by(MatchResult.id)
        )
    ).scalars().all()

    rows = []
    for m in matches:
        engine_status = m.original_status or m.match_status
        rows.append({
            "category": category_for_status(engine_status),
            "match_status": m.match_status.value,
            "original_status": engine_status.value,
            "taxable_diff": m.taxable_diff,
            "tax_diff": m.tax_diff,
            "mismatch_reason": m.mismatch_reason,
            "reviewer_note": m.reviewer_note,
            "reviewed_at": m.reviewed_at,
            "pr_record": _record_dict(m.pr_record),
            "gstr2b_record": _record_dict(m.gstr2b_record, ("document_type",)),
        })
    category_rank = {"amount_mismatch": 0, "pr_only": 1, "gstr2b_only": 2, "duplicates": 3, "matched": 4}
    rows.sort(key=lambda r: (category_rank.get(r["category"], 5),
                             (r["pr_record"] or r["gstr2b_record"] or {}).get("supplier_gstin") or ""))

    meta = {
        "client": f"{session.client_name} ({session.client_gstin})" if session.client_gstin else session.client_name,
        "status": session.status.value.replace("_", " ").title(),
        "tolerance": session.match_tolerance,
        "generated_by": user.email,
    }
    # openpyxl is CPU-bound; keep the event loop responsive for other requests.
    return await asyncio.to_thread(
        generate_reconciliation_report,
        session_name=session.name,
        summary=summary.model_dump(),
        match_results=rows,
        period=f"{session.period_month:02d}/{session.period_year}",
        sections=sections,
        meta=meta,
    )


def _download_url(session_id: UUID, sections: Optional[list[str]]) -> str:
    url = f"/api/reports/sessions/{session_id}/download"
    if sections is None:
        return url
    if not sections:
        return f"{url}?include_sections=false"
    return url + "?" + "&".join(f"sections={s}" for s in sections)


@router.post("/sessions/{session_id}/generate", response_model=ReportJobResponse, summary="Prepare Excel report")
async def generate_report(
    session_id: UUID,
    payload: ReportGenerateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ReportJobResponse:
    """Validate the request and return the download URL for the selected sections.

    The workbook itself is produced (and audited) when the download URL is fetched.
    """
    session = await get_session_or_404(db, session_id, current_user.tenant_id)
    sections = list(payload.sections) if payload.sections is not None else None
    return ReportJobResponse(
        job_id=session.id,
        session_id=session.id,
        status="ready",
        created_at=datetime.now(timezone.utc),
        download_url=_download_url(session.id, sections),
    )


@router.get("/sessions/{session_id}/download", summary="Download Excel report")
async def download_report(
    session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
    sections: Annotated[Optional[list[ReportSection]], Query()] = None,
    include_sections: bool = Query(
        True,
        description="When false and sections is omitted, include only Summary and All Records",
    ),
):
    """Generate the workbook for the session's current state and stream it as an attachment."""
    session = await get_session_or_404(db, session_id, current_user.tenant_id)
    selected = list(sections) if sections else (list(ALL_REPORT_SECTIONS) if include_sections else [])
    report_bytes = await _build_report(session, current_user, db, selected)

    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.REPORT_GENERATED,
        entity_type="Report",
        session_id=session.id,
        new_value={"format": "xlsx", "size_bytes": len(report_bytes), "sections": selected},
        ip_address=client_ip(request),
    )
    await db.commit()

    client_slug = re.sub(r"[^A-Za-z0-9]+", "_", session.client_name or "").strip("_")[:40]
    filename = (
        f"GST_Reconciliation_{client_slug + '_' if client_slug else ''}"
        f"{session.period_year}_{session.period_month:02d}.xlsx"
    )
    return StreamingResponse(
        BytesIO(report_bytes),
        media_type=XLSX_MEDIA_TYPE,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


# ─── Supplier follow-up statements ──────────────────────────────────────────────────────

_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December")


async def _followup_context(session: ReconciliationSession, user: User, db: AsyncSession):
    matches = (
        await db.execute(
            select(MatchResult)
            .options(selectinload(MatchResult.pr_record), selectinload(MatchResult.gstr2b_record))
            .where(MatchResult.session_id == session.id, MatchResult.tenant_id == user.tenant_id)
        )
    ).scalars().all()
    firm = (await db.execute(select(Tenant.name).where(Tenant.id == user.tenant_id))).scalar_one()
    meta = {
        "client_name": session.client_name or "our client",
        "client_gstin": session.client_gstin,
        "period_label": f"{_MONTHS[session.period_month - 1]} {session.period_year}",
        "firm_name": firm,
    }
    return build_followups(matches), meta


@router.get(
    "/sessions/{session_id}/supplier-followups",
    response_model=SupplierFollowUpList,
    summary="Open items to raise with each supplier",
)
async def list_supplier_followups(
    session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SupplierFollowUpList:
    """Per supplier: documents missing from GSTR-2B, reported with different values, or not in
    the books, plus a ready-to-send email text. Items a reviewer accepted are left out."""
    session = await get_session_or_404(db, session_id, current_user.tenant_id)
    suppliers, meta = await _followup_context(session, current_user, db)
    out = []
    for s in suppliers:
        subject, body = email_text(
            s, client_name=meta["client_name"], client_gstin=meta["client_gstin"],
            period_label=meta["period_label"], firm_name=meta["firm_name"],
        )
        out.append(SupplierFollowUpOut(
            supplier_gstin=s.supplier_gstin,
            supplier_name=s.supplier_name,
            missing_in_2b=s.count("missing_in_2b"),
            value_mismatch=s.count("value_mismatch"),
            not_in_books=s.count("not_in_books"),
            tax_at_stake=s.total_tax_at_stake.quantize(Decimal("0.01")),
            email_subject=subject,
            email_body=body,
            items=[SupplierFollowUpItemOut(**i.__dict__) for i in s.items],
        ))
    return SupplierFollowUpList(
        client_name=session.client_name,
        client_gstin=session.client_gstin,
        period_label=meta["period_label"],
        suppliers=out,
    )


@router.get("/sessions/{session_id}/supplier-followups/download", summary="Download supplier follow-up workbook")
async def download_supplier_followups(
    session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
    gstin: Optional[str] = Query(None, max_length=15, description="Only this supplier (one sheet)"),
):
    """Excel workbook: an index plus one sheet per supplier (or just the one supplier)."""
    session = await get_session_or_404(db, session_id, current_user.tenant_id)
    suppliers, meta = await _followup_context(session, current_user, db)
    if gstin:
        wanted = gstin.strip().upper()
        suppliers = [s for s in suppliers if s.supplier_gstin == wanted]
        if not suppliers:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No open items for this supplier")

    data = await asyncio.to_thread(build_followup_workbook, suppliers, meta)
    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.REPORT_GENERATED,
        entity_type="SupplierFollowUp",
        session_id=session.id,
        new_value={"format": "xlsx", "suppliers": len(suppliers), "gstin": gstin, "size_bytes": len(data)},
        ip_address=client_ip(request),
    )
    await db.commit()

    client_slug = re.sub(r"[^A-Za-z0-9]+", "_", session.client_name or "").strip("_")[:40]
    scope = f"_{suppliers[0].supplier_gstin}" if gstin else ""
    filename = (
        f"Supplier_Followup_{client_slug + '_' if client_slug else ''}"
        f"{session.period_year}_{session.period_month:02d}{scope}.xlsx"
    )
    return StreamingResponse(
        BytesIO(data),
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"},
    )
