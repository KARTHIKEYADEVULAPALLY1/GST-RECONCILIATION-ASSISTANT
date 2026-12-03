"""Data retention: expiry of reconciliation sessions, legal holds and deletion.

A session is *past retention* when the annual return due date of its financial year plus the
client's ``retention_months`` (default 72) is before today, following Section 36 of the CGST
Act. A released legal hold adds "disposal date + 12 months" as a second floor. Expiry never
depends on the upload date, so re-uploading old data doesn't change it.

Deletion removes the session and everything stored for it (books rows, GSTR-2B rows, match
results and the IMS decisions held on those rows). Uploaded files are never stored, and
carry-forward is computed from other months' rows, so nothing else is left behind. Audit
entries are kept (the audit table is append-only); each deletion adds one entry describing
what was removed, by whom and why.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
import logging
from typing import Literal
import uuid
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditAction
from app.models.client import Client
from app.models.reconciliation import GSTR2BRecord, MatchResult, PRRecord, ReconciliationSession
from app.models.retention import AnnualReturnDueDate
from app.models.tenant import Tenant
from app.services.audit_service import write_audit_log

logger = logging.getLogger("app.retention")

WARNING_DAYS = 90
MIN_RETENTION_MONTHS = 1
MAX_RETENTION_MONTHS = 600

# Identity recorded in the audit log for deletions made by the daily job.
# A fixed, non-user id (uuid5 of "gst-reconciliation:retention-job"); never all digits, which
# SQLite would otherwise store as a number.
SYSTEM_USER_ID = uuid.uuid5(uuid.NAMESPACE_URL, "gst-reconciliation:retention-job")
SYSTEM_USER_EMAIL = "system: automatic retention"
AUTOMATIC_REASON = "Retention period ended (automatic deletion)"

DeletionMode = Literal["manual", "automatic"]


# ─── Dates (Section 36, CGST Act) ────────────────────────────────────────────────────────
#
# Accounts and records are kept until 72 months from the due date of the annual return for
# the financial year they relate to, and, where an appeal, revision or other proceeding is
# pending, until one year after its final disposal (if that is later).

HOLD_DISPOSAL_MONTHS = 12


def financial_year_start(period_year: int, period_month: int) -> int:
    """Calendar year the financial year (April to March) starts in: Mar 2025 → 2024."""
    return period_year if period_month >= 4 else period_year - 1


def financial_year_label(fy_start: int) -> str:
    return f"{fy_start}-{(fy_start + 1) % 100:02d}"


def statutory_due_date(fy_start: int) -> date:
    """Annual return due date: 31 December of the calendar year in which the FY ends."""
    return date(fy_start + 1, 12, 31)


def add_months(day: date, months: int) -> date:
    """Same day ``months`` later, clamped to the month's end (29 Feb 2024 + 12 → 28 Feb 2025)."""
    index = day.year * 12 + (day.month - 1) + months
    year, month = index // 12, index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def format_day(day: date) -> str:
    return f"{day.day} {day:%b %Y}"


@dataclass(frozen=True)
class Expiry:
    """How a session's retention expiry was worked out. ``expiry`` is the last day the data
    must be kept; it may be deleted from the next day."""

    financial_year_start: int
    due_date: date
    due_date_extended: bool
    retention_months: int
    normal_expiry: date
    disposal_date: date | None
    disposal_expiry: date | None
    expiry: date

    @property
    def financial_year(self) -> str:
        return financial_year_label(self.financial_year_start)

    @property
    def basis(self) -> str:
        text = (
            f"FY {self.financial_year}, annual return due {format_day(self.due_date)}"
            f"{' (extended)' if self.due_date_extended else ''}, + {self.retention_months} months"
        )
        if self.disposal_date is not None and self.disposal_expiry is not None:
            text += (
                f" = {format_day(self.normal_expiry)}; proceeding disposed of {format_day(self.disposal_date)},"
                f" + {HOLD_DISPOSAL_MONTHS} months = {format_day(self.disposal_expiry)}; the later date applies"
            )
        return text


def compute_expiry(
    period_year: int,
    period_month: int,
    retention_months: int,
    *,
    due_date_override: date | None = None,
    disposal_date: date | None = None,
) -> Expiry:
    fy = financial_year_start(period_year, period_month)
    statutory = statutory_due_date(fy)
    # An override can only extend the period; an earlier value is ignored.
    due = max(statutory, due_date_override) if due_date_override else statutory
    normal = add_months(due, retention_months)
    disposal_expiry = add_months(disposal_date, HOLD_DISPOSAL_MONTHS) if disposal_date else None
    return Expiry(
        financial_year_start=fy,
        due_date=due,
        due_date_extended=due != statutory,
        retention_months=retention_months,
        normal_expiry=normal,
        disposal_date=disposal_date,
        disposal_expiry=disposal_expiry,
        expiry=max(normal, disposal_expiry) if disposal_expiry else normal,
    )


def expiry_date(period_year: int, period_month: int, retention_months: int, **kw) -> date:
    return compute_expiry(period_year, period_month, retention_months, **kw).expiry


def is_past_retention(period_year: int, period_month: int, retention_months: int, today: date, **kw) -> bool:
    return expiry_date(period_year, period_month, retention_months, **kw) < today


async def due_date_overrides(db: AsyncSession, tenant_id: UUID) -> dict[int, date]:
    rows = await db.execute(
        select(AnnualReturnDueDate.financial_year_start, AnnualReturnDueDate.due_date).where(
            AnnualReturnDueDate.tenant_id == tenant_id
        )
    )
    return {fy: due for fy, due in rows.all()}


def session_expiry(session: ReconciliationSession, client: Client, overrides: dict[int, date]) -> Expiry:
    fy = financial_year_start(session.period_year, session.period_month)
    return compute_expiry(
        session.period_year,
        session.period_month,
        client.retention_months,
        due_date_override=overrides.get(fy),
        disposal_date=session.hold_disposal_date,
    )


# ─── Listing ─────────────────────────────────────────────────────────────────────────────

@dataclass
class RetentionItem:
    session: ReconciliationSession
    client: Client
    expiry_info: Expiry
    expired: bool
    pr_records: int = 0
    gstr2b_records: int = 0
    match_results: int = 0

    @property
    def expiry(self) -> date:
        return self.expiry_info.expiry

    @property
    def deletable(self) -> bool:
        return self.expired and not self.session.legal_hold

    @property
    def period(self) -> str:
        return f"{self.session.period_month:02d}/{self.session.period_year}"


async def _row_counts(db: AsyncSession, session_ids: list[UUID]) -> dict[UUID, tuple[int, int, int]]:
    counts: dict[UUID, list[int]] = {sid: [0, 0, 0] for sid in session_ids}
    if not session_ids:
        return {}
    for position, model in enumerate((PRRecord, GSTR2BRecord, MatchResult)):
        rows = await db.execute(
            select(model.session_id, func.count(model.id)).where(model.session_id.in_(session_ids)).group_by(model.session_id)
        )
        for sid, count in rows.all():
            counts[sid][position] = count
    return {sid: (c[0], c[1], c[2]) for sid, c in counts.items()}


async def retention_items(
    db: AsyncSession,
    tenant_id: UUID,
    today: date,
    *,
    warning_days: int = WARNING_DAYS,
    session_ids: list[UUID] | None = None,
    lock: bool = False,
    include_holds: bool = False,
) -> list[RetentionItem]:
    """Sessions of one firm that are past retention or expire within ``warning_days``,
    ordered by expiry date. With ``session_ids``, exactly those sessions (any expiry).
    With ``include_holds``, also sessions on legal hold or with a hold disposal date."""
    stmt = (
        select(ReconciliationSession, Client)
        .join(Client, Client.id == ReconciliationSession.client_id)
        .where(ReconciliationSession.tenant_id == tenant_id, Client.tenant_id == tenant_id)
    )
    if session_ids is not None:
        stmt = stmt.where(ReconciliationSession.id.in_(session_ids))
    if lock and db.bind is not None and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update(of=ReconciliationSession)

    horizon = today + timedelta(days=warning_days)
    overrides = await due_date_overrides(db, tenant_id)
    items: list[RetentionItem] = []
    for session, client in (await db.execute(stmt)).all():
        info = session_expiry(session, client, overrides)
        if session_ids is None and info.expiry > horizon:
            if not (include_holds and (session.legal_hold or session.hold_disposal_date)):
                continue
        items.append(RetentionItem(session=session, client=client, expiry_info=info, expired=info.expiry < today))

    counts = await _row_counts(db, [i.session.id for i in items])
    for item in items:
        item.pr_records, item.gstr2b_records, item.match_results = counts.get(item.session.id, (0, 0, 0))
    items.sort(key=lambda i: (i.expiry, i.client.name.lower(), i.session.period_year, i.session.period_month))
    return items


# ─── Deletion ────────────────────────────────────────────────────────────────────────────

class RetentionError(Exception):
    """A requested deletion is not allowed; ``status`` is the HTTP status to report."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass
class DeletionSummary:
    sessions: int = 0
    pr_records: int = 0
    gstr2b_records: int = 0
    match_results: int = 0
    deleted: list[dict] = field(default_factory=list)

    @property
    def records(self) -> int:
        return self.pr_records + self.gstr2b_records + self.match_results


async def _delete_item(
    db: AsyncSession,
    item: RetentionItem,
    *,
    tenant_id: UUID,
    user_id: UUID,
    user_email: str,
    reason: str,
    mode: DeletionMode,
    ip_address: str | None,
) -> dict:
    session = item.session
    described = {
        "client_id": str(item.client.id),
        "client_name": item.client.name,
        "client_gstin": item.client.gstin,
        "period": item.period,
        "session_name": session.name,
        "status": session.status.value,
        "retention_months": item.client.retention_months,
        "financial_year": item.expiry_info.financial_year,
        "annual_return_due_date": item.expiry_info.due_date.isoformat(),
        "hold_disposal_date": item.expiry_info.disposal_date.isoformat() if item.expiry_info.disposal_date else None,
        "expiry_date": item.expiry.isoformat(),
        "expiry_basis": item.expiry_info.basis,
        "pr_records": item.pr_records,
        "gstr2b_records": item.gstr2b_records,
        "match_results": item.match_results,
    }
    entry = await write_audit_log(
        db,
        tenant_id=tenant_id,
        user_id=user_id,
        user_email=user_email,
        action=AuditAction.RETENTION_DELETED,
        entity_type="ReconciliationSession",
        entity_id=session.id,
        session_id=session.id,
        old_value=described,
        new_value={"deleted": True, "mode": mode, "reason": reason},
        ip_address=ip_address,
    )
    if entry is None:  # never delete without the record of it
        raise RetentionError(500, "Could not write the audit entry; nothing was deleted")
    # Explicit bulk deletes (children first): no reliance on database cascades, and no
    # loading of thousands of rows into the ORM session.
    for model in (MatchResult, GSTR2BRecord, PRRecord):
        await db.execute(
            delete(model).where(model.session_id == session.id, model.tenant_id == tenant_id).execution_options(
                synchronize_session=False
            )
        )
    await db.execute(
        delete(ReconciliationSession)
        .where(ReconciliationSession.id == session.id, ReconciliationSession.tenant_id == tenant_id)
        .execution_options(synchronize_session=False)
    )
    db.expunge(session)
    return {"session_id": str(session.id), **described}


async def delete_expired_sessions(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    session_ids: list[UUID],
    user_id: UUID,
    user_email: str,
    reason: str,
    today: date,
    ip_address: str | None = None,
) -> DeletionSummary:
    """Delete the given sessions of one firm, all or nothing (manual deletion).

    Raises ``RetentionError``: 404 if any session isn't this firm's, 409 if any is on legal
    hold, 400 if any is not yet past retention. The caller commits.
    """
    wanted = list(dict.fromkeys(session_ids))
    items = await retention_items(db, tenant_id, today, session_ids=wanted, lock=True)
    if len(items) != len(wanted):
        raise RetentionError(404, "Reconciliation session not found")
    held = [i for i in items if i.session.legal_hold]
    if held:
        names = ", ".join(f"{i.client.name} {i.period}" for i in held)
        raise RetentionError(409, f"On legal hold, can't be deleted: {names}")
    early = [i for i in items if not i.expired]
    if early:
        names = ", ".join(f"{i.client.name} {i.period} (expires {i.expiry:%d %b %Y})" for i in early)
        raise RetentionError(400, f"Not yet past its retention period: {names}")

    summary = DeletionSummary()
    for item in items:
        summary.deleted.append(
            await _delete_item(
                db, item, tenant_id=tenant_id, user_id=user_id, user_email=user_email,
                reason=reason, mode="manual", ip_address=ip_address,
            )
        )
        summary.sessions += 1
        summary.pr_records += item.pr_records
        summary.gstr2b_records += item.gstr2b_records
        summary.match_results += item.match_results
    return summary


@dataclass
class FirmRun:
    tenant_id: UUID
    tenant_name: str
    summary: DeletionSummary
    skipped_on_hold: int = 0


async def run_automatic_deletion(db: AsyncSession, today: date, *, dry_run: bool = False) -> list[FirmRun]:
    """Delete past-retention sessions that are not on hold, for every active firm that has
    turned automatic deletion on. With ``dry_run`` nothing is changed or audited.

    Each firm is committed separately, so one firm's failure doesn't undo another's work.
    """
    firms = (
        await db.execute(
            select(Tenant.id, Tenant.name)
            .where(Tenant.is_active.is_(True), Tenant.auto_delete_expired.is_(True))
            .order_by(Tenant.name)
        )
    ).all()
    runs: list[FirmRun] = []
    for tenant_id, tenant_name in firms:
        items = [i for i in await retention_items(db, tenant_id, today, lock=not dry_run) if i.expired]
        run = FirmRun(tenant_id=tenant_id, tenant_name=tenant_name, summary=DeletionSummary())
        for item in items:
            if item.session.legal_hold:
                run.skipped_on_hold += 1
                continue
            if dry_run:
                entry = {"session_id": str(item.session.id), "client_name": item.client.name, "period": item.period,
                         "expiry_date": item.expiry.isoformat(), "expiry_basis": item.expiry_info.basis,
                         "pr_records": item.pr_records,
                         "gstr2b_records": item.gstr2b_records, "match_results": item.match_results}
            else:
                entry = await _delete_item(
                    db, item, tenant_id=tenant_id, user_id=SYSTEM_USER_ID, user_email=SYSTEM_USER_EMAIL,
                    reason=AUTOMATIC_REASON, mode="automatic", ip_address=None,
                )
            run.summary.deleted.append(entry)
            run.summary.sessions += 1
            run.summary.pr_records += item.pr_records
            run.summary.gstr2b_records += item.gstr2b_records
            run.summary.match_results += item.match_results
        if dry_run:
            await db.rollback()
        else:
            await db.commit()
        runs.append(run)
    return runs
