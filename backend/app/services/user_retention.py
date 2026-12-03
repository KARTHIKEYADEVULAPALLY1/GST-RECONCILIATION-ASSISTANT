"""Retention of former users' accounts, and clean-up of spent email-link records.

Former users
    When an Administrator deactivates an account, ``users.deactivated_at`` is set (and cleared
    if the account is reactivated). Once the firm's ``user_retention_months`` (default 24) have
    passed since that date, the account is *anonymised*: name and email are replaced, the
    password is made unusable and the person's email-link records are deleted. The row itself
    stays, because sessions, reviews, holds and sign-offs refer to the user id; deleting it would
    break that history. An anonymised account can't be reactivated.

    The audit log is append-only and keeps the email address recorded against each past
    action; that is the evidence of who reviewed and signed off.

Email-link records
    Password-reset and email-confirmation links are single use and expire within hours. Once a
    record has been used or has expired for more than ``AUTH_TOKEN_KEEP_DAYS`` (default 30), it
    has no further use and is deleted.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditAction
from app.models.auth_token import AuthToken
from app.models.tenant import Tenant
from app.models.user import User
from app.services.audit_service import write_audit_log
from app.services.retention import SYSTEM_USER_EMAIL, SYSTEM_USER_ID, add_months, format_day

MIN_USER_RETENTION_MONTHS = 1
MAX_USER_RETENTION_MONTHS = 120
ANONYMISED_NAME = "Former user"
# Not a bcrypt hash, so no password ever matches it.
UNUSABLE_PASSWORD = "!anonymised"
AUTOMATIC_REASON = "User retention period ended (automatic)"

IST = timezone(timedelta(hours=5, minutes=30))


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def anonymised_email(user_id: UUID) -> str:
    return f"former-user-{user_id.hex[:12]}@anonymised.invalid"


def removal_date(deactivated_at: datetime, months: int) -> date:
    """Last day the account is kept: the Indian date of deactivation + ``months``."""
    return add_months(_aware(deactivated_at).astimezone(IST).date(), months)


@dataclass
class FormerUser:
    user: User
    deactivated_on: date
    remove_after: date
    due: bool

    @property
    def basis(self) -> str:
        return f"deactivated {format_day(self.deactivated_on)}, + retention period = {format_day(self.remove_after)}"


async def former_users(db: AsyncSession, tenant_id: UUID, months: int, today: date) -> list[FormerUser]:
    """Deactivated, not yet anonymised users of one firm, oldest deactivation first."""
    users = (
        await db.execute(
            select(User).where(
                User.tenant_id == tenant_id,
                User.is_active.is_(False),
                User.anonymised_at.is_(None),
                User.deactivated_at.is_not(None),
            )
        )
    ).scalars().all()
    items = []
    for u in users:
        after = removal_date(u.deactivated_at, months)
        items.append(FormerUser(user=u, deactivated_on=_aware(u.deactivated_at).astimezone(IST).date(),
                                remove_after=after, due=after < today))
    items.sort(key=lambda i: (i.remove_after, i.user.email.lower()))
    return items


class UserRetentionError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


async def anonymise_user(
    db: AsyncSession,
    user: User,
    *,
    actor_id: UUID,
    actor_email: str,
    reason: str,
    mode: str,
    ip_address: str | None,
    retention_months: int | None = None,
) -> dict:
    """Anonymise one deactivated account and write one audit entry. The caller commits."""
    if user.is_active:
        raise UserRetentionError(409, "Deactivate the account before removing the person's details.")
    if user.anonymised_at is not None:
        raise UserRetentionError(409, "This account has already been anonymised.")
    now = datetime.now(timezone.utc)
    deactivated = user.deactivated_at
    # No fresh copy of the name or email: earlier audit entries already identify the user by id.
    old = {
        "role": user.role.value,
        "deactivated_at": _aware(deactivated).isoformat() if deactivated else None,
    }
    if retention_months is not None and deactivated is not None:
        old["remove_after"] = removal_date(deactivated, retention_months).isoformat()
    links = (await db.execute(delete(AuthToken).where(AuthToken.user_id == user.id))).rowcount or 0
    user.email = anonymised_email(user.id)
    user.full_name = ANONYMISED_NAME
    user.hashed_password = UNUSABLE_PASSWORD
    user.email_verified_at = None
    user.anonymised_at = now
    await db.flush()
    await write_audit_log(
        db,
        tenant_id=user.tenant_id,
        user_id=actor_id,
        user_email=actor_email,
        action=AuditAction.USER_ANONYMISED,
        entity_type="User",
        entity_id=user.id,
        old_value=old,
        new_value={"email": user.email, "full_name": user.full_name, "email_links_deleted": links,
                   "reason": reason, "mode": mode},
        ip_address=ip_address,
    )
    return {"user_id": str(user.id), "role": old["role"], "deactivated_at": old["deactivated_at"],
            "remove_after": old.get("remove_after")}


@dataclass
class FirmUserRun:
    tenant_id: UUID
    tenant_name: str
    anonymised: list[dict] = field(default_factory=list)


async def run_user_anonymisation(db: AsyncSession, today: date, *, dry_run: bool = False) -> list[FirmUserRun]:
    """Anonymise former users past the firm's user retention period, for every active firm that
    has turned automatic deletion on. With ``dry_run`` nothing is changed or audited."""
    firms = (
        await db.execute(
            select(Tenant.id, Tenant.name, Tenant.user_retention_months)
            .where(Tenant.is_active.is_(True), Tenant.auto_delete_expired.is_(True))
            .order_by(Tenant.name)
        )
    ).all()
    runs = []
    for tenant_id, tenant_name, months in firms:
        run = FirmUserRun(tenant_id=tenant_id, tenant_name=tenant_name)
        for item in [i for i in await former_users(db, tenant_id, months, today) if i.due]:
            if dry_run:
                u = item.user
                run.anonymised.append({"user_id": str(u.id), "role": u.role.value, "email": u.email,
                                       "full_name": u.full_name, "deactivated_at": _aware(u.deactivated_at).isoformat(),
                                       "remove_after": item.remove_after.isoformat()})
            else:
                run.anonymised.append(await anonymise_user(
                    db, item.user, actor_id=SYSTEM_USER_ID, actor_email=SYSTEM_USER_EMAIL,
                    reason=AUTOMATIC_REASON, mode="automatic", ip_address=None, retention_months=months,
                ))
        if dry_run:
            await db.rollback()
        else:
            await db.commit()
        runs.append(run)
    return runs


def _spent_before(cutoff: datetime):
    return or_(AuthToken.used_at < cutoff, AuthToken.expires_at < cutoff)


async def purge_spent_links(db: AsyncSession, now: datetime, keep_days: int, *, dry_run: bool = False) -> int:
    """Delete email-link records used or expired more than ``keep_days`` ago (all firms).
    Returns how many were (or, with ``dry_run``, would be) deleted."""
    cutoff = now - timedelta(days=keep_days)
    if dry_run:
        return (await db.execute(select(func.count(AuthToken.id)).where(_spent_before(cutoff)))).scalar_one()
    count = (await db.execute(delete(AuthToken).where(_spent_before(cutoff)))).rowcount or 0
    await db.commit()
    return count
