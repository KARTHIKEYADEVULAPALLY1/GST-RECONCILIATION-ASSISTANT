"""IMS action recommendations, reviewer overrides, Section 16(4) deadlines and carry-forward."""

from datetime import date
from decimal import Decimal
import io

import openpyxl
import pytest

from app.models.reconciliation import MatchStatus
from app.models.user import UserRole
from app.services.ims import CarryMatch, carry_forward_status, itc_deadline, recommend
from tests.conftest import add_user, create_tenant_with_user, login, make_excel_bytes, new_client

M = MatchStatus
SUPPLIER = "29GGGGG1314R9Z6"


def _rec(match_status, engine_status=None, **kw):
    args = dict(
        match_status=match_status, engine_status=engine_status or match_status, reverse_charge=False,
        is_credit_note=False, itc_availability=None, override_action=None, override_note=None, carry=None,
    )
    args.update(kw)
    return recommend(**args)


@pytest.mark.parametrize(
    "match_status, engine_status, action, source",
    [
        (M.MATCHED, None, "accept", "engine"),
        (M.MATCHED_WITH_TOLERANCE, None, "accept", "engine"),
        (M.AMOUNT_MISMATCH, None, "pending", "engine"),
        (M.GSTR2B_ONLY, None, "pending", "engine"),
        (M.DUPLICATE_IN_GSTR2B, None, "pending", "engine"),
        (M.REJECTED_BY_REVIEWER, M.AMOUNT_MISMATCH, "reject", "reviewer"),
        (M.ACCEPTED_BY_REVIEWER, M.GSTR2B_ONLY, "accept", "reviewer"),
        (M.MANUALLY_LINKED, M.MATCHED, "accept", "reviewer"),
        (M.MANUALLY_LINKED, M.AMOUNT_MISMATCH, "pending", "reviewer"),
    ],
)
def test_recommendation_rules(match_status, engine_status, action, source):
    r = _rec(match_status, engine_status)
    assert (r.action, r.source) == (action, source)


def test_carry_forward_reverse_charge_override_and_warnings():
    carry = CarryMatch("s", 4, 2024, "INV-2", None, SUPPLIER, None, Decimal("1"), Decimal("1"), ("k", "invoice", "x"))
    r = _rec(M.GSTR2B_ONLY, carry=carry)
    assert (r.action, r.source) == ("accept", "carry_forward") and "Apr 2024" in r.reason
    assert any("does not by itself make the ITC eligible" in w for w in r.warnings)

    rcm = _rec(M.MATCHED, reverse_charge=True)
    assert (rcm.action, rcm.source) == ("not_in_ims", "reverse_charge")

    o = _rec(M.GSTR2B_ONLY, override_action="reject", override_note="Not our purchase")
    assert (o.action, o.source, o.reason, o.recommended_action) == ("reject", "override", "Not our purchase", "pending")

    cn = _rec(M.AMOUNT_MISMATCH, is_credit_note=True)
    assert any("credit notes" in w for w in cn.warnings)
    assert any("not available" in w for w in _rec(M.MATCHED, itc_availability="No").warnings)


@pytest.mark.parametrize(
    "invoice_date, expected",
    [
        (date(2024, 4, 10), date(2025, 11, 30)),   # FY 2024-25
        (date(2025, 3, 15), date(2025, 11, 30)),   # still FY 2024-25
        (date(2024, 3, 1), date(2024, 11, 30)),    # FY 2023-24
        (None, date(2025, 11, 30)),                # falls back to the period (Apr 2024)
    ],
)
def test_itc_deadline(invoice_date, expected):
    assert itc_deadline(invoice_date, 4, 2024) == expected


def test_carry_forward_status_and_deadlines():
    def item(n, d):
        return CarryMatch("s", 4, 2024, n, d, SUPPLIER, None, Decimal("1"), Decimal("1"), (SUPPLIER, "invoice", n))

    out = carry_forward_status(
        [item("A", date(2024, 4, 1)), item("B", date(2023, 4, 1)), item("C", date(2024, 4, 1))],
        {(SUPPLIER, "invoice", "C"): "rec-c"},
        current_month=6, current_year=2024, today=date(2025, 10, 15),
    )
    by = {s.item.invoice_number: s for s in out}
    assert by["C"].status == "found_this_month" and by["C"].found_record_id == "rec-c"
    assert by["A"].status == "still_missing" and by["A"].months_outstanding == 2
    assert by["A"].deadline_status == "due_soon" and by["A"].days_to_deadline == 46
    assert by["B"].deadline_status == "passed"
    assert out[0].item.invoice_number == "C"  # found items first


# ─── API: April → May → June for one client ─────────────────────────────────────────────

PR_H = ["Supplier GSTIN", "Supplier Name", "Invoice Number", "Invoice Date", "Taxable Value", "IGST"]
G_H = ["GSTIN of supplier", "Trade/Legal name", "Invoice number", "Invoice Date", "Taxable Value", "Integrated Tax", "Reverse charge"]


async def _month(client, h, cid, month, pr_rows, g_rows):
    sid = (await client.post(
        "/api/reconciliations/sessions",
        json={"client_id": cid, "period_month": month, "period_year": 2024, "name": f"m{month}"},
        headers=h,
    )).json()["id"]
    if pr_rows:
        await client.post(f"/api/reconciliations/sessions/{sid}/upload/pr", files={"file": ("pr.xlsx", make_excel_bytes(PR_H, pr_rows))}, headers=h)
    if g_rows:
        await client.post(f"/api/reconciliations/sessions/{sid}/upload/gstr2b", files={"file": ("2b.xlsx", make_excel_bytes(G_H, g_rows))}, headers=h)
    if pr_rows or g_rows:
        assert (await client.post(f"/api/reconciliations/sessions/{sid}/run-matching", headers=h)).status_code == 200
    return sid


def _by_no(items):
    return {i["invoice_number"]: i for i in items}


async def test_ims_flow_with_carry_forward_and_overrides(client, db_session):
    tenant, _ = await create_tenant_with_user(db_session, email="admin@a.in")
    await add_user(db_session, tenant.id, email="view@a.in", role=UserRole.VIEWER)
    h = await login(client, "admin@a.in", "AdminPass123!")
    v = await login(client, "view@a.in", "Password123!")
    cid = await new_client(client, h, "Acme", "27AAPFU0939F1ZV")

    april = await _month(client, h, cid, 4,
        [[SUPPLIER, "Alpha", "INV-1", "01/04/2024", 1000, 180],
         [SUPPLIER, "Alpha", "INV-2", "02/04/2024", 2000, 360],
         [SUPPLIER, "Alpha", "INV-5", "05/04/2024", 500, 90]],
        [[SUPPLIER, "Alpha", "INV-1", "01/04/2024", 1000, 180, "N"],
         [SUPPLIER, "Alpha", "RCM-7", "07/04/2024", 300, 54, "Y"]])
    may = await _month(client, h, cid, 5,
        [[SUPPLIER, "Alpha", "M-1", "01/05/2024", 100, 18]],
        [[SUPPLIER, "Alpha", "M-1", "01/05/2024", 100, 18, "N"],
         [SUPPLIER, "Alpha", "INV-2", "02/04/2024", 2000, 360, "N"],   # April invoice reported late
         [SUPPLIER, "Alpha", "X-9", "03/05/2024", 700, 126, "N"]])
    june = await _month(client, h, cid, 6, [], [])

    a = (await client.get(f"/api/ims/sessions/{april}", headers=h)).json()
    assert _by_no(a["items"])["INV-1"]["action"] == "accept"
    assert _by_no(a["items"])["RCM-7"]["action"] == "not_in_ims"
    assert a["carry_forward"] == []

    m = (await client.get(f"/api/ims/sessions/{may}", headers=h)).json()
    items = _by_no(m["items"])
    assert (items["M-1"]["action"], items["M-1"]["source"]) == ("accept", "engine")
    assert (items["INV-2"]["action"], items["INV-2"]["source"]) == ("accept", "carry_forward")
    assert "Apr 2024" in items["INV-2"]["reason"]
    assert items["X-9"]["action"] == "pending"
    assert m["summary"] == {"accept": 2, "reject": 0, "pending": 1, "not_in_ims": 0}
    cf = _by_no(m["carry_forward"])
    assert cf["INV-2"]["status"] == "found_this_month" and cf["INV-2"]["found_record_id"] == items["INV-2"]["gstr2b_record_id"]
    assert cf["INV-5"]["status"] == "still_missing" and cf["INV-5"]["months_outstanding"] == 1
    assert cf["INV-5"]["itc_deadline"] == "2025-11-30" and cf["INV-5"]["origin_period"] == "Apr 2024"

    # June: INV-2 was settled in May, INV-5 is still open (2 months).
    j = (await client.get(f"/api/ims/sessions/{june}", headers=h)).json()
    assert [(c["invoice_number"], c["months_outstanding"]) for c in j["carry_forward"]] == [("INV-5", 2)]

    # Overrides: reviewer only, audited, clearable.
    x9 = items["X-9"]["gstr2b_record_id"]
    assert (await client.patch(f"/api/ims/records/{x9}", json={"action": "reject"}, headers=v)).status_code == 403
    res = await client.patch(f"/api/ims/records/{x9}", json={"action": "reject", "note": "Not our purchase"}, headers=h)
    body = res.json()
    assert (body["action"], body["source"], body["reason"], body["recommended_action"]) == ("reject", "override", "Not our purchase", "pending")
    cleared = (await client.patch(f"/api/ims/records/{x9}", json={"action": None}, headers=h)).json()
    assert (cleared["action"], cleared["override_action"]) == ("pending", None)
    logs = (await client.get(f"/api/audit/sessions/{may}/logs", headers=h)).json()["items"]
    assert sum(1 for log in logs if log["action"] == "ims_action_set") == 2

    # Excel export.
    xl = await client.get(f"/api/ims/sessions/{may}/download", headers=v)
    assert xl.status_code == 200 and "IMS_Actions_Acme_2024_05.xlsx" in xl.headers["content-disposition"]
    wb = openpyxl.load_workbook(io.BytesIO(xl.content), read_only=True)
    assert wb.sheetnames == ["Summary", "Reject", "Keep pending", "Accept", "Not in IMS (RCM)", "Carried forward"]
    accept_rows = list(wb["Accept"].iter_rows(min_row=2, values_only=True))
    assert {r[2] for r in accept_rows} == {"M-1", "INV-2"}

    # Accepting April's INV-5 settles it: no longer carried forward.
    pr_only = (await client.get(f"/api/reconciliations/sessions/{april}/results?status=pr_only", headers=h)).json()["items"]
    inv5 = next(i for i in pr_only if i["pr_record"]["invoice_number"] == "INV-5")
    await client.patch(f"/api/review/matches/{inv5['id']}/accept", json={}, headers=h)
    assert (await client.get(f"/api/ims/sessions/{june}", headers=h)).json()["carry_forward"] == []


async def test_ims_scoping_and_lock(client, db_session):
    await create_tenant_with_user(db_session, tenant_name="A", email="a@a.in")
    await create_tenant_with_user(db_session, tenant_name="B", email="b@b.in")
    a = await login(client, "a@a.in", "AdminPass123!")
    b = await login(client, "b@b.in", "AdminPass123!")
    cid = await new_client(client, a, "Acme")
    sid = await _month(client, a, cid, 4, [], [[SUPPLIER, "Alpha", "Z-1", "01/04/2024", 100, 18, "N"]])
    rec = (await client.get(f"/api/ims/sessions/{sid}", headers=a)).json()["items"][0]["gstr2b_record_id"]

    assert (await client.get(f"/api/ims/sessions/{sid}", headers=b)).status_code == 404
    assert (await client.patch(f"/api/ims/records/{rec}", json={"action": "accept"}, headers=b)).status_code == 404
    assert (await client.get(f"/api/ims/sessions/{sid}/download", headers=b)).status_code == 404

    await client.post(f"/api/reconciliations/sessions/{sid}/complete", json={"force": True}, headers=a)
    assert (await client.patch(f"/api/ims/records/{rec}", json={"action": "accept"}, headers=a)).status_code == 409
