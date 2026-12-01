"""Reviewer workflow router for accepting, rejecting, and manually linking reconciliation records."""

from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.dependencies.auth import require_reviewer_or_admin
from app.models.audit import AuditAction
from app.models.reconciliation import (
    GSTR2BRecord,
    MatchResult,
    MatchStatus,
    PRRecord,
)
from app.models.user import User
from app.routers.reconciliations import get_session_summary
from app.schemas.reconciliation import (
    ManualLinkRequest,
    MatchResultResponse,
    ReviewActionRequest,
    SessionSummary,
)
from app.services.audit_service import write_audit_log
from app.services.matching.decimal_utils import compute_diff

router = APIRouter()


@router.patch("/matches/{match_id}/accept", response_model=MatchResultResponse, summary="Accept match result")
async def accept_match(
    match_id: UUID,
    payload: ReviewActionRequest,
    current_user: Annotated[User, Depends(require_reviewer_or_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> MatchResultResponse:
    """Mark a match result as ACCEPTED_BY_REVIEWER and log an audit record."""
    stmt = (
        select(MatchResult)
        .options(
            selectinload(MatchResult.pr_record),
            selectinload(MatchResult.gstr2b_record),
        )
        .where(
            MatchResult.id == match_id,
            MatchResult.tenant_id == current_user.tenant_id,
        )
    )
    result = await db.execute(stmt)
    match_result = result.scalar_one_or_none()
    if not match_result:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match result not found")

    old_values = {
        "match_status": match_result.match_status.value,
        "reviewer_note": match_result.reviewer_note,
    }

    match_result.match_status = MatchStatus.ACCEPTED_BY_REVIEWER
    match_result.reviewer_note = payload.reviewer_note
    match_result.reviewed_by = current_user.id
    match_result.reviewed_at = datetime.now(timezone.utc)

    new_values = {
        "match_status": match_result.match_status.value,
        "reviewer_note": match_result.reviewer_note,
        "reviewed_by": str(current_user.id),
    }

    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.MATCH_ACCEPTED,
        entity_type="MatchResult",
        entity_id=match_result.id,
        session_id=match_result.session_id,
        old_value=old_values,
        new_value=new_values,
        ip_address=request.client.host if request.client else None,
    )

    await db.commit()
    await db.refresh(match_result)
    return MatchResultResponse.model_validate(match_result)


@router.patch("/matches/{match_id}/reject", response_model=MatchResultResponse, summary="Reject match result")
async def reject_match(
    match_id: UUID,
    payload: ReviewActionRequest,
    current_user: Annotated[User, Depends(require_reviewer_or_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> MatchResultResponse:
    """Mark a match result as REJECTED_BY_REVIEWER and log an audit record."""
    stmt = (
        select(MatchResult)
        .options(
            selectinload(MatchResult.pr_record),
            selectinload(MatchResult.gstr2b_record),
        )
        .where(
            MatchResult.id == match_id,
            MatchResult.tenant_id == current_user.tenant_id,
        )
    )
    result = await db.execute(stmt)
    match_result = result.scalar_one_or_none()
    if not match_result:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match result not found")

    old_values = {
        "match_status": match_result.match_status.value,
        "reviewer_note": match_result.reviewer_note,
    }

    match_result.match_status = MatchStatus.REJECTED_BY_REVIEWER
    match_result.reviewer_note = payload.reviewer_note
    match_result.reviewed_by = current_user.id
    match_result.reviewed_at = datetime.now(timezone.utc)

    new_values = {
        "match_status": match_result.match_status.value,
        "reviewer_note": match_result.reviewer_note,
        "reviewed_by": str(current_user.id),
    }

    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.MATCH_REJECTED,
        entity_type="MatchResult",
        entity_id=match_result.id,
        session_id=match_result.session_id,
        old_value=old_values,
        new_value=new_values,
        ip_address=request.client.host if request.client else None,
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
    """Establish a manual link between an unmatched PR record and GSTR-2B record."""
    # Fetch PR record
    pr_stmt = select(PRRecord).where(
        PRRecord.id == payload.pr_record_id,
        PRRecord.tenant_id == current_user.tenant_id,
    )
    pr_rec = (await db.execute(pr_stmt)).scalar_one_or_none()
    if not pr_rec:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="PR record not found")

    # Fetch GSTR-2B record
    gstr_stmt = select(GSTR2BRecord).where(
        GSTR2BRecord.id == payload.gstr2b_record_id,
        GSTR2BRecord.tenant_id == current_user.tenant_id,
    )
    gstr_rec = (await db.execute(gstr_stmt)).scalar_one_or_none()
    if not gstr_rec:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="GSTR-2B record not found")

    if pr_rec.session_id != gstr_rec.session_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="PR record and GSTR-2B record belong to different reconciliation sessions",
        )

    # Remove any existing single-sided match results for these two items
    existing_stmt = select(MatchResult).where(
        MatchResult.session_id == pr_rec.session_id,
        MatchResult.tenant_id == current_user.tenant_id,
        (MatchResult.pr_record_id == pr_rec.id) | (MatchResult.gstr2b_record_id == gstr_rec.id),
    )
    existing_matches = (await db.execute(existing_stmt)).scalars().all()
    for ex in existing_matches:
        await db.delete(ex)

    taxable_diff = compute_diff(pr_rec.taxable_value, gstr_rec.taxable_value)
    tax_diff = compute_diff(pr_rec.total_tax, gstr_rec.total_tax)

    manual_match = MatchResult(
        session_id=pr_rec.session_id,
        tenant_id=current_user.tenant_id,
        pr_record_id=pr_rec.id,
        gstr2b_record_id=gstr_rec.id,
        match_status=MatchStatus.MANUALLY_LINKED,
        taxable_diff=taxable_diff,
        tax_diff=tax_diff,
        mismatch_reason="Manually linked by reviewer",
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
        new_value={
            "pr_record_id": str(pr_rec.id),
            "gstr2b_record_id": str(gstr_rec.id),
            "reviewer_note": payload.reviewer_note,
        },
        ip_address=request.client.host if request.client else None,
    )

    await db.commit()

    # Re-fetch with relationships loaded
    fetch_stmt = (
        select(MatchResult)
        .options(
            selectinload(MatchResult.pr_record),
            selectinload(MatchResult.gstr2b_record),
        )
        .where(MatchResult.id == manual_match.id)
    )
    reloaded = (await db.execute(fetch_stmt)).scalar_one()
    return MatchResultResponse.model_validate(reloaded)


@router.get("/sessions/{session_id}/summary", response_model=SessionSummary, summary="Get reviewer summary stats")
async def get_reviewer_summary(
    session_id: UUID,
    current_user: Annotated[User, Depends(require_reviewer_or_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SessionSummary:
    """Retrieve aggregate summary stats for reviewer dashboard."""
    return await get_session_summary(session_id, current_user, db)
