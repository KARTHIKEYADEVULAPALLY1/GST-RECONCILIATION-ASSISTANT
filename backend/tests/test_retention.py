"""Data retention: expiry dates, legal holds, deletion, automatic deletion, roles and isolation."""

from datetime import date

import pytest
from sqlalchemy import func, select

from app.models.audit import AuditAction, AuditLog
from app.models.reconciliation import GSTR2BRecord, MatchResult, PRRecord, ReconciliationSession
from app.models.tenant import Tenant
from app.models.user import UserRole
from app.routers import retention as retention_router
from app.services.retention import (
    SYSTEM_USER_EMAIL,
    add_months,
    compute_expiry,
    expiry_date,
    financial_year_start,
    is_past_retention,
    run_automatic_deletion,
    statutory_due_date,
)
from tests.conftest import add_user, create_tenant_with_user, login, make_excel_bytes, new_client
from tests.test_ims import G_H, PR_H

TODAY = date(2026, 12, 3)
SUPPLIER = "29GGGGG1314R9Z6"


@pytest.fixture(autouse=True)
def _fixed_today(monkeypatch):
    monkeypatch.setattr(retention_router, "today_ist", lambda: TODAY)


# ─── Expiry calculation ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    "year, month, expected",
    [
        (2024, 4, date(2031, 12, 31)),   # first month of FY 2024-25 (due 31 Dec 2025)
        (2025, 3, date(2031, 12, 31)),   # last month of the same FY: same day
        (2025, 1, date(2031, 12, 31)),   # January belongs to the FY that started the April before
        (2024, 3, date(2030, 12, 31)),   # FY boundary: March 2024 is FY 2023-24 ...
        (2025, 4, date(2032, 12, 31)),   # ... and April 2025 is FY 2025-26
        (2017, 7, date(2024, 12, 31)),   # GST's first month, FY 2017-18
    ],
)
def test_expiry_follows_the_annual_return_due_date(year, month, expected):
    assert expiry_date(year, month, 72) == expected


def test_all_twelve_months_of_a_financial_year_expire_together():
    months = [(2024, m) for m in range(4, 13)] + [(2025, m) for m in range(1, 4)]
    assert {expiry_date(y, m, 72) for y, m in months} == {date(2031, 12, 31)}
    assert financial_year_start(2025, 3) == 2024 and financial_year_start(2025, 4) == 2025
    assert statutory_due_date(2024) == date(2025, 12, 31)


def test_expiry_basis_text():
    assert compute_expiry(2024, 4, 72).basis == "FY 2024-25, annual return due 31 Dec 2025, + 72 months"
    extended = compute_expiry(2019, 6, 72, due_date_override=date(2021, 3, 31))
    assert extended.expiry == date(2027, 3, 31) and extended.due_date_extended
    assert extended.basis == "FY 2019-20, annual return due 31 Mar 2021 (extended), + 72 months"
    held = compute_expiry(2018, 4, 72, disposal_date=date(2026, 6, 15))
    assert held.normal_expiry == date(2025, 12, 31) and held.expiry == date(2027, 6, 15)
    assert held.basis.endswith("proceeding disposed of 15 Jun 2026, + 12 months = 15 Jun 2027; the later date applies")


def test_leap_years_and_overrides():
    # A due date extended to 29 Feb: + 72 months lands in a non-leap February, + 48 in a leap one.
    assert expiry_date(2022, 6, 72, due_date_override=date(2024, 2, 29)) == date(2030, 2, 28)
    assert expiry_date(2022, 6, 48, due_date_override=date(2024, 2, 29)) == date(2028, 2, 29)
    assert add_months(date(2024, 2, 29), 12) == date(2025, 2, 28)
    # Disposal on 29 Feb 2028 keeps the data until 28 Feb 2029.
    assert expiry_date(2018, 4, 72, disposal_date=date(2028, 2, 29)) == date(2029, 2, 28)
    # An override earlier than the statutory date is ignored; a disposal date that ends
    # earlier than normal retention doesn't shorten it.
    assert expiry_date(2024, 4, 72, due_date_override=date(2025, 6, 30)) == date(2031, 12, 31)
    assert expiry_date(2018, 4, 72, disposal_date=date(2019, 1, 1)) == date(2025, 12, 31)


def test_past_retention_only_after_the_expiry_day():
    assert not is_past_retention(2024, 4, 72, date(2031, 12, 31))
    assert is_past_retention(2024, 4, 72, date(2032, 1, 1))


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
    old = await _session(client, h, cid, 4, 2018)        # FY 2018-19: expired 31 Dec 2025
    held = await _session(client, h, cid, 5, 2018)       # same FY
    soon = await _session(client, h, cid, 6, 2019)       # FY 2019-20: expires 31 Dec 2026 (within 90 days)
    await _session(client, h, cid, 6, 2024, rows=False)  # far away: not listed

    res = await client.post(f"/api/retention/sessions/{held}/hold", json={"reason": "Assessment pending"}, headers=h)
    assert res.status_code == 200 and res.json()["legal_hold"] is True and res.json()["deletable"] is False
    assert (await client.post(f"/api/retention/sessions/{held}/hold", json={"reason": "again"}, headers=h)).status_code == 409

    ov = (await client.get("/api/retention", headers=h)).json()
    assert ov["auto_delete_expired"] is False and ov["warning_days"] == 90
    expired = {i["session_id"]: i for i in ov["expired"]}
    assert set(expired) == {old, held}
    assert expired[old]["deletable"] is True and expired[old]["expiry_date"] == "2025-12-31"
    assert expired[old]["expiry_basis"] == "FY 2018-19, annual return due 31 Dec 2019, + 72 months"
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
    rel = await client.post(f"/api/retention/sessions/{held}/release", json={"disposal_date": "2019-06-30"}, headers=h)
    assert rel.status_code == 200 and rel.json()["legal_hold"] is False and rel.json()["deletable"] is True
    assert (await client.post(f"/api/retention/sessions/{held}/release", json={"disposal_date": "2019-06-30"}, headers=h)).status_code == 409
    assert (await client.post("/api/retention/delete", json={"session_ids": [held], "reason": "Retention period ended"}, headers=h)).status_code == 200
    assert await _rows(db_session, held) == (0, 0, 0, 0)
    assert await _rows(db_session, soon) != (0, 0, 0, 0)


async def test_client_retention_setting_changes_expiry(client, db_session):
    _, h, cid = await _firm(client, db_session)
    sid = await _session(client, h, cid, 2, 2021, rows=False)  # FY 2020-21: 72 months → 31 Dec 2027
    assert (await client.patch(f"/api/retention/clients/{cid}", json={"retention_months": 0}, headers=h)).status_code == 422
    res = await client.patch(f"/api/retention/clients/{cid}", json={"retention_months": 48}, headers=h)
    assert res.status_code == 200 and res.json()["retention_months"] == 48
    ov = (await client.get("/api/retention", headers=h)).json()
    assert [(i["session_id"], i["expiry_date"]) for i in ov["expired"]] == [(sid, "2025-12-31")]
    assert (await client.get(f"/api/clients/{cid}", headers=h)).json()["retention_months"] == 48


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
            client.post(f"/api/retention/sessions/{sid}/release", json={"disposal_date": "2019-06-30"}, headers=u),
            client.put("/api/retention/due-dates/2018", json={"due_date": "2020-12-31"}, headers=u),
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
        client.post(f"/api/retention/sessions/{a_sid}/release", json={"disposal_date": "2019-06-30"}, headers=hb),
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


# ─── Section 36: due-date overrides and disposal dates ──────────────────────────────────

async def test_due_date_override_can_only_move_later(client, db_session):
    tenant, h, cid = await _firm(client, db_session)
    sid = await _session(client, h, cid, 4, 2018, rows=False)   # FY 2018-19, statutory due 31 Dec 2019

    async def overrides():
        return await _audit_count(db_session, AuditAction.RETENTION_UPDATED, tenant.id)

    due = {d["financial_year_start"]: d for d in (await client.get("/api/retention", headers=h)).json()["due_dates"]}
    assert due[2018]["due_date"] == "2019-12-31" and not due[2018]["extended"] and due[2018]["session_count"] == 1

    earlier = await client.put("/api/retention/due-dates/2018", json={"due_date": "2019-06-30"}, headers=h)
    assert earlier.status_code == 400 and "later" in earlier.json()["detail"]
    same = await client.put("/api/retention/due-dates/2018", json={"due_date": "2019-12-31"}, headers=h)
    assert same.status_code == 200 and await overrides() == 0

    later = await client.put("/api/retention/due-dates/2018", json={"due_date": "2020-12-31"}, headers=h)
    assert later.status_code == 200, later.text
    assert later.json()["due_date"] == "2020-12-31" and later.json()["extended"] is True
    assert await overrides() == 1
    entry = (await db_session.execute(select(AuditLog).where(
        AuditLog.action == AuditAction.RETENTION_UPDATED, AuditLog.entity_type == "AnnualReturnDueDate"))).scalar_one()
    assert entry.old_value["due_date"] == "2019-12-31" and entry.new_value["due_date"] == "2020-12-31"

    # Back towards the statutory date, or anywhere before the override: refused.
    for d in ("2019-12-31", "2020-06-30"):
        assert (await client.put("/api/retention/due-dates/2018", json={"due_date": d}, headers=h)).status_code == 400
    assert await overrides() == 1

    # The session now expires 31 Dec 2026, so it is no longer past retention on 3 Dec 2026.
    overview = (await client.get("/api/retention", headers=h)).json()
    item = next(s for s in overview["expired"] + overview["expiring"] if s["session_id"] == sid)
    assert item["expiry_date"] == "2026-12-31" and not item["expired"]
    assert item["expiry_basis"] == "FY 2018-19, annual return due 31 Dec 2020 (extended), + 72 months"
    res = await client.post("/api/retention/delete", json={"session_ids": [sid], "reason": "Retention ended"}, headers=h)
    assert res.status_code == 400

    # Out-of-range years are rejected; another firm doesn't see the override.
    assert (await client.put("/api/retention/due-dates/2010", json={"due_date": "2020-12-31"}, headers=h)).status_code == 422
    _, hb, cid_b = await _firm(client, db_session, "Firm B", "admin@b.in")
    await _session(client, hb, cid_b, 4, 2018, rows=False)
    due_b = {d["financial_year_start"]: d for d in (await client.get("/api/retention", headers=hb)).json()["due_dates"]}
    assert due_b[2018]["due_date"] == "2019-12-31" and not due_b[2018]["extended"]


async def test_release_with_disposal_date_keeps_session_12_more_months(client, db_session, monkeypatch):
    tenant, h, cid = await _firm(client, db_session)
    tenant_id = tenant.id
    sid = await _session(client, h, cid, 4, 2018)   # normal expiry 31 Dec 2025: already past
    await client.post(f"/api/retention/sessions/{sid}/hold", json={"reason": "Appeal pending"}, headers=h)

    # The disposal date is required and may not be in the future.
    assert (await client.post(f"/api/retention/sessions/{sid}/release", headers=h)).status_code == 422
    future = await client.post(f"/api/retention/sessions/{sid}/release", json={"disposal_date": "2026-12-04"}, headers=h)
    assert future.status_code == 400

    rel = await client.post(f"/api/retention/sessions/{sid}/release", json={"disposal_date": "2026-06-15"}, headers=h)
    assert rel.status_code == 200, rel.text
    body = rel.json()
    assert body["legal_hold"] is False and body["hold_disposal_date"] == "2026-06-15"
    assert body["normal_expiry_date"] == "2025-12-31" and body["disposal_expiry_date"] == "2027-06-15"
    assert body["expiry_date"] == "2027-06-15" and body["expired"] is False
    assert "proceeding disposed of 15 Jun 2026, + 12 months = 15 Jun 2027" in body["expiry_basis"]
    overview = (await client.get("/api/retention", headers=h)).json()
    assert [i["session_id"] for i in overview["held"]] == [sid] and overview["expired"] == overview["expiring"] == []
    assert overview["held"][0]["hold_disposal_date"] == "2026-06-15"
    entry = (await db_session.execute(select(AuditLog).where(AuditLog.action == AuditAction.LEGAL_HOLD_RELEASED))).scalar_one()
    assert entry.new_value["disposal_date"] == "2026-06-15" and entry.new_value["keep_until"] == "2027-06-15"

    # Not deletable by hand or by the job until 15 Jun 2027 has passed.
    res = await client.post("/api/retention/delete", json={"session_ids": [sid], "reason": "Retention ended"}, headers=h)
    assert res.status_code == 400
    await client.patch("/api/retention/settings", json={"auto_delete_expired": True}, headers=h)
    assert [r.summary.sessions for r in await run_automatic_deletion(db_session, TODAY)] == [0]
    assert (await _rows(db_session, sid))[3] == 1
    assert [r.summary.sessions for r in await run_automatic_deletion(db_session, date(2027, 6, 15))] == [0]
    dry = await run_automatic_deletion(db_session, date(2027, 6, 16), dry_run=True)
    assert [r.summary.sessions for r in dry] == [1] and (await _rows(db_session, sid))[3] == 1
    runs = await run_automatic_deletion(db_session, date(2027, 6, 16))
    assert [r.summary.sessions for r in runs] == [1] and await _rows(db_session, sid) == (0, 0, 0, 0)
    deleted = (await db_session.execute(select(AuditLog).where(
        AuditLog.action == AuditAction.RETENTION_DELETED, AuditLog.tenant_id == tenant_id))).scalar_one()
    assert deleted.old_value["hold_disposal_date"] == "2026-06-15"
    assert deleted.old_value["financial_year"] == "2018-19"


async def test_old_disposal_date_leaves_normal_expiry_and_later_hold_keeps_latest(client, db_session):
    _, h, cid = await _firm(client, db_session)
    sid = await _session(client, h, cid, 4, 2018, rows=False)
    await client.post(f"/api/retention/sessions/{sid}/hold", json={"reason": "Appeal pending"}, headers=h)
    body = (await client.post(f"/api/retention/sessions/{sid}/release", json={"disposal_date": "2026-06-15"}, headers=h)).json()
    assert body["expiry_date"] == "2027-06-15"
    # A second hold released with an earlier disposal date does not shorten the period.
    await client.post(f"/api/retention/sessions/{sid}/hold", json={"reason": "Revision"}, headers=h)
    body = (await client.post(f"/api/retention/sessions/{sid}/release", json={"disposal_date": "2020-01-01"}, headers=h)).json()
    assert body["hold_disposal_date"] == "2026-06-15" and body["expiry_date"] == "2027-06-15"

    other = await _session(client, h, cid, 5, 2018, rows=False)
    await client.post(f"/api/retention/sessions/{other}/hold", json={"reason": "Appeal pending"}, headers=h)
    body = (await client.post(f"/api/retention/sessions/{other}/release", json={"disposal_date": "2020-01-01"}, headers=h)).json()
    assert body["expiry_date"] == "2025-12-31" and body["expired"] is True


async def test_automatic_deletion_uses_due_date_overrides(client, db_session):
    tenant, h, cid = await _firm(client, db_session)
    sid = await _session(client, h, cid, 4, 2018)
    await client.patch("/api/retention/settings", json={"auto_delete_expired": True}, headers=h)
    assert (await client.put("/api/retention/due-dates/2018", json={"due_date": "2020-12-31"}, headers=h)).status_code == 200
    # Due 31 Dec 2020 + 72 months = 31 Dec 2026: not yet past on 3 Dec 2026.
    assert [r.summary.sessions for r in await run_automatic_deletion(db_session, TODAY, dry_run=True)] == [0]
    assert [r.summary.sessions for r in await run_automatic_deletion(db_session, TODAY)] == [0]
    assert (await _rows(db_session, sid))[3] == 1
    assert [r.summary.sessions for r in await run_automatic_deletion(db_session, date(2027, 1, 1))] == [1]
    assert (await _rows(db_session, sid))[3] == 0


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
    await client.post(f"/api/retention/sessions/{s1}/release", json={"disposal_date": "2019-06-30"}, headers=h)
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
