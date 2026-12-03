"""Data retention: expiry dates, legal holds, deletion, automatic deletion, roles and isolation."""

from datetime import date

import pytest
from sqlalchemy import func, select

from app.models.audit import AuditAction, AuditLog
from app.models.reconciliation import GSTR2BRecord, MatchResult, PRRecord, ReconciliationSession
from app.models.tenant import Tenant
from app.models.user import UserRole
from app.routers import retention as retention_router
from app.services.retention import SYSTEM_USER_EMAIL, expiry_date, is_past_retention, run_automatic_deletion
from tests.conftest import add_user, create_tenant_with_user, login, make_excel_bytes, new_client
from tests.test_ims import G_H, PR_H

TODAY = date(2026, 12, 3)
SUPPLIER = "29GGGGG1314R9Z6"


@pytest.fixture(autouse=True)
def _fixed_today(monkeypatch):
    monkeypatch.setattr(retention_router, "today_ist", lambda: TODAY)


# ─── Expiry calculation ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    "year, month, months, expected",
    [
        (2020, 3, 72, date(2026, 3, 31)),
        (2019, 12, 72, date(2025, 12, 31)),   # year boundary
        (2024, 2, 12, date(2025, 2, 28)),     # leap February → non-leap February
        (2023, 2, 12, date(2024, 2, 29)),     # non-leap February → leap February
        (2024, 2, 48, date(2028, 2, 29)),     # leap → leap
        (2020, 1, 1, date(2020, 2, 29)),      # 31st → end of a short month
        (2021, 4, 6, date(2021, 10, 31)),     # 30th → 31st
        (2021, 8, 1, date(2021, 9, 30)),      # 31st → 30th
    ],
)
def test_expiry_date_at_month_ends_and_leap_years(year, month, months, expected):
    assert expiry_date(year, month, months) == expected


def test_past_retention_only_after_the_expiry_day():
    expiry = expiry_date(2020, 3, 72)  # 31 Mar 2026
    assert not is_past_retention(2020, 3, 72, expiry)
    assert is_past_retention(2020, 3, 72, date(2026, 4, 1))
    assert not is_past_retention(2020, 3, 72, date(2026, 3, 30))


# ─── Helpers ─────────────────────────────────────────────────────────────────────────────

async def _session(client, h, cid, month, year, *, rows=True):
    res = await client.post(
        "/api/reconciliations/sessions",
        json={"client_id": cid, "period_month": month, "period_year": year, "name": f"{month}/{year}"},
        headers=h,
    )
    assert res.status_code == 201, res.text
    sid = res.json()["id"]
    if rows:
        d = f"10/{month:02d}/{year}"
        pr = [[SUPPLIER, "Alpha", f"P-{month}-1", d, 1000, 180], [SUPPLIER, "Alpha", f"P-{month}-2", d, 500, 90]]
        g = [[SUPPLIER, "Alpha", f"P-{month}-1", d, 1000, 180, "N"]]
        await client.post(f"/api/reconciliations/sessions/{sid}/upload/pr", files={"file": ("pr.xlsx", make_excel_bytes(PR_H, pr))}, headers=h)
        await client.post(f"/api/reconciliations/sessions/{sid}/upload/gstr2b", files={"file": ("2b.xlsx", make_excel_bytes(G_H, g))}, headers=h)
        assert (await client.post(f"/api/reconciliations/sessions/{sid}/run-matching", headers=h)).status_code == 200
    return sid


async def _audit_count(db, action: AuditAction, tenant_id=None) -> int:
    q = select(func.count(AuditLog.id)).where(AuditLog.action == action)
    if tenant_id is not None:
        q = q.where(AuditLog.tenant_id == tenant_id)
    return (await db.execute(q)).scalar_one()


async def _rows(db, sid) -> tuple[int, int, int, int]:
    from uuid import UUID

    sid = UUID(sid)
    counts = []
    for model in (PRRecord, GSTR2BRecord, MatchResult):
        counts.append((await db.execute(select(func.count(model.id)).where(model.session_id == sid))).scalar_one())
    counts.append((await db.execute(select(func.count(ReconciliationSession.id)).where(ReconciliationSession.id == sid))).scalar_one())
    return tuple(counts)


async def _firm(client, db_session, name="Firm A", email="admin@a.in"):
    tenant, _ = await create_tenant_with_user(db_session, tenant_name=name, email=email)
    h = await login(client, email, "AdminPass123!")
    cid = await new_client(client, h, f"{name} Client")
    return tenant, h, cid


# ─── Listing, holds and manual deletion ──────────────────────────────────────────────────

async def test_overview_hold_and_manual_deletion(client, db_session):
    tenant, h, cid = await _firm(client, db_session)
    old = await _session(client, h, cid, 4, 2018)        # expired 30 Apr 2024
    held = await _session(client, h, cid, 5, 2020)       # expired 31 May 2026
    soon = await _session(client, h, cid, 2, 2021)       # expires 28 Feb 2027 (within 90 days)
    await _session(client, h, cid, 6, 2024, rows=False)  # far away: not listed

    res = await client.post(f"/api/retention/sessions/{held}/hold", json={"reason": "Assessment pending"}, headers=h)
    assert res.status_code == 200 and res.json()["legal_hold"] is True and res.json()["deletable"] is False
    assert (await client.post(f"/api/retention/sessions/{held}/hold", json={"reason": "again"}, headers=h)).status_code == 409

    ov = (await client.get("/api/retention", headers=h)).json()
    assert ov["auto_delete_expired"] is False and ov["warning_days"] == 90
    expired = {i["session_id"]: i for i in ov["expired"]}
    assert set(expired) == {old, held}
    assert expired[old]["deletable"] is True and expired[old]["expiry_date"] == "2024-04-30"
    assert (expired[old]["pr_records"], expired[old]["gstr2b_records"]) == (2, 1) and expired[old]["match_results"] >= 2
    assert expired[held]["deletable"] is False and expired[held]["legal_hold_reason"] == "Assessment pending"
    assert [i["session_id"] for i in ov["expiring"]] == [soon]
    assert ov["clients"][0]["retention_months"] == 72

    # Held, not yet expired, and empty reasons are refused; nothing is deleted.
    assert (await client.post("/api/retention/delete", json={"session_ids": [old, held], "reason": "Retention ended"}, headers=h)).status_code == 409
    assert (await client.post("/api/retention/delete", json={"session_ids": [soon], "reason": "Retention ended"}, headers=h)).status_code == 400
    blank = await client.post("/api/retention/delete", json={"session_ids": [old], "reason": "  "}, headers=h)
    assert blank.status_code == 422 and "reason" in blank.json()["errors"][0]["msg"]
    assert (await _rows(db_session, old))[3] == 1
    # The ordinary draft delete respects the hold too.
    draft = await _session(client, h, cid, 7, 2019, rows=False)
    await client.post(f"/api/retention/sessions/{draft}/hold", json={"reason": "Notice received"}, headers=h)
    assert (await client.delete(f"/api/reconciliations/sessions/{draft}", headers=h)).status_code == 409

    before = (await db_session.execute(select(func.count(AuditLog.id)).where(AuditLog.session_id.is_not(None)))).scalar_one()
    res = await client.post("/api/retention/delete", json={"session_ids": [old], "reason": "Retention period ended"}, headers=h)
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["sessions"] == 1 and (out["pr_records"], out["gstr2b_records"]) == (2, 1)
    assert out["records"] == out["pr_records"] + out["gstr2b_records"] + out["match_results"]
    assert await _rows(db_session, old) == (0, 0, 0, 0)
    # Earlier audit entries of the deleted session are kept, plus one for the deletion.
    after = (await db_session.execute(select(func.count(AuditLog.id)).where(AuditLog.session_id.is_not(None)))).scalar_one()
    assert after == before + 1
    entry = (await db_session.execute(select(AuditLog).where(AuditLog.action == AuditAction.RETENTION_DELETED))).scalar_one()
    assert str(entry.entity_id) == old and entry.user_email == "admin@a.in"
    assert entry.old_value["period"] == "04/2018" and entry.old_value["client_name"] == "Firm A Client"
    assert entry.old_value["pr_records"] == 2 and entry.new_value == {"deleted": True, "mode": "manual", "reason": "Retention period ended"}

    # Release, then the expired session can go.
    rel = await client.post(f"/api/retention/sessions/{held}/release", headers=h)
    assert rel.status_code == 200 and rel.json()["legal_hold"] is False and rel.json()["deletable"] is True
    assert (await client.post(f"/api/retention/sessions/{held}/release", headers=h)).status_code == 409
    assert (await client.post("/api/retention/delete", json={"session_ids": [held], "reason": "Retention period ended"}, headers=h)).status_code == 200
    assert await _rows(db_session, held) == (0, 0, 0, 0)
    assert await _rows(db_session, soon) != (0, 0, 0, 0)


async def test_client_retention_setting_changes_expiry(client, db_session):
    _, h, cid = await _firm(client, db_session)
    sid = await _session(client, h, cid, 2, 2021, rows=False)  # 72 months → 28 Feb 2027
    assert (await client.patch(f"/api/retention/clients/{cid}", json={"retention_months": 0}, headers=h)).status_code == 422
    res = await client.patch(f"/api/retention/clients/{cid}", json={"retention_months": 60}, headers=h)
    assert res.status_code == 200 and res.json()["retention_months"] == 60
    ov = (await client.get("/api/retention", headers=h)).json()
    assert [(i["session_id"], i["expiry_date"]) for i in ov["expired"]] == [(sid, "2026-02-28")]
    assert (await client.get(f"/api/clients/{cid}", headers=h)).json()["retention_months"] == 60


# ─── Roles and firm isolation ────────────────────────────────────────────────────────────

async def test_reviewers_and_viewers_cannot_manage_retention(client, db_session):
    tenant, h, cid = await _firm(client, db_session)
    sid = await _session(client, h, cid, 4, 2018, rows=False)
    for role, email in ((UserRole.REVIEWER, "rev@a.in"), (UserRole.VIEWER, "view@a.in")):
        await add_user(db_session, tenant.id, email=email, role=role)
        u = await login(client, email, "Password123!")
        calls = [
            client.get("/api/retention", headers=u),
            client.patch("/api/retention/settings", json={"auto_delete_expired": True}, headers=u),
            client.patch(f"/api/retention/clients/{cid}", json={"retention_months": 12}, headers=u),
            client.post(f"/api/retention/sessions/{sid}/hold", json={"reason": "Assessment"}, headers=u),
            client.post(f"/api/retention/sessions/{sid}/release", headers=u),
            client.post("/api/retention/delete", json={"session_ids": [sid], "reason": "Retention ended"}, headers=u),
        ]
        for call in calls:
            assert (await call).status_code == 403
    assert await _rows(db_session, sid) == (0, 0, 0, 1)
    assert await _audit_count(db_session, AuditAction.RETENTION_UPDATED) == 0


async def test_firms_cannot_see_or_delete_each_others_sessions(client, db_session):
    _, ha, cid_a = await _firm(client, db_session, "Firm A", "admin@a.in")
    _, hb, cid_b = await _firm(client, db_session, "Firm B", "admin@b.in")
    a_sid = await _session(client, ha, cid_a, 4, 2018)
    b_sid = await _session(client, hb, cid_b, 4, 2018)

    ov_b = (await client.get("/api/retention", headers=hb)).json()
    assert [i["session_id"] for i in ov_b["expired"]] == [b_sid]
    assert [c["id"] for c in ov_b["clients"]] == [cid_b]
    for call in (
        client.post(f"/api/retention/sessions/{a_sid}/hold", json={"reason": "Assessment"}, headers=hb),
        client.post(f"/api/retention/sessions/{a_sid}/release", headers=hb),
        client.patch(f"/api/retention/clients/{cid_a}", json={"retention_months": 12}, headers=hb),
        # A mixed request is refused as a whole.
        client.post("/api/retention/delete", json={"session_ids": [b_sid, a_sid], "reason": "Retention ended"}, headers=hb),
    ):
        assert (await call).status_code == 404
    assert (await _rows(db_session, a_sid))[3] == 1 and (await _rows(db_session, b_sid))[3] == 1


# ─── Automatic deletion ──────────────────────────────────────────────────────────────────

async def test_automatic_deletion_respects_setting_hold_and_dry_run(client, db_session):
    ta, ha, cid_a = await _firm(client, db_session, "Firm A", "admin@a.in")
    tb, hb, cid_b = await _firm(client, db_session, "Firm B", "admin@b.in")
    ta_id, tb_id = ta.id, tb.id  # the job commits / rolls back the shared test session
    a_old = await _session(client, ha, cid_a, 4, 2018)
    a_held = await _session(client, ha, cid_a, 5, 2018)
    a_recent = await _session(client, ha, cid_a, 4, 2024, rows=False)
    b_old = await _session(client, hb, cid_b, 4, 2018)
    await client.post(f"/api/retention/sessions/{a_held}/hold", json={"reason": "Appeal pending"}, headers=ha)

    # Off by default: nothing happens.
    assert await run_automatic_deletion(db_session, TODAY) == []
    assert (await client.patch("/api/retention/settings", json={"auto_delete_expired": True}, headers=ha)).json()["auto_delete_expired"] is True

    audit_before = await _audit_count(db_session, AuditAction.RETENTION_DELETED)
    dry = await run_automatic_deletion(db_session, TODAY, dry_run=True)
    assert [(r.tenant_name, r.summary.sessions, r.skipped_on_hold) for r in dry] == [("Firm A", 1, 1)]
    assert dry[0].summary.deleted[0]["session_id"] == a_old and dry[0].summary.pr_records == 2
    assert (await _rows(db_session, a_old))[3] == 1
    assert await _audit_count(db_session, AuditAction.RETENTION_DELETED) == audit_before

    runs = await run_automatic_deletion(db_session, TODAY)
    assert [(r.tenant_name, r.summary.sessions, r.skipped_on_hold) for r in runs] == [("Firm A", 1, 1)]
    assert await _rows(db_session, a_old) == (0, 0, 0, 0)
    for kept in (a_held, a_recent, b_old):
        assert (await _rows(db_session, kept))[3] == 1
    entry = (await db_session.execute(select(AuditLog).where(AuditLog.action == AuditAction.RETENTION_DELETED))).scalar_one()
    assert entry.tenant_id == ta_id and entry.user_email == SYSTEM_USER_EMAIL and entry.new_value["mode"] == "automatic"

    # An inactive firm is skipped even with the setting on.
    firm_b = (await db_session.execute(select(Tenant).where(Tenant.id == tb_id))).scalar_one()
    firm_b.auto_delete_expired, firm_b.is_active = True, False
    await db_session.commit()
    assert [r.tenant_name for r in await run_automatic_deletion(db_session, TODAY)] == ["Firm A"]
    assert (await _rows(db_session, b_old))[3] == 1


# ─── Exactly one audit entry per action ──────────────────────────────────────────────────

async def test_each_retention_action_writes_exactly_one_audit_entry(client, db_session):
    tenant, h, cid = await _firm(client, db_session)
    s1 = await _session(client, h, cid, 4, 2018, rows=False)
    s2 = await _session(client, h, cid, 5, 2018, rows=False)

    async def counts():
        return [await _audit_count(db_session, a, tenant.id) for a in (
            AuditAction.RETENTION_UPDATED, AuditAction.LEGAL_HOLD_SET,
            AuditAction.LEGAL_HOLD_RELEASED, AuditAction.RETENTION_DELETED)]

    assert await counts() == [0, 0, 0, 0]
    await client.patch(f"/api/retention/clients/{cid}", json={"retention_months": 96}, headers=h)
    assert await counts() == [1, 0, 0, 0]
    await client.patch(f"/api/retention/clients/{cid}", json={"retention_months": 96}, headers=h)  # unchanged
    await client.patch("/api/retention/settings", json={"auto_delete_expired": False}, headers=h)  # unchanged
    assert await counts() == [1, 0, 0, 0]
    await client.patch("/api/retention/settings", json={"auto_delete_expired": True}, headers=h)
    assert await counts() == [2, 0, 0, 0]
    await client.patch(f"/api/retention/clients/{cid}", json={"retention_months": 72}, headers=h)
    assert await counts() == [3, 0, 0, 0]
    await client.post(f"/api/retention/sessions/{s1}/hold", json={"reason": "Assessment pending"}, headers=h)
    assert await counts() == [3, 1, 0, 0]
    await client.post(f"/api/retention/sessions/{s1}/release", headers=h)
    assert await counts() == [3, 1, 1, 0]
    res = await client.post("/api/retention/delete", json={"session_ids": [s1, s2, s1], "reason": "Retention ended"}, headers=h)
    assert res.status_code == 200 and res.json()["sessions"] == 2
    assert await counts() == [3, 1, 1, 2]
    released = (await db_session.execute(select(AuditLog).where(AuditLog.action == AuditAction.LEGAL_HOLD_RELEASED))).scalar_one()
    assert released.old_value["reason"] == "Assessment pending"


async def test_custom_validator_errors_return_422_not_500(client, db_session):
    _, h, _ = await _firm(client, db_session)
    res = await client.post("/api/clients", json={"name": " a "}, headers=h)
    assert res.status_code == 422 and "at least 2 characters" in res.json()["errors"][0]["msg"]
