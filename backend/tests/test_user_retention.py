"""Former users' accounts (retention and anonymisation) and clean-up of spent email-link records."""

from datetime import date, datetime, timedelta, timezone
from uuid import UUID

import pytest
from sqlalchemy import func, select

from app.models.audit import AuditAction, AuditLog
from app.models.auth_token import PURPOSE_PASSWORD_RESET, AuthToken
from app.models.tenant import Tenant
from app.models.user import User, UserRole
from app.routers import retention as retention_router
from app.services.retention import SYSTEM_USER_EMAIL
from app.services.user_retention import (
    ANONYMISED_NAME,
    purge_spent_links,
    removal_date,
    run_user_anonymisation,
)
from tests.conftest import add_user, create_tenant_with_user, login

TODAY = date(2026, 12, 3)
NOW = datetime(2026, 12, 3, 6, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _fixed_today(monkeypatch):
    monkeypatch.setattr(retention_router, "today_ist", lambda: TODAY)


async def _firm(client, db, name="Firm A", email="admin@a.in"):
    tenant, _ = await create_tenant_with_user(db, tenant_name=name, email=email)
    return tenant, await login(client, email, "AdminPass123!")


async def _deactivate(client, h, user_id) -> None:
    res = await client.patch(f"/api/tenants/me/users/{user_id}", json={"is_active": False}, headers=h)
    assert res.status_code == 200, res.text


async def _set_deactivated(db, user_id, when: datetime) -> None:
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one()
    user.deactivated_at = when
    await db.commit()


async def _audit(db, action, tenant_id=None) -> list[AuditLog]:
    q = select(AuditLog).where(AuditLog.action == action)
    if tenant_id is not None:
        q = q.where(AuditLog.tenant_id == tenant_id)
    return list((await db.execute(q)).scalars().all())


async def _token(db, user_id, *, used_days_ago=None, expired_days_ago=None, raw="t") -> UUID:
    expires = NOW + timedelta(hours=1) if expired_days_ago is None else NOW - timedelta(days=expired_days_ago)
    used = None if used_days_ago is None else NOW - timedelta(days=used_days_ago)
    token = AuthToken(user_id=user_id, purpose=PURPOSE_PASSWORD_RESET, token_hash=raw.ljust(64, "0"),
                      expires_at=expires, used_at=used)
    db.add(token)
    await db.commit()
    return token.id


# ─── Dates ───────────────────────────────────────────────────────────────────────────────

def test_removal_date_uses_the_indian_date_and_month_ends():
    # 23:00 UTC on 31 Jan is already 1 Feb in India.
    assert removal_date(datetime(2026, 1, 31, 23, 0, tzinfo=timezone.utc), 24) == date(2028, 2, 1)
    assert removal_date(datetime(2026, 1, 31, 10, 0, tzinfo=timezone.utc), 1) == date(2026, 2, 28)
    assert removal_date(datetime(2024, 2, 29, 10, 0, tzinfo=timezone.utc), 12) == date(2025, 2, 28)


# ─── Deactivation and the overview ──────────────────────────────────────────────────────

async def test_deactivation_starts_the_clock_and_reactivation_clears_it(client, db_session):
    tenant, h = await _firm(client, db_session)
    staff = await add_user(db_session, tenant.id, email="staff@a.in")
    staff_id = staff.id
    overview = (await client.get("/api/retention", headers=h)).json()
    assert overview["user_retention_months"] == 24 and overview["former_users"] == []
    assert overview["auth_link_keep_days"] == 30

    await _deactivate(client, h, staff_id)
    team = {m["id"]: m for m in (await client.get("/api/tenants/me/users", headers=h)).json()}
    assert team[str(staff_id)]["deactivated_at"] is not None and team[str(staff_id)]["anonymised_at"] is None
    former = (await client.get("/api/retention", headers=h)).json()["former_users"]
    assert [(f["email"], f["due"]) for f in former] == [("staff@a.in", False)]
    deactivated_on = date.fromisoformat(former[0]["deactivated_on"])
    assert former[0]["remove_after"] == date(deactivated_on.year + 2, deactivated_on.month, deactivated_on.day).isoformat()
    assert former[0]["basis"].startswith("deactivated ")

    res = await client.patch(f"/api/tenants/me/users/{staff_id}", json={"is_active": True}, headers=h)
    assert res.json()["deactivated_at"] is None
    assert (await client.get("/api/retention", headers=h)).json()["former_users"] == []
    # Changing only the role of an inactive user doesn't restart the clock.
    await _deactivate(client, h, staff_id)
    await _set_deactivated(db_session, staff_id, NOW - timedelta(days=400))
    await client.patch(f"/api/tenants/me/users/{staff_id}", json={"role": "viewer"}, headers=h)
    former = (await client.get("/api/retention", headers=h)).json()["former_users"]
    assert former[0]["deactivated_on"] == (NOW - timedelta(days=400)).date().isoformat()


async def test_user_retention_setting(client, db_session):
    tenant, h = await _firm(client, db_session)
    staff = await add_user(db_session, tenant.id, email="staff@a.in")
    staff_id = staff.id
    await _deactivate(client, h, staff_id)
    await _set_deactivated(db_session, staff_id, datetime(2025, 6, 10, 6, 0, tzinfo=timezone.utc))
    former = (await client.get("/api/retention", headers=h)).json()["former_users"]
    assert former[0]["remove_after"] == "2027-06-10" and not former[0]["due"]

    for bad in (0, 121):
        assert (await client.patch("/api/retention/settings", json={"user_retention_months": bad}, headers=h)).status_code == 422
    res = await client.patch("/api/retention/settings", json={"user_retention_months": 12}, headers=h)
    assert res.status_code == 200 and res.json()["user_retention_months"] == 12
    assert res.json()["former_users"][0]["remove_after"] == "2026-06-10" and res.json()["former_users"][0]["due"]
    assert res.json()["auto_delete_expired"] is False  # untouched
    await client.patch("/api/retention/settings", json={"user_retention_months": 12}, headers=h)  # unchanged
    entries = [e for e in await _audit(db_session, AuditAction.RETENTION_UPDATED, tenant.id) if e.entity_type == "Tenant"]
    assert [(e.old_value, e.new_value) for e in entries] == [({"user_retention_months": 24}, {"user_retention_months": 12})]


# ─── Manual anonymisation ───────────────────────────────────────────────────────────────

async def test_anonymise_former_user(client, db_session):
    tenant, h = await _firm(client, db_session)
    staff = await add_user(db_session, tenant.id, email="staff@a.in", password="Password123!")
    staff_id, tenant_id = staff.id, tenant.id
    # Something the person did earlier stays in the audit log under their email.
    sh = await login(client, "staff@a.in", "Password123!")
    assert (await client.post("/api/clients", json={"name": "Staff Client"}, headers=sh)).status_code == 201
    earlier = (await db_session.execute(select(func.count(AuditLog.id)).where(AuditLog.user_email == "staff@a.in"))).scalar_one()
    assert earlier >= 1
    await _token(db_session, staff_id, raw="a")
    await _token(db_session, staff_id, used_days_ago=1, raw="b")

    url = f"/api/retention/users/{staff_id}/anonymise"
    assert (await client.post(url, json={"reason": "Erasure request"}, headers=h)).status_code == 409  # still active
    await _deactivate(client, h, staff_id)
    assert (await client.post(url, json={"reason": " x "}, headers=h)).status_code == 422
    assert (await client.post(url, json={}, headers=h)).status_code == 422

    res = await client.post(url, json={"reason": "Erasure request under the DPDP Act"}, headers=h)
    assert res.status_code == 200, res.text
    assert res.json()["former_users"] == []

    user = (await db_session.execute(select(User).where(User.id == staff_id))).scalar_one()
    await db_session.refresh(user)
    assert user.full_name == ANONYMISED_NAME and user.email.endswith("@anonymised.invalid") and "staff" not in user.email
    assert user.anonymised_at is not None and not user.is_active
    assert (await db_session.execute(select(func.count(AuthToken.id)).where(AuthToken.user_id == staff_id))).scalar_one() == 0
    assert (await client.post("/api/auth/login", json={"email": "staff@a.in", "password": "Password123!"})).status_code == 401
    assert (await client.post("/api/auth/login", json={"email": user.email, "password": "Password123!"})).status_code in (401, 422)

    [entry] = await _audit(db_session, AuditAction.USER_ANONYMISED, tenant_id)
    assert entry.entity_id == staff_id and entry.user_email == "admin@a.in"
    assert entry.new_value["mode"] == "manual" and entry.new_value["email_links_deleted"] == 2
    assert entry.new_value["reason"] == "Erasure request under the DPDP Act"
    assert "staff@a.in" not in str(entry.old_value) + str(entry.new_value) and "Staff" not in str(entry.old_value)
    assert (await db_session.execute(select(func.count(AuditLog.id)).where(AuditLog.user_email == "staff@a.in"))).scalar_one() == earlier

    team = {m["id"]: m for m in (await client.get("/api/tenants/me/users", headers=h)).json()}
    assert team[str(staff_id)]["full_name"] == ANONYMISED_NAME and team[str(staff_id)]["anonymised_at"] is not None
    for body in ({"is_active": True}, {"role": "admin"}, {"full_name": "Back Again"}):
        assert (await client.patch(f"/api/tenants/me/users/{staff_id}", json=body, headers=h)).status_code == 409
    assert (await client.post(url, json={"reason": "Again"}, headers=h)).status_code == 409
    assert len(await _audit(db_session, AuditAction.USER_ANONYMISED, tenant_id)) == 1


async def test_only_admins_of_the_same_firm_can_anonymise(client, db_session):
    tenant, h = await _firm(client, db_session)
    staff = await add_user(db_session, tenant.id, email="staff@a.in")
    reviewer = await add_user(db_session, tenant.id, email="rev@a.in", role=UserRole.REVIEWER)
    viewer = await add_user(db_session, tenant.id, email="view@a.in", role=UserRole.VIEWER)
    staff_id = staff.id
    await _deactivate(client, h, staff_id)
    url = f"/api/retention/users/{staff_id}/anonymise"
    for who in (reviewer, viewer):
        uh = await login(client, who.email, "Password123!")
        assert (await client.post(url, json={"reason": "Erasure request"}, headers=uh)).status_code == 403
        assert (await client.patch("/api/retention/settings", json={"user_retention_months": 6}, headers=uh)).status_code == 403
    _, hb = await _firm(client, db_session, "Firm B", "admin@b.in")
    assert (await client.post(url, json={"reason": "Erasure request"}, headers=hb)).status_code == 404
    assert (await client.get("/api/retention", headers=hb)).json()["former_users"] == []
    assert (await client.post(f"/api/retention/users/{UUID(int=1)}/anonymise", json={"reason": "x y z"}, headers=h)).status_code == 404
    still = (await db_session.execute(select(User).where(User.id == staff_id))).scalar_one()
    assert still.anonymised_at is None


# ─── Daily job ──────────────────────────────────────────────────────────────────────────

async def test_job_anonymises_due_former_users_only_when_turned_on(client, db_session):
    ta, ha = await _firm(client, db_session, "Firm A", "admin@a.in")
    tb, hb = await _firm(client, db_session, "Firm B", "admin@b.in")
    ta_id, tb_id = ta.id, tb.id
    old = await add_user(db_session, ta_id, email="old@a.in")
    recent = await add_user(db_session, ta_id, email="recent@a.in")
    b_old = await add_user(db_session, tb_id, email="old@b.in")
    old_id, recent_id, b_old_id = old.id, recent.id, b_old.id
    for uid, hh in ((old_id, ha), (recent_id, ha), (b_old_id, hb)):
        await _deactivate(client, hh, uid)
    await _set_deactivated(db_session, old_id, datetime(2024, 12, 2, 6, 0, tzinfo=timezone.utc))     # kept until 2 Dec 2026
    await _set_deactivated(db_session, recent_id, datetime(2025, 1, 15, 6, 0, tzinfo=timezone.utc))  # kept until 15 Jan 2027
    await _set_deactivated(db_session, b_old_id, datetime(2020, 1, 1, 6, 0, tzinfo=timezone.utc))

    # Off by default: nothing happens.
    assert await run_user_anonymisation(db_session, TODAY) == []
    await client.patch("/api/retention/settings", json={"auto_delete_expired": True}, headers=ha)

    dry = await run_user_anonymisation(db_session, TODAY, dry_run=True)
    assert [(r.tenant_name, [u["email"] for u in r.anonymised]) for r in dry] == [("Firm A", ["old@a.in"])]
    assert await _audit(db_session, AuditAction.USER_ANONYMISED) == []

    runs = await run_user_anonymisation(db_session, TODAY)
    assert [(r.tenant_name, [u["user_id"] for u in r.anonymised]) for r in runs] == [("Firm A", [str(old_id)])]
    users = {u.id: u for u in (await db_session.execute(select(User))).scalars().all()}
    for u in users.values():
        await db_session.refresh(u)
    assert users[old_id].anonymised_at is not None
    assert users[recent_id].anonymised_at is None and users[b_old_id].anonymised_at is None
    [entry] = await _audit(db_session, AuditAction.USER_ANONYMISED)
    assert entry.tenant_id == ta_id and entry.user_email == SYSTEM_USER_EMAIL and entry.new_value["mode"] == "automatic"
    assert entry.old_value["remove_after"] == "2026-12-02"

    # Nothing left to do on a second run; an inactive firm is skipped even with the setting on.
    assert [r.anonymised for r in await run_user_anonymisation(db_session, TODAY)] == [[]]
    firm_b = (await db_session.execute(select(Tenant).where(Tenant.id == tb_id))).scalar_one()
    firm_b.auto_delete_expired, firm_b.is_active = True, False
    await db_session.commit()
    assert [r.tenant_name for r in await run_user_anonymisation(db_session, TODAY)] == ["Firm A"]


async def test_spent_email_links_are_deleted_after_keep_days(client, db_session):
    ta, _ = await _firm(client, db_session, "Firm A", "admin@a.in")
    tb, _ = await _firm(client, db_session, "Firm B", "admin@b.in")
    ua = (await db_session.execute(select(User).where(User.tenant_id == ta.id))).scalar_one()
    ub = (await db_session.execute(select(User).where(User.tenant_id == tb.id))).scalar_one()
    gone = [
        await _token(db_session, ua.id, used_days_ago=31, raw="1"),
        await _token(db_session, ub.id, expired_days_ago=31, raw="2"),
    ]
    kept = [
        await _token(db_session, ua.id, raw="3"),                       # live link
        await _token(db_session, ua.id, used_days_ago=29, raw="4"),     # used recently
        await _token(db_session, ub.id, expired_days_ago=29, raw="5"),  # expired recently
    ]
    assert await purge_spent_links(db_session, NOW, 30, dry_run=True) == 2
    assert (await db_session.execute(select(func.count(AuthToken.id)))).scalar_one() == 5
    assert await purge_spent_links(db_session, NOW, 30) == 2
    left = set((await db_session.execute(select(AuthToken.id))).scalars().all())
    assert left == set(kept) and not left & set(gone)
    assert await purge_spent_links(db_session, NOW, 30) == 0
    # The live reset flow still works after a clean-up.
    assert (await client.post("/api/auth/forgot-password", json={"email": "admin@a.in"})).status_code == 200
