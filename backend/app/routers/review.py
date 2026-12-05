"""Reviewer workflow: accept, reject, reset and manually link reconciliation records."""

import asyncio
from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.dependencies.auth import get_current_user, require_reviewer_or_admin
from app.models.audit import AuditAction
from app.models.reconciliation import GSTR2BRecord, MatchResult, MatchStatus, PRRecord
from app.models.user import User
from app.schemas.reconciliation import (
    ManualLinkRequest,
    MatchResultResponse,
    ReviewActionRequest,
    SessionSummary,
    SuggestedMatch,
    SuggestedMatchList,
)
from app.services.audit_service import client_ip, write_audit_log
from app.services.matching.suggestions import Candidate, pair_differences, suggest_matches
from app.services.session_service import compute_session_summary, ensure_editable, get_session_or_404

router = APIRouter()


async def _load_match(db: AsyncSession, match_id: UUID, user: User) -> MatchResult:
    match_result = (
        await db.execute(
            select(MatchResult)
            .options(selectinload(MatchResult.pr_record), selectinload(MatchResult.gstr2b_record))
            .where(MatchResult.id == match_id, MatchResult.tenant_id == user.tenant_id)
        )
    ).scalar_one_or_none()
    if match_result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match result not found")
    session = await get_session_or_404(db, match_result.session_id, user.tenant_id)
    ensure_editable(session)
    return match_result


async def _apply_review(
    *,
    match_id: UUID,
    new_status: MatchStatus,
    action: AuditAction,
    payload: ReviewActionRequest,
    current_user: User,
    db: AsyncSession,
    request: Request,
) -> MatchResultResponse:
    match_result = await _load_match(db, match_id, current_user)
    old_values = {"match_status": match_result.match_status.value, "reviewer_note": match_result.reviewer_note}

    if match_result.original_status is None:
        # Rows created before original_status existed: preserve the engine verdict now.
        match_result.original_status = match_result.match_status
    match_result.match_status = new_status
    match_result.reviewer_note = payload.reviewer_note
    match_result.reviewed_by = current_user.id
    match_result.reviewed_at = datetime.now(timezone.utc)

    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=action,
        entity_type="MatchResult",
        entity_id=match_result.id,
        session_id=match_result.session_id,
        old_value=old_values,
        new_value={
            "match_status": new_status.value,
            "reviewer_note": payload.reviewer_note,
            "reviewed_by": str(current_user.id),
        },
        ip_address=client_ip(request),
    )
    await db.commit()
    await db.refresh(match_result)
    return MatchResultResponse.model_validate(match_result)


@router.patch("/matches/{match_id}/accept", response_model=MatchResultResponse, summary="Accept match result")
async def accept_match(
    match_id: UUID,
    payload: ReviewActionRequest,
    current_user: Annotated[User, Depends(require_reviewer_or_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> MatchResultResponse:
    """Mark a result as ACCEPTED_BY_REVIEWER (audited)."""
    return await _apply_review(
        match_id=match_id, new_status=MatchStatus.ACCEPTED_BY_REVIEWER, action=AuditAction.MATCH_ACCEPTED,
        payload=payload, current_user=current_user, db=db, request=request,
    )


@router.patch("/matches/{match_id}/reject", response_model=MatchResultResponse, summary="Reject match result")
async def reject_match(
    match_id: UUID,
    payload: ReviewActionRequest,
    current_user: Annotated[User, Depends(require_reviewer_or_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> MatchResultResponse:
    """Mark a result as REJECTED_BY_REVIEWER / disputed (audited)."""
    return await _apply_review(
        match_id=match_id, new_status=MatchStatus.REJECTED_BY_REVIEWER, action=AuditAction.MATCH_REJECTED,
        payload=payload, current_user=current_user, db=db, request=request,
    )


@router.patch("/matches/{match_id}/reset", response_model=MatchResultResponse, summary="Undo a review decision")
async def reset_review(
    match_id: UUID,
    current_user: Annotated[User, Depends(require_reviewer_or_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> MatchResultResponse:
    """Return an accepted/rejected result to its engine verdict (manual links cannot be reset)."""
    match_result = await _load_match(db, match_id, current_user)
    if match_result.match_status == MatchStatus.MANUALLY_LINKED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Manual links cannot be reset; re-run matching to rebuild results",
        )
    if match_result.reviewed_at is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Result has not been reviewed")

    old_values = {"match_status": match_result.match_status.value, "reviewer_note": match_result.reviewer_note}
    match_result.match_status = match_result.original_status or match_result.match_status
    match_result.reviewer_note = None
    match_result.reviewed_by = None
    match_result.reviewed_at = None

    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.MATCH_REVIEW_RESET,
        entity_type="MatchResult",
        entity_id=match_result.id,
        session_id=match_result.session_id,
        old_value=old_values,
        new_value={"match_status": match_result.match_status.value},
        ip_address=client_ip(request),
    )
    await db.commit()
    await db.refresh(match_result)
    return MatchResultResponse.model_validate(match_result)


@router.post("/matches/manual-link", response_model=MatchResultResponse, summary="Manually link PR and GSTR-2B records")
async def manual_link(
    payload: ManualLinkRequest,
    current_user: Annotated[User, Depends(require_reviewer_or_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> MatchResultResponse:
    """Link an unmatched PR record with an unmatched GSTR-2B record of the same session.

    Both records must currently sit in single-sided results (PR-only / GSTR-2B-only /
    duplicates) so that a link never silently detaches a record from an existing pair.
    """
    pr_rec = (
        await db.execute(select(PRRecord).where(PRRecord.id == payload.pr_record_id, PRRecord.tenant_id == current_user.tenant_id))
    ).scalar_one_or_none()
    if pr_rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="PR record not found")
    gstr_rec = (
        await db.execute(
            select(GSTR2BRecord).where(GSTR2BRecord.id == payload.gstr2b_record_id, GSTR2BRecord.tenant_id == current_user.tenant_id)
        )
    ).scalar_one_or_none()
    if gstr_rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="GSTR-2B record not found")
    if pr_rec.session_id != gstr_rec.session_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="PR record and GSTR-2B record belong to different reconciliation sessions",
        )

    session = await get_session_or_404(db, pr_rec.session_id, current_user.tenant_id, for_update=True)
    ensure_editable(session)

    existing = (
        await db.execute(
            select(MatchResult).where(
                MatchResult.session_id == pr_rec.session_id,
                MatchResult.tenant_id == current_user.tenant_id,
                (MatchResult.pr_record_id == pr_rec.id) | (MatchResult.gstr2b_record_id == gstr_rec.id),
            )
        )
    ).scalars().all()
    for row in existing:
        if row.pr_record_id is not None and row.gstr2b_record_id is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="One of the records is already paired with another record; only unmatched records can be linked",
            )
    for row in existing:
        await db.delete(row)

    taxable_diff, tax_diff = pair_differences(
        pr_rec.invoice_number, pr_rec.document_type, pr_rec.taxable_value, pr_rec.total_tax,
        gstr_rec.invoice_number, gstr_rec.document_type, gstr_rec.taxable_value, gstr_rec.total_tax,
    )
    has_diff = bool(taxable_diff) or bool(tax_diff)

    manual_match = MatchResult(
        session_id=pr_rec.session_id,
        tenant_id=current_user.tenant_id,
        pr_record_id=pr_rec.id,
        gstr2b_record_id=gstr_rec.id,
        match_status=MatchStatus.MANUALLY_LINKED,
        # Category for reporting: a linked pair is a match, or a mismatch if amounts differ.
        original_status=MatchStatus.AMOUNT_MISMATCH if has_diff else MatchStatus.MATCHED,
        taxable_diff=taxable_diff,
        tax_diff=tax_diff,
        mismatch_reason="Manually linked by reviewer" + (
            f" (taxable diff ₹{taxable_diff}, tax diff ₹{tax_diff})" if has_diff else ""
        ),
        reviewer_note=payload.reviewer_note,
        reviewed_by=current_user.id,
        reviewed_at=datetime.now(timezone.utc),
    )
    db.add(manual_match)
    await db.flush()

    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.MANUAL_LINK_CREATED,
        entity_type="MatchResult",
        entity_id=manual_match.id,
        session_id=pr_rec.session_id,
        old_value={"replaced_results": [str(r.id) for r in existing]},
        new_value={
            "pr_record_id": str(pr_rec.id),
            "gstr2b_record_id": str(gstr_rec.id),
            "pr_invoice": pr_rec.invoice_number,
            "gstr2b_invoice": gstr_rec.invoice_number,
            "reviewer_note": payload.reviewer_note,
        },
        ip_address=client_ip(request),
    )
    await db.commit()

    reloaded = (
        await db.execute(
            select(MatchResult)
            .options(selectinload(MatchResult.pr_record), selectinload(MatchResult.gstr2b_record))
            .where(MatchResult.id == manual_match.id, MatchResult.tenant_id == current_user.tenant_id)
        )
    ).scalar_one()
    return MatchResultResponse.model_validate(reloaded)


@router.get("/sessions/{session_id}/summary", response_model=SessionSummary, summary="Get reviewer summary stats")
async def get_reviewer_summary(
    session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SessionSummary:
    """Aggregate summary stats for the review workspace (read-only, any role)."""
    await get_session_or_404(db, session_id, current_user.tenant_id)
    return await compute_session_summary(db, session_id, current_user.tenant_id)


@router.get(
    "/sessions/{session_id}/suggestions",
    response_model=SuggestedMatchList,
    summary="Suggested pairs for unmatched records",
)
async def get_suggested_matches(
    session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SuggestedMatchList:
    """Propose likely pairs between unreviewed PR-only and GSTR-2B-only records of the same
    supplier (different number formats, typos, or same amount and date).

    Read-only: confirm a suggestion with ``POST /api/review/matches/manual-link``.
    """
    await get_session_or_404(db, session_id, current_user.tenant_id)
    engine_status = func.coalesce(MatchResult.original_status, MatchResult.match_status)
    rows = (
        await db.execute(
            select(MatchResult)
            .options(selectinload(MatchResult.pr_record), selectinload(MatchResult.gstr2b_record))
            .where(
                MatchResult.session_id == session_id,
                MatchResult.tenant_id == current_user.tenant_id,
                MatchResult.reviewed_at.is_(None),
                engine_status.in_([MatchStatus.PR_ONLY, MatchStatus.GSTR2B_ONLY]),
            )
        )
    ).scalars().all()

    pr_only: list[Candidate] = []
    gstr2b_only: list[Candidate] = []
    records: dict[str, object] = {}
    for row in rows:
        rec = row.pr_record if row.pr_record_id and not row.gstr2b_record_id else (
            row.gstr2b_record if row.gstr2b_record_id and not row.pr_record_id else None
        )
        if rec is None:
            continue
        candidate = Candidate(
            match_id=str(row.id),
            record_id=str(rec.id),
            supplier_gstin=rec.supplier_gstin,
            invoice_number=rec.invoice_number,
            document_type=rec.document_type,
            invoice_date=rec.invoice_date,
            taxable_value=rec.taxable_value,
            total_tax=rec.total_tax,
        )
        records[str(rec.id)] = rec
        (pr_only if row.pr_record_id else gstr2b_only).append(candidate)

    suggestions = await asyncio.to_thread(suggest_matches, pr_only, gstr2b_only)
    items = [
        SuggestedMatch(
            pr_match_id=UUID(s.pr.match_id),
            gstr2b_match_id=UUID(s.gstr2b.match_id),
            pr_record=records[s.pr.record_id],
            gstr2b_record=records[s.gstr2b.record_id],
            score=s.score,
            confidence=s.confidence,
            reasons=s.reasons,
            taxable_diff=diffs[0],
            tax_diff=diffs[1],
        )
        for s in suggestions
        for diffs in [pair_differences(
            s.pr.invoice_number, s.pr.document_type, s.pr.taxable_value, s.pr.total_tax,
            s.gstr2b.invoice_number, s.gstr2b.document_type, s.gstr2b.taxable_value, s.gstr2b.total_tax,
        )]
    ]
    return SuggestedMatchList(
        items=items,
        total=len(items),
        high_confidence=sum(1 for i in items if i.confidence == "high"),
    )
