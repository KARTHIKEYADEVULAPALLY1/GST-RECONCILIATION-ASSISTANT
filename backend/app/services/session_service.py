"""Shared, tenant-scoped helpers for reconciliation sessions: lookup, locking and summaries."""

from decimal import Decimal
import math
from typing import Optional
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.reconciliation import (
    CATEGORY_STATUSES,
    GSTR2BRecord,
    MatchResult,
    MatchStatus,
    PRRecord,
    ReconciliationSession,
    SessionStatus,
)
from app.schemas.reconciliation import SessionSummary

ZERO = Decimal("0.00")


async def get_session_or_404(
    db: AsyncSession, session_id: UUID, tenant_id: UUID, *, for_update: bool = False
) -> ReconciliationSession:
    """Load a session belonging to ``tenant_id`` or raise 404 (never reveals other tenants)."""
    stmt = select(ReconciliationSession).where(
        ReconciliationSession.id == session_id,
        ReconciliationSession.tenant_id == tenant_id,
    )
    if for_update and db.bind is not None and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update(of=ReconciliationSession)  # lock the session row only
    session = (await db.execute(stmt)).scalar_one_or_none()
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reconciliation session not found")
    return session


def ensure_editable(session: ReconciliationSession) -> None:
    """Completed (signed-off) sessions are read-only until an Admin re-opens them."""
    if session.status == SessionStatus.COMPLETED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Session is completed and locked. An Administrator must re-open it before changes can be made.",
        )


def _category_case():
    """SQL CASE mapping ``original_status`` (falling back to ``match_status``) to a category."""
    status_col = func.coalesce(MatchResult.original_status, MatchResult.match_status)
    whens = []
    for category, statuses in CATEGORY_STATUSES.items():
        whens.append((status_col.in_(list(statuses)), category))
    return case(*whens, else_="matched")


async def compute_session_summary(db: AsyncSession, session_id: UUID, tenant_id: UUID) -> SessionSummary:
    """Aggregate counts and tax amounts with GROUP BY queries (no per-row loading)."""
    total_pr, pr_tax = (
        await db.execute(
            select(func.count(PRRecord.id), func.coalesce(func.sum(PRRecord.total_tax), 0)).where(
                PRRecord.session_id == session_id, PRRecord.tenant_id == tenant_id
            )
        )
    ).one()
    total_gstr2b, gstr2b_tax = (
        await db.execute(
            select(func.count(GSTR2BRecord.id), func.coalesce(func.sum(GSTR2BRecord.total_tax), 0)).where(
                GSTR2BRecord.session_id == session_id, GSTR2BRecord.tenant_id == tenant_id
            )
        )
    ).one()

    category = _category_case().label("category")
    scope = (MatchResult.session_id == session_id, MatchResult.tenant_id == tenant_id)
    rows = (
        await db.execute(
            select(
                category,
                func.count(MatchResult.id),
                func.count(MatchResult.reviewed_at),
                func.coalesce(func.sum(func.abs(MatchResult.tax_diff)), 0),
            )
            .where(*scope)
            .group_by(category)
        )
    ).all()

    counts = {key: 0 for key in CATEGORY_STATUSES}
    reviewed = 0
    pending_review = 0
    mismatch_tax_diff = ZERO
    for cat, count, reviewed_count, tax_diff_sum in rows:
        counts[cat] = counts.get(cat, 0) + count
        reviewed += reviewed_count
        if cat != "matched":
            pending_review += count - reviewed_count
        if cat == "amount_mismatch":
            mismatch_tax_diff = Decimal(str(tax_diff_sum))

    pr_only_tax = (
        await db.execute(
            select(func.coalesce(func.sum(PRRecord.total_tax), 0))
            .select_from(MatchResult)
            .join(PRRecord, PRRecord.id == MatchResult.pr_record_id)
            .where(*scope, func.coalesce(MatchResult.original_status, MatchResult.match_status) == MatchStatus.PR_ONLY)
        )
    ).scalar_one()
    gstr2b_only_tax = (
        await db.execute(
            select(func.coalesce(func.sum(GSTR2BRecord.total_tax), 0))
            .select_from(MatchResult)
            .join(GSTR2BRecord, GSTR2BRecord.id == MatchResult.gstr2b_record_id)
            .where(*scope, func.coalesce(MatchResult.original_status, MatchResult.match_status) == MatchStatus.GSTR2B_ONLY)
        )
    ).scalar_one()

    def dec(value) -> Decimal:
        return Decimal(str(value or 0)).quantize(Decimal("0.01"))

    matched = counts["matched"]
    rate = round(matched / total_pr * 100, 2) if total_pr else 0.0
    return SessionSummary(
        total_pr=total_pr,
        total_gstr2b=total_gstr2b,
        matched=matched,
        amount_mismatch=counts["amount_mismatch"],
        pr_only=counts["pr_only"],
        gstr2b_only=counts["gstr2b_only"],
        duplicates=counts["duplicates"],
        reviewed=reviewed,
        pending_review=pending_review,
        reconciliation_rate=float(rate),
        total_records=sum(counts.values()),
        pr_total_tax=dec(pr_tax),
        gstr2b_total_tax=dec(gstr2b_tax),
        pr_only_tax=dec(pr_only_tax),
        gstr2b_only_tax=dec(gstr2b_only_tax),
        mismatch_tax_diff=dec(mismatch_tax_diff),
    )


def page_count(total: int, page_size: int) -> int:
    return math.ceil(total / page_size) if total > 0 else 0


def category_filter(filter_val: Optional[str]):
    """Translate a UI filter value into a SQLAlchemy WHERE clause (or None for 'all')."""
    value = (filter_val or "").strip().lower()
    if not value or value == "all":
        return None
    engine_status = func.coalesce(MatchResult.original_status, MatchResult.match_status)
    if value == "reviewed":
        return MatchResult.reviewed_at.is_not(None)
    if value in ("pending", "pending_review"):
        not_matched = engine_status.not_in(list(CATEGORY_STATUSES["matched"]))
        return not_matched & MatchResult.reviewed_at.is_(None)
    aliases = {"mismatch": "amount_mismatch", "duplicate": "duplicates"}
    category = aliases.get(value, value)
    if category in CATEGORY_STATUSES:
        return engine_status.in_(list(CATEGORY_STATUSES[category]))
    try:
        return MatchResult.match_status == MatchStatus(value)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unknown status filter '{filter_val}'"
        ) from None


def exceptions_first_order():
    """Deterministic ordering for result pages: exceptions first, then matched rows."""
    engine_status = func.coalesce(MatchResult.original_status, MatchResult.match_status)
    rank = case(
        (engine_status.in_(list(CATEGORY_STATUSES["amount_mismatch"])), 0),
        (engine_status == MatchStatus.PR_ONLY, 1),
        (engine_status == MatchStatus.GSTR2B_ONLY, 2),
        (engine_status.in_(list(CATEGORY_STATUSES["duplicates"])), 3),
        else_=4,
    )
    return (rank, MatchResult.id)
