"""Reconciliation session management, file uploads, automated matching, and summary statistics."""

from datetime import datetime, timezone
from decimal import Decimal
import math
from typing import Annotated, Optional
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.dependencies.auth import (
    get_current_user,
    require_admin,
    require_reviewer_or_admin,
)
from app.models.audit import AuditAction
from app.models.reconciliation import (
    GSTR2BRecord,
    MatchResult,
    MatchStatus,
    PRRecord,
    ReconciliationSession,
    SessionStatus,
)
from app.models.user import User
from app.schemas.reconciliation import (
    MatchResultResponse,
    PaginatedMatchResults,
    PaginatedSessions,
    SessionCreate,
    SessionResponse,
    SessionSummary,
    ValidationPreviewResponse,
)
from app.services.audit_service import write_audit_log
from app.services.ingestion.parser import (
    EmptyFileError,
    FileTooLargeError,
    UnsupportedFileFormatError,
    parse_gstr2b_file,
    parse_pr_file,
)
from app.services.ingestion.validator import (
    validate_gstr2b_records,
    validate_pr_records,
)
from app.services.matching.classifier import add_mismatch_context
from app.services.matching.engine import (
    MatchInput,
    ReconciliationEngine,
)

router = APIRouter()


@router.post("/sessions", response_model=SessionResponse, status_code=status.HTTP_201_CREATED, summary="Create reconciliation session")
async def create_session(
    payload: SessionCreate,
    current_user: Annotated[User, Depends(require_reviewer_or_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> SessionResponse:
    """Create a new monthly reconciliation session scoped to the tenant."""
    # Check uniqueness of period within tenant
    existing_query = select(ReconciliationSession).where(
        ReconciliationSession.tenant_id == current_user.tenant_id,
        ReconciliationSession.period_month == payload.period_month,
        ReconciliationSession.period_year == payload.period_year,
    )
    result = await db.execute(existing_query)
    if result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Reconciliation session for period {payload.period_month}/{payload.period_year} already exists",
        )

    session = ReconciliationSession(
        tenant_id=current_user.tenant_id,
        period_month=payload.period_month,
        period_year=payload.period_year,
        name=payload.name.strip(),
        status=SessionStatus.DRAFT,
        created_by=current_user.id,
    )
    db.add(session)
    await db.flush()

    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.SESSION_CREATED,
        entity_type="ReconciliationSession",
        entity_id=session.id,
        session_id=session.id,
        new_value={"name": session.name, "period": f"{session.period_month}/{session.period_year}"},
        ip_address=request.client.host if request.client else None,
    )

    await db.commit()
    await db.refresh(session)
    return SessionResponse.model_validate(session)


@router.get("/sessions", response_model=PaginatedSessions, summary="List sessions")
async def list_sessions(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> PaginatedSessions:
    """Retrieve paginated reconciliation sessions for the tenant."""
    base_query = select(ReconciliationSession).where(
        ReconciliationSession.tenant_id == current_user.tenant_id
    )

    count_stmt = select(func.count()).select_from(base_query.subquery())
    total_count = (await db.execute(count_stmt)).scalar() or 0

    stmt = (
        base_query.order_by(
            ReconciliationSession.period_year.desc(),
            ReconciliationSession.period_month.desc(),
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    result = await db.execute(stmt)
    sessions = result.scalars().all()

    total_pages = math.ceil(total_count / page_size) if total_count > 0 else 0

    return PaginatedSessions(
        items=[SessionResponse.model_validate(s) for s in sessions],
        total=total_count,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/sessions/{session_id}", response_model=SessionResponse, summary="Get session details")
async def get_session(
    session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SessionResponse:
    """Retrieve single reconciliation session by ID."""
    stmt = select(ReconciliationSession).where(
        ReconciliationSession.id == session_id,
        ReconciliationSession.tenant_id == current_user.tenant_id,
    )
    result = await db.execute(stmt)
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reconciliation session not found")
    return SessionResponse.model_validate(session)


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete draft session")
async def delete_session(
    session_id: UUID,
    current_user: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Delete a session if in DRAFT state (Admin only)."""
    stmt = select(ReconciliationSession).where(
        ReconciliationSession.id == session_id,
        ReconciliationSession.tenant_id == current_user.tenant_id,
    )
    result = await db.execute(stmt)
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reconciliation session not found")

    if session.status not in (SessionStatus.DRAFT, SessionStatus.FILES_UPLOADED):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot delete session in status '{session.status.value}'. Only DRAFT or FILES_UPLOADED sessions can be deleted.",
        )

    await db.delete(session)
    await db.commit()
    return None


@router.post("/sessions/{session_id}/upload/pr", response_model=SessionResponse, summary="Upload Purchase Register")
async def upload_pr(
    session_id: UUID,
    current_user: Annotated[User, Depends(require_reviewer_or_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
    file: UploadFile = File(...),
) -> SessionResponse:
    """Upload and parse client Purchase Register spreadsheet."""
    stmt = select(ReconciliationSession).where(
        ReconciliationSession.id == session_id,
        ReconciliationSession.tenant_id == current_user.tenant_id,
    )
    result = await db.execute(stmt)
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reconciliation session not found")

    file_bytes = await file.read()
    filename = file.filename or "pr_upload.xlsx"

    try:
        parse_result = parse_pr_file(file_bytes, filename)
    except (FileTooLargeError, UnsupportedFileFormatError, EmptyFileError, ValueError) as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err))

    # Clear old records for this session
    await db.execute(
        delete(PRRecord).where(
            PRRecord.session_id == session.id,
            PRRecord.tenant_id == current_user.tenant_id,
        )
    )

    # Insert parsed PR rows
    for r in parse_result.records:
        rec = PRRecord(
            session_id=session.id,
            tenant_id=current_user.tenant_id,
            row_number=r["row_number"],
            supplier_gstin=r["supplier_gstin"],
            supplier_name=r.get("supplier_name"),
            invoice_number=r["invoice_number"],
            invoice_number_normalized=r["invoice_number_normalized"],
            invoice_date=r.get("invoice_date"),
            taxable_value=r["taxable_value"],
            igst=r.get("igst", Decimal("0.00")),
            cgst=r.get("cgst", Decimal("0.00")),
            sgst=r.get("sgst", Decimal("0.00")),
            total_tax=r["total_tax"],
            raw_data=r.get("raw_data"),
        )
        db.add(rec)

    session.pr_filename = filename
    session.pr_record_count = len(parse_result.records)

    # Update session status
    if session.gstr2b_filename:
        session.status = SessionStatus.FILES_UPLOADED
    else:
        session.status = SessionStatus.DRAFT

    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.FILE_UPLOADED,
        entity_type="PRRecord",
        session_id=session.id,
        new_value={"filename": filename, "records_count": len(parse_result.records), "errors_count": len(parse_result.errors)},
        ip_address=request.client.host if request.client else None,
    )

    await db.commit()
    await db.refresh(session)
    return SessionResponse.model_validate(session)


@router.post("/sessions/{session_id}/upload/gstr2b", response_model=SessionResponse, summary="Upload GSTR-2B file")
async def upload_gstr2b(
    session_id: UUID,
    current_user: Annotated[User, Depends(require_reviewer_or_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
    file: UploadFile = File(...),
) -> SessionResponse:
    """Upload and parse government GSTR-2B spreadsheet."""
    stmt = select(ReconciliationSession).where(
        ReconciliationSession.id == session_id,
        ReconciliationSession.tenant_id == current_user.tenant_id,
    )
    result = await db.execute(stmt)
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reconciliation session not found")

    file_bytes = await file.read()
    filename = file.filename or "gstr2b_upload.xlsx"

    try:
        parse_result = parse_gstr2b_file(file_bytes, filename)
    except (FileTooLargeError, UnsupportedFileFormatError, EmptyFileError, ValueError) as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err))

    # Clear old records for this session
    await db.execute(
        delete(GSTR2BRecord).where(
            GSTR2BRecord.session_id == session.id,
            GSTR2BRecord.tenant_id == current_user.tenant_id,
        )
    )

    for r in parse_result.records:
        rec = GSTR2BRecord(
            session_id=session.id,
            tenant_id=current_user.tenant_id,
            supplier_gstin=r["supplier_gstin"],
            supplier_name=r.get("supplier_name"),
            invoice_number=r["invoice_number"],
            invoice_number_normalized=r["invoice_number_normalized"],
            invoice_date=r.get("invoice_date"),
            document_type=r.get("document_type"),
            reverse_charge=r.get("reverse_charge", False),
            place_of_supply=r.get("place_of_supply"),
            taxable_value=r["taxable_value"],
            igst=r.get("igst", Decimal("0.00")),
            cgst=r.get("cgst", Decimal("0.00")),
            sgst=r.get("sgst", Decimal("0.00")),
            total_tax=r["total_tax"],
            raw_data=r.get("raw_data"),
        )
        db.add(rec)

    session.gstr2b_filename = filename
    session.gstr2b_record_count = len(parse_result.records)

    if session.pr_filename:
        session.status = SessionStatus.FILES_UPLOADED
    else:
        session.status = SessionStatus.DRAFT

    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.FILE_UPLOADED,
        entity_type="GSTR2BRecord",
        session_id=session.id,
        new_value={"filename": filename, "records_count": len(parse_result.records), "errors_count": len(parse_result.errors)},
        ip_address=request.client.host if request.client else None,
    )

    await db.commit()
    await db.refresh(session)
    return SessionResponse.model_validate(session)


@router.get("/sessions/{session_id}/validation-preview", response_model=ValidationPreviewResponse, summary="Preview validation warnings")
async def validation_preview(
    session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ValidationPreviewResponse:
    """Preview cross-record validation warnings on loaded PR and GSTR-2B data."""
    pr_stmt = select(PRRecord).where(
        PRRecord.session_id == session_id,
        PRRecord.tenant_id == current_user.tenant_id,
    )
    pr_rows = (await db.execute(pr_stmt)).scalars().all()

    gstr_stmt = select(GSTR2BRecord).where(
        GSTR2BRecord.session_id == session_id,
        GSTR2BRecord.tenant_id == current_user.tenant_id,
    )
    gstr_rows = (await db.execute(gstr_stmt)).scalars().all()

    pr_dicts = [
        {
            "row_number": r.row_number,
            "supplier_gstin": r.supplier_gstin,
            "invoice_number": r.invoice_number,
            "invoice_number_normalized": r.invoice_number_normalized,
            "taxable_value": r.taxable_value,
            "igst": r.igst,
            "cgst": r.cgst,
            "sgst": r.sgst,
            "total_tax": r.total_tax,
        }
        for r in pr_rows
    ]

    gstr_dicts = [
        {
            "supplier_gstin": r.supplier_gstin,
            "invoice_number": r.invoice_number,
            "invoice_number_normalized": r.invoice_number_normalized,
            "taxable_value": r.taxable_value,
            "igst": r.igst,
            "cgst": r.cgst,
            "sgst": r.sgst,
            "total_tax": r.total_tax,
        }
        for r in gstr_rows
    ]

    pr_warnings = validate_pr_records(pr_dicts)
    gstr_warnings = validate_gstr2b_records(gstr_dicts)

    return ValidationPreviewResponse(
        pr_errors=[],
        pr_warnings=[{"row_number": w.row_number, "field": w.field, "message": w.message, "severity": w.severity} for w in pr_warnings],
        gstr2b_errors=[],
        gstr2b_warnings=[{"row_number": w.row_number, "field": w.field, "message": w.message, "severity": w.severity} for w in gstr_warnings],
        pr_valid_count=len(pr_rows),
        gstr2b_valid_count=len(gstr_rows),
    )


@router.post("/sessions/{session_id}/run-matching", response_model=SessionSummary, summary="Run automated matching engine")
async def run_matching(
    session_id: UUID,
    current_user: Annotated[User, Depends(require_reviewer_or_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
    tolerance: Decimal = Query(Decimal("0.00"), ge=Decimal("0.00"), description="Allowed rupee difference tolerance"),
) -> SessionSummary:
    """Execute Level-1 deterministic reconciliation matching between PR and GSTR-2B."""
    stmt = select(ReconciliationSession).where(
        ReconciliationSession.id == session_id,
        ReconciliationSession.tenant_id == current_user.tenant_id,
    )
    result = await db.execute(stmt)
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reconciliation session not found")

    # Load all PR records
    pr_stmt = select(PRRecord).where(
        PRRecord.session_id == session.id,
        PRRecord.tenant_id == current_user.tenant_id,
    )
    pr_records = (await db.execute(pr_stmt)).scalars().all()

    # Load all GSTR-2B records
    gstr_stmt = select(GSTR2BRecord).where(
        GSTR2BRecord.session_id == session.id,
        GSTR2BRecord.tenant_id == current_user.tenant_id,
    )
    gstr_records = (await db.execute(gstr_stmt)).scalars().all()

    if not pr_records and not gstr_records:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot run matching: session has neither Purchase Register nor GSTR-2B records loaded",
        )

    session.status = SessionStatus.MATCHING_IN_PROGRESS
    await db.flush()

    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.MATCHING_STARTED,
        entity_type="ReconciliationSession",
        session_id=session.id,
        new_value={"tolerance": str(tolerance)},
        ip_address=request.client.host if request.client else None,
    )

    # Convert to MatchInput dataclasses
    pr_inputs = [
        MatchInput(
            id=str(r.id),
            supplier_gstin=r.supplier_gstin,
            invoice_number_normalized=r.invoice_number_normalized,
            taxable_value=r.taxable_value,
            total_tax=r.total_tax,
        )
        for r in pr_records
    ]

    gstr_inputs = [
        MatchInput(
            id=str(r.id),
            supplier_gstin=r.supplier_gstin,
            invoice_number_normalized=r.invoice_number_normalized,
            taxable_value=r.taxable_value,
            total_tax=r.total_tax,
            document_type=r.document_type,
            reverse_charge=r.reverse_charge,
        )
        for r in gstr_records
    ]

    gstr_by_id = {str(r.id): r for r in gstr_records}

    # Run engine
    engine = ReconciliationEngine(tolerance=tolerance)
    match_outputs = engine.run(pr_inputs, gstr_inputs)

    # Clear existing match results for session
    await db.execute(
        delete(MatchResult).where(
            MatchResult.session_id == session.id,
            MatchResult.tenant_id == current_user.tenant_id,
        )
    )

    # Persist match outcomes
    for out in match_outputs:
        gstr_rec = gstr_by_id.get(out.gstr2b_record_id) if out.gstr2b_record_id else None
        enriched_reason = add_mismatch_context(out.mismatch_reason, gstr_rec)

        mr = MatchResult(
            session_id=session.id,
            tenant_id=current_user.tenant_id,
            pr_record_id=UUID(out.pr_record_id) if out.pr_record_id else None,
            gstr2b_record_id=UUID(out.gstr2b_record_id) if out.gstr2b_record_id else None,
            match_status=out.match_status,
            taxable_diff=out.taxable_diff,
            tax_diff=out.tax_diff,
            mismatch_reason=enriched_reason,
        )
        db.add(mr)

    session.status = SessionStatus.REVIEW_PENDING

    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.MATCHING_COMPLETED,
        entity_type="ReconciliationSession",
        session_id=session.id,
        new_value={"total_results": len(match_outputs)},
        ip_address=request.client.host if request.client else None,
    )

    await db.commit()

    # Build and return summary
    return await get_session_summary(session_id, current_user, db)


@router.get("/sessions/{session_id}/results", response_model=PaginatedMatchResults, summary="List match results")
async def list_match_results(
    session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    status: Optional[str] = Query(None, description="Filter by match status or category"),
    match_status: Optional[str] = Query(None, description="Alias for status filter"),
    search: Optional[str] = Query(None, description="Search query by GSTIN, invoice number, supplier name"),
) -> PaginatedMatchResults:
    """Retrieve paginated match results with associated PR and GSTR-2B data."""
    base_query = select(MatchResult).where(
        MatchResult.session_id == session_id,
        MatchResult.tenant_id == current_user.tenant_id,
    )

    filter_val = (status or match_status or "").strip().lower()
    if filter_val and filter_val != "all":
        if filter_val == "reviewed":
            base_query = base_query.where(
                or_(
                    MatchResult.match_status.in_([
                        MatchStatus.ACCEPTED_BY_REVIEWER,
                        MatchStatus.REJECTED_BY_REVIEWER,
                        MatchStatus.MANUALLY_LINKED,
                    ]),
                    MatchResult.reviewed_at.is_not(None),
                )
            )
        elif filter_val in ("mismatch", "amount_mismatch"):
            # Include direct mismatches and reviewed items that were mismatches
            base_query = base_query.where(
                or_(
                    MatchResult.match_status.in_([
                        MatchStatus.AMOUNT_MISMATCH,
                        MatchStatus.INVOICE_NO_MISMATCH,
                    ]),
                    (
                        (MatchResult.pr_record_id.is_not(None))
                        & (MatchResult.gstr2b_record_id.is_not(None))
                        & (
                            (MatchResult.taxable_diff.is_not(None) & (MatchResult.taxable_diff != Decimal("0.00")))
                            | (MatchResult.tax_diff.is_not(None) & (MatchResult.tax_diff != Decimal("0.00")))
                        )
                    ),
                )
            )
        elif filter_val == "matched":
            # Include direct matches, tolerance matches, and reviewed items that were matches
            base_query = base_query.where(
                or_(
                    MatchResult.match_status.in_([
                        MatchStatus.MATCHED,
                        MatchStatus.MATCHED_WITH_TOLERANCE,
                    ]),
                    (
                        (MatchResult.pr_record_id.is_not(None))
                        & (MatchResult.gstr2b_record_id.is_not(None))
                        & (MatchResult.match_status != MatchStatus.MANUALLY_LINKED)
                        & (
                            (MatchResult.taxable_diff.is_(None) | (MatchResult.taxable_diff == Decimal("0.00")))
                            & (MatchResult.tax_diff.is_(None) | (MatchResult.tax_diff == Decimal("0.00")))
                        )
                        & (
                            MatchResult.mismatch_reason.is_(None)
                            | ~MatchResult.mismatch_reason.ilike("%difference%")
                        )
                    ),
                )
            )
        elif filter_val == "pr_only":
            # Include PR only items (even if accepted/rejected)
            base_query = base_query.where(
                or_(
                    MatchResult.match_status == MatchStatus.PR_ONLY,
                    (
                        (MatchResult.pr_record_id.is_not(None))
                        & (MatchResult.gstr2b_record_id.is_(None))
                        & (
                            MatchResult.mismatch_reason.is_(None)
                            | ~MatchResult.mismatch_reason.ilike("%duplicate%")
                        )
                    ),
                )
            )
        elif filter_val == "gstr2b_only":
            # Include GSTR-2B only items (even if accepted/rejected)
            base_query = base_query.where(
                or_(
                    MatchResult.match_status == MatchStatus.GSTR2B_ONLY,
                    (
                        (MatchResult.pr_record_id.is_(None))
                        & (MatchResult.gstr2b_record_id.is_not(None))
                        & (
                            MatchResult.mismatch_reason.is_(None)
                            | ~MatchResult.mismatch_reason.ilike("%duplicate%")
                        )
                    ),
                )
            )
        elif filter_val in ("duplicate", "duplicates"):
            base_query = base_query.where(
                or_(
                    MatchResult.match_status.in_([
                        MatchStatus.DUPLICATE_IN_PR,
                        MatchStatus.DUPLICATE_IN_GSTR2B,
                    ]),
                    MatchResult.mismatch_reason.ilike("%duplicate%"),
                )
            )
        else:
            # Fallback to direct MatchStatus enum match if valid enum string
            try:
                ms = MatchStatus(filter_val)
                base_query = base_query.where(MatchResult.match_status == ms)
            except ValueError:
                pass

    if search and search.strip():
        term = f"%{search.strip().lower()}%"
        base_query = (
            base_query.join(MatchResult.pr_record, isouter=True)
            .join(MatchResult.gstr2b_record, isouter=True)
            .where(
                or_(
                    func.lower(PRRecord.supplier_gstin).like(term),
                    func.lower(PRRecord.supplier_name).like(term),
                    func.lower(PRRecord.invoice_number).like(term),
                    func.lower(GSTR2BRecord.supplier_gstin).like(term),
                    func.lower(GSTR2BRecord.supplier_name).like(term),
                    func.lower(GSTR2BRecord.invoice_number).like(term),
                )
            )
        )

    count_stmt = select(func.count()).select_from(base_query.subquery())
    total_count = (await db.execute(count_stmt)).scalar() or 0

    stmt = (
        base_query.options(
            selectinload(MatchResult.pr_record),
            selectinload(MatchResult.gstr2b_record),
        )
        .order_by(MatchResult.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    result = await db.execute(stmt)
    items = result.scalars().all()

    total_pages = math.ceil(total_count / page_size) if total_count > 0 else 0

    return PaginatedMatchResults(
        items=[MatchResultResponse.model_validate(item) for item in items],
        total=total_count,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/sessions/{session_id}/summary", response_model=SessionSummary, summary="Session summary statistics")
async def get_session_summary(
    session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SessionSummary:
    """Calculate aggregate counts and reconciliation rate for the session."""
    pr_count_stmt = select(func.count(PRRecord.id)).where(
        PRRecord.session_id == session_id,
        PRRecord.tenant_id == current_user.tenant_id,
    )
    gstr_count_stmt = select(func.count(GSTR2BRecord.id)).where(
        GSTR2BRecord.session_id == session_id,
        GSTR2BRecord.tenant_id == current_user.tenant_id,
    )

    total_pr = (await db.execute(pr_count_stmt)).scalar() or 0
    total_gstr2b = (await db.execute(gstr_count_stmt)).scalar() or 0

    # Fetch all match results for this session to compute aggregate & underlying counts
    matches_stmt = select(MatchResult).where(
        MatchResult.session_id == session_id,
        MatchResult.tenant_id == current_user.tenant_id,
    )
    matches = (await db.execute(matches_stmt)).scalars().all()
    total_records = len(matches)

    matched = 0
    amount_mismatch = 0
    pr_only = 0
    gstr2b_only = 0
    duplicates = 0
    reviewed = 0

    for m in matches:
        # Check reviewed
        is_rev = (
            m.match_status in (
                MatchStatus.ACCEPTED_BY_REVIEWER,
                MatchStatus.REJECTED_BY_REVIEWER,
                MatchStatus.MANUALLY_LINKED,
            )
            or m.reviewed_at is not None
        )
        if is_rev:
            reviewed += 1

        # Determine underlying category so review/accept doesn't zero it out
        if m.match_status in (MatchStatus.MATCHED, MatchStatus.MATCHED_WITH_TOLERANCE):
            matched += 1
        elif m.match_status in (MatchStatus.AMOUNT_MISMATCH, MatchStatus.INVOICE_NO_MISMATCH):
            amount_mismatch += 1
        elif m.match_status == MatchStatus.PR_ONLY:
            pr_only += 1
        elif m.match_status == MatchStatus.GSTR2B_ONLY:
            gstr2b_only += 1
        elif m.match_status in (MatchStatus.DUPLICATE_IN_PR, MatchStatus.DUPLICATE_IN_GSTR2B):
            duplicates += 1
        else:
            # Reviewed item (ACCEPTED_BY_REVIEWER, REJECTED_BY_REVIEWER, MANUALLY_LINKED)
            reason_lower = (m.mismatch_reason or "").lower()
            if m.pr_record_id is not None and m.gstr2b_record_id is None:
                if "duplicate" in reason_lower:
                    duplicates += 1
                else:
                    pr_only += 1
            elif m.pr_record_id is None and m.gstr2b_record_id is not None:
                if "duplicate" in reason_lower:
                    duplicates += 1
                else:
                    gstr2b_only += 1
            elif m.pr_record_id is not None and m.gstr2b_record_id is not None:
                has_diff = (
                    (m.taxable_diff is not None and m.taxable_diff != Decimal("0.00"))
                    or (m.tax_diff is not None and m.tax_diff != Decimal("0.00"))
                )
                if has_diff or "difference" in reason_lower or "mismatch" in reason_lower:
                    amount_mismatch += 1
                else:
                    matched += 1
            else:
                matched += 1

    reconciliation_rate = float(round((matched / total_pr * 100), 2)) if total_pr > 0 else 0.0

    return SessionSummary(
        total_pr=total_pr,
        total_gstr2b=total_gstr2b,
        matched=matched,
        amount_mismatch=amount_mismatch,
        pr_only=pr_only,
        gstr2b_only=gstr2b_only,
        duplicates=duplicates,
        reviewed=reviewed,
        reconciliation_rate=reconciliation_rate,
        total_records=total_records,
    )
