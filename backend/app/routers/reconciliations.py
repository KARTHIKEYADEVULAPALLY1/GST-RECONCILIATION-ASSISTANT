"""Reconciliation sessions: creation, file uploads, matching, results, summary and sign-off."""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import PurePath
from types import SimpleNamespace
from typing import Annotated, Any, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from sqlalchemy import delete, func, insert, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.database import get_db
from app.dependencies.auth import get_current_user, require_admin, require_reviewer_or_admin
from app.models.audit import AuditAction
from app.models.client import Client
from app.models.reconciliation import (
    GSTR2BRecord,
    MatchResult,
    PRRecord,
    ReconciliationSession,
    SessionStatus,
)
from app.models.user import User, UserRole
from app.schemas.reconciliation import (
    CompleteSessionRequest,
    ImportRowError,
    MatchResultResponse,
    PaginatedMatchResults,
    PaginatedSessions,
    SessionCreate,
    SessionDashboardStats,
    SessionResponse,
    SessionSummary,
    UploadResponse,
    ValidationIssue,
    ValidationPreviewResponse,
)
from app.routers.clients import get_client_or_404
from app.services.audit_service import client_ip, write_audit_log
from app.services.ingestion.parser import (
    SUPPORTED_EXTENSIONS,
    EmptyFileError,
    FileTooLargeError,
    ParseResult,
    UnsupportedFileFormatError,
    parse_gstr2b_file,
    parse_pr_file,
)
from app.services.ingestion.validator import validate_gstr2b_records, validate_pr_records
from app.services.matching.classifier import add_mismatch_context
from app.services.matching.engine import MatchInput, ReconciliationEngine
from app.services.session_service import (
    category_filter,
    compute_session_summary,
    ensure_editable,
    exceptions_first_order,
    get_session_or_404,
    page_count,
)

router = APIRouter()

MAX_STORED_IMPORT_ERRORS = 500
MAX_RETURNED_IMPORT_ERRORS = 500
_READ_CHUNK = 1024 * 1024


async def _bulk_insert(
    db: AsyncSession,
    model: Any,
    rows: list[dict[str, Any]],
    *,
    batch_size: Optional[int] = None,
) -> None:
    """Insert rows in configurable bounded chunks to stay below DB bind-parameter limits."""
    step = max(1, batch_size if batch_size is not None else settings.DB_INSERT_BATCH_SIZE)
    for start in range(0, len(rows), step):
        await db.execute(insert(model), rows[start : start + step])


# ─── Sessions ───────────────────────────────────────────────────────────────────────────

@router.post("/sessions", response_model=SessionResponse, status_code=status.HTTP_201_CREATED, summary="Create reconciliation session")
async def create_session(
    payload: SessionCreate,
    current_user: Annotated[User, Depends(require_reviewer_or_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> SessionResponse:
    """Create a monthly reconciliation session for one of the firm's clients (one per client per month)."""
    client = await get_client_or_404(db, payload.client_id, current_user.tenant_id)
    if not client.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Client '{client.name}' is archived. Restore it before starting a new session.",
        )
    existing = await db.execute(
        select(ReconciliationSession.id).where(
            ReconciliationSession.client_id == client.id,
            ReconciliationSession.period_month == payload.period_month,
            ReconciliationSession.period_year == payload.period_year,
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"A reconciliation session for {client.name} for "
                f"{payload.period_month:02d}/{payload.period_year} already exists"
            ),
        )

    session = ReconciliationSession(
        tenant_id=current_user.tenant_id,
        client_id=client.id,
        period_month=payload.period_month,
        period_year=payload.period_year,
        name=payload.name,
        status=SessionStatus.DRAFT,
        created_by=current_user.id,
    )
    db.add(session)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Session for this period already exists") from None

    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.SESSION_CREATED,
        entity_type="ReconciliationSession",
        entity_id=session.id,
        session_id=session.id,
        new_value={
            "name": session.name,
            "period": f"{session.period_month:02d}/{session.period_year}",
            "client": client.name,
            "client_gstin": client.gstin,
        },
        ip_address=client_ip(request),
    )
    await db.commit()
    session = await get_session_or_404(db, session.id, current_user.tenant_id)
    return SessionResponse.model_validate(session)


async def _compute_session_dashboard_stats(
    db: AsyncSession,
    tenant_id: UUID,
    client_id: Optional[UUID] = None,
) -> SessionDashboardStats:
    """Compute exact session status totals via a single SQL GROUP BY without loading rows."""
    scope = [ReconciliationSession.tenant_id == tenant_id]
    if client_id is not None:
        scope.append(ReconciliationSession.client_id == client_id)

    rows = (
        await db.execute(
            select(ReconciliationSession.status, func.count(ReconciliationSession.id))
            .where(*scope)
            .group_by(ReconciliationSession.status)
        )
    ).all()

    counts: dict[SessionStatus, int] = {status_val: count for status_val, count in rows}
    draft = counts.get(SessionStatus.DRAFT, 0)
    files_uploaded = counts.get(SessionStatus.FILES_UPLOADED, 0)
    matching_in_progress = counts.get(SessionStatus.MATCHING_IN_PROGRESS, 0)
    review_pending = counts.get(SessionStatus.REVIEW_PENDING, 0)
    completed = counts.get(SessionStatus.COMPLETED, 0)
    return SessionDashboardStats(
        total=sum(counts.values()),
        draft=draft,
        files_uploaded=files_uploaded,
        matching_in_progress=matching_in_progress,
        review_pending=review_pending,
        completed=completed,
        ready_to_match=files_uploaded + matching_in_progress,
    )


@router.get("/sessions/stats", response_model=SessionDashboardStats, summary="Aggregate dashboard session KPIs")
async def get_session_dashboard_stats(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    client_id: Optional[UUID] = Query(None, description="Only count sessions for this client"),
) -> SessionDashboardStats:
    """Return accurate tenant-scoped session counts across all pages using SQL aggregation."""
    return await _compute_session_dashboard_stats(db, current_user.tenant_id, client_id=client_id)


@router.get("/sessions", response_model=PaginatedSessions, summary="List sessions")
async def list_sessions(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    client_id: Optional[UUID] = Query(None, description="Only sessions for this client"),
    search: Optional[str] = Query(None, max_length=100, description="Search session name, client name, or client GSTIN"),
) -> PaginatedSessions:
    """Paginated reconciliation sessions for the tenant, newest period first."""
    scope = [ReconciliationSession.tenant_id == current_user.tenant_id]
    if client_id is not None:
        scope.append(ReconciliationSession.client_id == client_id)

    base_query = select(ReconciliationSession).where(*scope)
    if search and search.strip():
        escaped = search.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        term = f"%{escaped}%"
        base_query = base_query.join(
            Client,
            (Client.id == ReconciliationSession.client_id) & (Client.tenant_id == current_user.tenant_id),
        ).where(
            or_(
                func.lower(ReconciliationSession.name).like(term, escape="\\"),
                func.lower(Client.name).like(term, escape="\\"),
                func.lower(Client.gstin).like(term, escape="\\"),
            )
        )

    total = (await db.execute(select(func.count()).select_from(base_query.subquery()))).scalar_one()
    sessions = (
        await db.execute(
            base_query.order_by(
                ReconciliationSession.period_year.desc(),
                ReconciliationSession.period_month.desc(),
                ReconciliationSession.id,
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    stats = await _compute_session_dashboard_stats(db, current_user.tenant_id, client_id=client_id)
    return PaginatedSessions(
        items=[SessionResponse.model_validate(s) for s in sessions],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=page_count(total, page_size),
        stats=stats,
    )


@router.get("/sessions/{session_id}", response_model=SessionResponse, summary="Get session details")
async def get_session(
    session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SessionResponse:
    """Retrieve a single reconciliation session by ID."""
    return SessionResponse.model_validate(await get_session_or_404(db, session_id, current_user.tenant_id))


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete draft session")
async def delete_session(
    session_id: UUID,
    current_user: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
):
    """Delete a session that has not been matched yet (Admin only). The deletion is audited."""
    session = await get_session_or_404(db, session_id, current_user.tenant_id)
    if session.legal_hold:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This session is on legal hold and can't be deleted. Release the hold first (Data retention).",
        )
    if session.status not in (SessionStatus.DRAFT, SessionStatus.FILES_UPLOADED):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Cannot delete session in status '{session.status.value}'. "
                "Only DRAFT or FILES_UPLOADED sessions can be deleted."
            ),
        )
    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.SESSION_DELETED,
        entity_type="ReconciliationSession",
        entity_id=session.id,
        old_value={"name": session.name, "period": f"{session.period_month:02d}/{session.period_year}"},
        ip_address=client_ip(request),
    )
    await db.delete(session)
    await db.commit()
    return None


# ─── Uploads ────────────────────────────────────────────────────────────────────────────

async def _read_upload(file: UploadFile) -> tuple[bytes, str]:
    """Validate the extension and read at most MAX_UPLOAD_SIZE_MB without buffering more."""
    filename = PurePath((file.filename or "").replace("\\", "/")).name or "upload"
    if not filename.lower().endswith(SUPPORTED_EXTENSIONS):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type for '{filename}'. Upload an .xlsx or .csv file.",
        )
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    chunks: list[bytes] = []
    size = 0
    while chunk := await file.read(_READ_CHUNK):
        size += len(chunk)
        if size > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"File exceeds the {settings.MAX_UPLOAD_SIZE_MB} MB upload limit",
            )
        chunks.append(chunk)
    return b"".join(chunks), filename[:255]


def _parse_or_400(parser, file_bytes: bytes, filename: str) -> ParseResult:
    try:
        return parser(file_bytes, filename)
    except FileTooLargeError as err:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail=str(err)) from err
    except (UnsupportedFileFormatError, EmptyFileError, ValueError) as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err


async def _invalidate_matching(db: AsyncSession, session: ReconciliationSession) -> None:
    """Re-uploading either file makes earlier match results meaningless: drop them."""
    await db.execute(
        delete(MatchResult).where(
            MatchResult.session_id == session.id,
            MatchResult.tenant_id == session.tenant_id,
        )
    )
    session.match_tolerance = None
    session.completed_at = None


def _refresh_upload_status(session: ReconciliationSession) -> None:
    has_pr = bool(session.pr_record_count)
    has_2b = bool(session.gstr2b_record_count)
    session.status = SessionStatus.FILES_UPLOADED if (has_pr and has_2b) else SessionStatus.DRAFT


def _upload_response(session: ReconciliationSession, result: ParseResult) -> UploadResponse:
    base = SessionResponse.model_validate(session).model_dump()
    errors = [ImportRowError(**e.as_dict()) for e in result.errors[:MAX_RETURNED_IMPORT_ERRORS]]
    return UploadResponse(
        **base,
        total_rows=result.total_rows,
        imported_count=len(result.records),
        rejected_row_count=result.rejected_row_count,
        skipped_rows=result.skipped_rows,
        errors=errors,
        errors_truncated=len(result.errors) > MAX_RETURNED_IMPORT_ERRORS,
        sheets_used=result.sheets_used,
        notices=result.notices,
    )


async def _handle_upload(
    *,
    kind: str,
    session_id: UUID,
    file: UploadFile,
    current_user: User,
    db: AsyncSession,
    request: Request,
) -> UploadResponse:
    session = await get_session_or_404(db, session_id, current_user.tenant_id, for_update=True)
    ensure_editable(session)

    file_bytes, filename = await _read_upload(file)
    is_pr = kind == "pr"
    result = await asyncio.to_thread(_parse_or_400, parse_pr_file if is_pr else parse_gstr2b_file, file_bytes, filename)
    # Free the raw upload buffer before DB persistence.
    del file_bytes

    if not is_pr:
        client_gstin = session.client.gstin if session.client else None
        if result.recipient_gstin and client_gstin and result.recipient_gstin != client_gstin:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"This GSTR-2B belongs to GSTIN {result.recipient_gstin}, but this session is for "
                    f"{session.client.name} ({client_gstin}). Check that you picked the right client and file."
                ),
            )
        if result.recipient_gstin and client_gstin:
            result.notices.insert(0, f"Verified: statement is for the client's GSTIN {client_gstin}")
        elif client_gstin:
            result.notices.insert(
                0, f"Could not confirm the client GSTIN {client_gstin}: the file does not state the taxpayer GSTIN"
            )
        elif result.recipient_gstin:
            result.notices.insert(
                0,
                f"Statement is for GSTIN {result.recipient_gstin}; add it to the client's details so "
                "future uploads are checked",
            )

    model = PRRecord if is_pr else GSTR2BRecord
    await _invalidate_matching(db, session)
    await db.execute(delete(model).where(model.session_id == session.id, model.tenant_id == current_user.tenant_id))

    if result.records:
        # Chunked bulk INSERT (executemany) — keeps bind params and memory bounded on large files.
        rows: list[dict[str, Any]] = [
            {**r, "session_id": session.id, "tenant_id": current_user.tenant_id} for r in result.records
        ]
        await _bulk_insert(db, model, rows)

    stored_errors = [e.as_dict() for e in result.errors[:MAX_STORED_IMPORT_ERRORS]]
    if is_pr:
        session.pr_filename = filename
        session.pr_record_count = len(result.records)
        session.pr_import_errors = stored_errors
    else:
        session.gstr2b_filename = filename
        session.gstr2b_record_count = len(result.records)
        session.gstr2b_import_errors = stored_errors
    _refresh_upload_status(session)

    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.FILE_UPLOADED,
        entity_type="PRRecord" if is_pr else "GSTR2BRecord",
        session_id=session.id,
        new_value={
            "filename": filename,
            "total_rows": result.total_rows,
            "records_count": len(result.records),
            "rejected_rows": result.rejected_row_count,
            "errors_count": len(result.errors),
            "sheets": result.sheets_used,
        },
        ip_address=client_ip(request),
    )
    await db.commit()
    await db.refresh(session)
    return _upload_response(session, result)


@router.post("/sessions/{session_id}/upload/pr", response_model=UploadResponse, summary="Upload Purchase Register")
async def upload_pr(
    session_id: UUID,
    current_user: Annotated[User, Depends(require_reviewer_or_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
    file: UploadFile = File(...),
) -> UploadResponse:
    """Upload and parse the client's Purchase Register. Replaces any earlier PR upload and
    clears previous match results. Rows that cannot be imported are returned in ``errors``."""
    return await _handle_upload(kind="pr", session_id=session_id, file=file, current_user=current_user, db=db, request=request)


@router.post("/sessions/{session_id}/upload/gstr2b", response_model=UploadResponse, summary="Upload GSTR-2B file")
async def upload_gstr2b(
    session_id: UUID,
    current_user: Annotated[User, Depends(require_reviewer_or_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
    file: UploadFile = File(...),
) -> UploadResponse:
    """Upload a GSTR-2B statement (portal Excel export or flat .xlsx/.csv)."""
    return await _handle_upload(kind="gstr2b", session_id=session_id, file=file, current_user=current_user, db=db, request=request)


@router.get("/sessions/{session_id}/validation-preview", response_model=ValidationPreviewResponse, summary="Preview import errors and validation warnings")
async def validation_preview(
    session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ValidationPreviewResponse:
    """Rows rejected at import plus cross-record checks (duplicates, tax-head and total checks)."""
    session = await get_session_or_404(db, session_id, current_user.tenant_id)

    pr_cols = (
        PRRecord.row_number, PRRecord.supplier_gstin, PRRecord.invoice_number,
        PRRecord.invoice_number_normalized, PRRecord.invoice_date, PRRecord.document_type,
        PRRecord.taxable_value, PRRecord.igst, PRRecord.cgst, PRRecord.sgst, PRRecord.cess, PRRecord.total_tax,
    )
    gstr_cols = (
        GSTR2BRecord.row_number, GSTR2BRecord.supplier_gstin, GSTR2BRecord.invoice_number,
        GSTR2BRecord.invoice_number_normalized, GSTR2BRecord.invoice_date, GSTR2BRecord.document_type,
        GSTR2BRecord.itc_availability, GSTR2BRecord.taxable_value, GSTR2BRecord.igst, GSTR2BRecord.cgst,
        GSTR2BRecord.sgst, GSTR2BRecord.cess, GSTR2BRecord.total_tax,
    )
    pr_rows = (await db.execute(select(*pr_cols).where(PRRecord.session_id == session.id, PRRecord.tenant_id == current_user.tenant_id))).mappings().all()
    gstr_rows = (await db.execute(select(*gstr_cols).where(GSTR2BRecord.session_id == session.id, GSTR2BRecord.tenant_id == current_user.tenant_id))).mappings().all()

    pr_warnings, gstr_warnings = await asyncio.to_thread(
        lambda: (
            validate_pr_records([dict(r) for r in pr_rows]),
            validate_gstr2b_records([dict(r) for r in gstr_rows]),
        )
    )

    return ValidationPreviewResponse(
        pr_errors=[ImportRowError(**e) for e in (session.pr_import_errors or [])],
        pr_warnings=[ValidationIssue(**w.as_dict()) for w in pr_warnings],
        gstr2b_errors=[ImportRowError(**e) for e in (session.gstr2b_import_errors or [])],
        gstr2b_warnings=[ValidationIssue(**w.as_dict()) for w in gstr_warnings],
        pr_valid_count=len(pr_rows),
        gstr2b_valid_count=len(gstr_rows),
    )


# ─── Matching ───────────────────────────────────────────────────────────────────────────

def _row_to_input(r: dict[str, Any]) -> MatchInput:
    return MatchInput(
        id=str(r["id"]),
        supplier_gstin=r["supplier_gstin"],
        invoice_number_normalized=r["invoice_number_normalized"],
        taxable_value=r["taxable_value"],
        total_tax=r["total_tax"],
        document_type=r.get("document_type"),
        reverse_charge=bool(r.get("reverse_charge", False)),
        igst=r.get("igst"),
        cgst=r.get("cgst"),
        sgst=r.get("sgst"),
        cess=r.get("cess"),
        invoice_date=r.get("invoice_date"),
    )


def _compute_match_rows_sync(
    pr_rows: list[dict[str, Any]],
    gstr_rows: list[dict[str, Any]],
    *,
    tolerance: Decimal,
    session_id: UUID,
    tenant_id: UUID,
) -> list[dict[str, Any]]:
    """Run deterministic Level-1 matching and construct DB row dicts off the event loop."""
    pr_inputs = [_row_to_input(r) for r in pr_rows]
    gstr_inputs = [_row_to_input(r) for r in gstr_rows]
    outputs = ReconciliationEngine(tolerance=tolerance).run(pr_inputs, gstr_inputs)
    gstr_by_id = {str(r["id"]): SimpleNamespace(**r) for r in gstr_rows}
    return [
        {
            "session_id": session_id,
            "tenant_id": tenant_id,
            "pr_record_id": UUID(o.pr_record_id) if o.pr_record_id else None,
            "gstr2b_record_id": UUID(o.gstr2b_record_id) if o.gstr2b_record_id else None,
            "match_status": o.match_status,
            "original_status": o.match_status,
            "taxable_diff": o.taxable_diff,
            "tax_diff": o.tax_diff,
            "mismatch_reason": add_mismatch_context(
                o.mismatch_reason, gstr_by_id.get(o.gstr2b_record_id) if o.gstr2b_record_id else None
            ),
        }
        for o in outputs
    ]


@router.post("/sessions/{session_id}/run-matching", response_model=SessionSummary, summary="Run automated matching engine")
async def run_matching(
    session_id: UUID,
    current_user: Annotated[User, Depends(require_reviewer_or_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
    tolerance: Decimal = Query(
        Decimal("0.00"),
        ge=Decimal("0.00"),
        description="Allowed rupee difference per amount (taxable value and total tax), e.g. 1.00 for round-off",
    ),
) -> SessionSummary:
    """Execute deterministic Level-1 matching. Re-running replaces earlier results and reviews."""
    if tolerance > settings.MAX_MATCH_TOLERANCE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Tolerance cannot exceed ₹{settings.MAX_MATCH_TOLERANCE}",
        )
    tolerance = tolerance.quantize(Decimal("0.01"))

    session = await get_session_or_404(db, session_id, current_user.tenant_id, for_update=True)
    ensure_editable(session)

    pr_stmt = select(
        PRRecord.id,
        PRRecord.supplier_gstin,
        PRRecord.invoice_number_normalized,
        PRRecord.taxable_value,
        PRRecord.total_tax,
        PRRecord.document_type,
        PRRecord.igst,
        PRRecord.cgst,
        PRRecord.sgst,
        PRRecord.cess,
        PRRecord.invoice_date,
    ).where(PRRecord.session_id == session.id, PRRecord.tenant_id == current_user.tenant_id)
    gstr_stmt = select(
        GSTR2BRecord.id,
        GSTR2BRecord.supplier_gstin,
        GSTR2BRecord.invoice_number_normalized,
        GSTR2BRecord.taxable_value,
        GSTR2BRecord.total_tax,
        GSTR2BRecord.document_type,
        GSTR2BRecord.reverse_charge,
        GSTR2BRecord.itc_availability,
        GSTR2BRecord.igst,
        GSTR2BRecord.cgst,
        GSTR2BRecord.sgst,
        GSTR2BRecord.cess,
        GSTR2BRecord.invoice_date,
    ).where(GSTR2BRecord.session_id == session.id, GSTR2BRecord.tenant_id == current_user.tenant_id)

    pr_rows = [dict(r) for r in (await db.execute(pr_stmt)).mappings().all()]
    gstr_rows = [dict(r) for r in (await db.execute(gstr_stmt)).mappings().all()]

    if not pr_rows and not gstr_rows:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot run matching: session has neither Purchase Register nor GSTR-2B records loaded",
        )

    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.MATCHING_STARTED,
        entity_type="ReconciliationSession",
        session_id=session.id,
        new_value={"tolerance": str(tolerance), "pr_records": len(pr_rows), "gstr2b_records": len(gstr_rows)},
        ip_address=client_ip(request),
    )

    match_rows = await asyncio.to_thread(
        _compute_match_rows_sync,
        pr_rows,
        gstr_rows,
        tolerance=tolerance,
        session_id=session.id,
        tenant_id=current_user.tenant_id,
    )

    await db.execute(delete(MatchResult).where(MatchResult.session_id == session.id, MatchResult.tenant_id == current_user.tenant_id))
    if match_rows:
        await _bulk_insert(db, MatchResult, match_rows)

    session.status = SessionStatus.REVIEW_PENDING
    session.match_tolerance = tolerance
    session.completed_at = None

    summary = await compute_session_summary(db, session.id, current_user.tenant_id)
    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.MATCHING_COMPLETED,
        entity_type="ReconciliationSession",
        session_id=session.id,
        new_value={
            "total_results": len(match_rows),
            "matched": summary.matched,
            "amount_mismatch": summary.amount_mismatch,
            "pr_only": summary.pr_only,
            "gstr2b_only": summary.gstr2b_only,
            "duplicates": summary.duplicates,
        },
        ip_address=client_ip(request),
    )
    await db.commit()
    return summary


@router.get("/sessions/{session_id}/results", response_model=PaginatedMatchResults, summary="List match results")
async def list_match_results(
    session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    status_filter: Optional[str] = Query(
        None,
        alias="status",
        description="Category (matched, mismatch, pr_only, gstr2b_only, duplicates, reviewed, pending) or a raw match status",
    ),
    match_status: Optional[str] = Query(None, description="Alias for status filter"),
    search: Optional[str] = Query(None, max_length=100, description="Search GSTIN, invoice number or supplier name"),
) -> PaginatedMatchResults:
    """Paginated match results (exceptions first) with their PR and GSTR-2B records."""
    await get_session_or_404(db, session_id, current_user.tenant_id)
    query = select(MatchResult).where(
        MatchResult.session_id == session_id,
        MatchResult.tenant_id == current_user.tenant_id,
    )
    clause = category_filter(status_filter or match_status)
    if clause is not None:
        query = query.where(clause)

    if search and search.strip():
        escaped = search.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        term = f"%{escaped}%"
        query = (
            query.outerjoin(PRRecord, PRRecord.id == MatchResult.pr_record_id)
            .outerjoin(GSTR2BRecord, GSTR2BRecord.id == MatchResult.gstr2b_record_id)
            .where(
                or_(
                    func.lower(PRRecord.supplier_gstin).like(term, escape="\\"),
                    func.lower(PRRecord.supplier_name).like(term, escape="\\"),
                    func.lower(PRRecord.invoice_number).like(term, escape="\\"),
                    func.lower(GSTR2BRecord.supplier_gstin).like(term, escape="\\"),
                    func.lower(GSTR2BRecord.supplier_name).like(term, escape="\\"),
                    func.lower(GSTR2BRecord.invoice_number).like(term, escape="\\"),
                )
            )
        )

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    items = (
        await db.execute(
            query.options(selectinload(MatchResult.pr_record), selectinload(MatchResult.gstr2b_record))
            .order_by(*exceptions_first_order())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()

    return PaginatedMatchResults(
        items=[MatchResultResponse.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=page_count(total, page_size),
    )


@router.get("/sessions/{session_id}/summary", response_model=SessionSummary, summary="Session summary statistics")
async def get_session_summary(
    session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SessionSummary:
    """Aggregate counts, review progress, tax exposure and reconciliation rate."""
    await get_session_or_404(db, session_id, current_user.tenant_id)
    return await compute_session_summary(db, session_id, current_user.tenant_id)


# ─── Sign-off ───────────────────────────────────────────────────────────────────────────

@router.post("/sessions/{session_id}/complete", response_model=SessionResponse, summary="Sign off (complete) a session")
async def complete_session(
    session_id: UUID,
    payload: CompleteSessionRequest,
    current_user: Annotated[User, Depends(require_reviewer_or_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> SessionResponse:
    """Mark the reconciliation as complete and lock it against further changes.

    Every exception (mismatch, PR-only, GSTR-2B-only, duplicate) must be reviewed first;
    an Administrator may override with ``force=true`` (recorded in the audit trail).
    """
    session = await get_session_or_404(db, session_id, current_user.tenant_id, for_update=True)
    if session.status != SessionStatus.REVIEW_PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Only sessions awaiting review can be completed (current status: {session.status.value})",
        )
    summary = await compute_session_summary(db, session.id, current_user.tenant_id)
    if summary.pending_review and not (payload.force and current_user.role == UserRole.ADMIN):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"{summary.pending_review} exception(s) are still unreviewed. Review them first"
                " (an Administrator can force completion)."
            ),
        )

    session.status = SessionStatus.COMPLETED
    session.completed_at = datetime.now(timezone.utc)
    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.SESSION_COMPLETED,
        entity_type="ReconciliationSession",
        entity_id=session.id,
        session_id=session.id,
        new_value={
            "forced": bool(payload.force and summary.pending_review),
            "pending_review": summary.pending_review,
            "note": payload.note,
        },
        ip_address=client_ip(request),
    )
    await db.commit()
    await db.refresh(session)
    return SessionResponse.model_validate(session)


@router.post("/sessions/{session_id}/reopen", response_model=SessionResponse, summary="Re-open a completed session")
async def reopen_session(
    session_id: UUID,
    current_user: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> SessionResponse:
    """Unlock a completed session for further review (Admin only, audited)."""
    session = await get_session_or_404(db, session_id, current_user.tenant_id, for_update=True)
    if session.status != SessionStatus.COMPLETED:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only completed sessions can be re-opened")
    session.status = SessionStatus.REVIEW_PENDING
    session.completed_at = None
    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.SESSION_REOPENED,
        entity_type="ReconciliationSession",
        entity_id=session.id,
        session_id=session.id,
        ip_address=client_ip(request),
    )
    await db.commit()
    await db.refresh(session)
    return SessionResponse.model_validate(session)
