"""Supplier follow-up statements: grouping rules, email text, workbook and access control."""

import io

import openpyxl

from app.models.user import UserRole
from tests.conftest import add_user, create_tenant_with_user, login, make_excel_bytes, new_client

CLIENT = "27AAPFU0939F1ZV"
ALPHA = "29GGGGG1314R9Z6"
BETA = "24AAACC1206D1ZM"

PR_HEADERS = ["Supplier GSTIN", "Supplier Name", "Invoice Number", "Invoice Date", "Taxable Value", "IGST"]
G_HEADERS = ["GSTIN of supplier", "Trade/Legal name", "Invoice number", "Invoice Date", "Taxable Value", "Integrated Tax"]


async def _session(client, h):
    cid = await new_client(client, h, "Acme Traders", CLIENT)
    sid = (await client.post(
        "/api/reconciliations/sessions",
        json={"client_id": cid, "period_month": 4, "period_year": 2024, "name": "Apr"},
        headers=h,
    )).json()["id"]
    pr = make_excel_bytes(PR_HEADERS, [
        [ALPHA, "Alpha Ltd", "INV-1", "01/04/2024", 1000, 180],   # matched -> not listed
        [ALPHA, "Alpha Ltd", "INV-2", "02/04/2024", 2000, 360],   # missing in 2B
        [ALPHA, "Alpha Ltd", "INV-3", "03/04/2024", 1000, 180],   # value mismatch (2B tax 170)
        [BETA, "Beta Motors", "B-10", "05/04/2024", 500, 90],     # missing, will be ACCEPTED -> excluded
        [BETA, "Beta Motors", "B-11", "06/04/2024", 700, 126],    # missing, will be REJECTED -> listed
    ])
    gstr = make_excel_bytes(G_HEADERS, [
        [ALPHA, "Alpha Ltd", "INV-1", "01/04/2024", 1000, 180],
        [ALPHA, "Alpha Ltd", "INV-3", "03/04/2024", 1000, 170],
        [BETA, "Beta Motors", "B-9", "04/04/2024", 300, 54],      # not in books
    ])
    await client.post(f"/api/reconciliations/sessions/{sid}/upload/pr", files={"file": ("pr.xlsx", pr)}, headers=h)
    await client.post(f"/api/reconciliations/sessions/{sid}/upload/gstr2b", files={"file": ("2b.xlsx", gstr)}, headers=h)
    assert (await client.post(f"/api/reconciliations/sessions/{sid}/run-matching", headers=h)).status_code == 200

    pr_only = (await client.get(f"/api/reconciliations/sessions/{sid}/results?status=pr_only", headers=h)).json()["items"]
    by_no = {i["pr_record"]["invoice_number"]: i["id"] for i in pr_only}
    await client.patch(f"/api/review/matches/{by_no['B-10']}/accept", json={"reviewer_note": "Timing difference"}, headers=h)
    await client.patch(f"/api/review/matches/{by_no['B-11']}/reject", json={"reviewer_note": "Chase supplier"}, headers=h)
    return sid


async def test_followup_grouping_and_email(client, db_session):
    await create_tenant_with_user(db_session, tenant_name="Rao & Associates", email="admin@rao.in")
    h = await login(client, "admin@rao.in", "AdminPass123!")
    sid = await _session(client, h)

    body = (await client.get(f"/api/reports/sessions/{sid}/supplier-followups", headers=h)).json()
    assert body["client_name"] == "Acme Traders" and body["period_label"] == "April 2024"
    suppliers = {s["supplier_gstin"]: s for s in body["suppliers"]}
    assert set(suppliers) == {ALPHA, BETA}

    alpha = suppliers[ALPHA]
    assert (alpha["missing_in_2b"], alpha["value_mismatch"], alpha["not_in_books"]) == (1, 1, 0)
    assert alpha["tax_at_stake"] == "370.00"  # 360 missing + 10 difference
    assert [i["invoice_number"] for i in alpha["items"]] == ["INV-2", "INV-3"]
    # Sorted by tax at stake: Alpha (370) before Beta (126 + 54).
    assert body["suppliers"][0]["supplier_gstin"] == ALPHA

    beta = suppliers[BETA]
    assert [(i["invoice_number"], i["kind"], i["review_status"]) for i in beta["items"]] == [
        ("B-11", "missing_in_2b", "rejected"),
        ("B-9", "not_in_books", "pending"),
    ]  # B-10 was accepted by the reviewer -> settled, not listed

    text = alpha["email_body"]
    assert "Dear Alpha Ltd" in text and ALPHA in text and CLIENT in text
    assert "INV-2 dated 02/04/2024" in text and "₹2,000.00" in text
    assert "your return taxable ₹1,000.00, tax ₹170.00" in text
    assert "Rao & Associates" in text and "on behalf of Acme Traders" in text
    assert "April 2024" in alpha["email_subject"]


async def test_followup_workbook_all_and_single(client, db_session):
    await create_tenant_with_user(db_session, email="admin@rao.in")
    h = await login(client, "admin@rao.in", "AdminPass123!")
    sid = await _session(client, h)
    url = f"/api/reports/sessions/{sid}/supplier-followups/download"

    res = await client.get(url, headers=h)
    assert res.status_code == 200
    assert 'filename="Supplier_Followup_Acme_Traders_2024_04.xlsx"' in res.headers["content-disposition"]
    wb = openpyxl.load_workbook(io.BytesIO(res.content), read_only=True)
    assert wb.sheetnames[0] == "Index" and len(wb.sheetnames) == 3
    index_rows = list(wb["Index"].iter_rows(min_row=5, values_only=True))
    assert {r[1] for r in index_rows if r and r[1]} == {ALPHA, BETA}
    alpha_sheet = next(name for name in wb.sheetnames if name.startswith("Alpha"))
    cells = [c for row in wb[alpha_sheet].iter_rows(values_only=True) for c in row if c]
    assert "INV-2" in cells and any(isinstance(c, str) and c.startswith("In our books, not in GSTR-2B") for c in cells)

    one = await client.get(f"{url}?gstin={BETA.lower()}", headers=h)
    assert one.status_code == 200 and BETA in one.headers["content-disposition"]
    assert len(openpyxl.load_workbook(io.BytesIO(one.content), read_only=True).sheetnames) == 2
    assert (await client.get(f"{url}?gstin=27AAAAA0000A1Z5", headers=h)).status_code == 404

    actions = (await client.get(f"/api/audit/sessions/{sid}/logs", headers=h)).json()["items"]
    assert any(a["entity_type"] == "SupplierFollowUp" for a in actions)


async def test_followup_access_and_empty(client, db_session):
    tenant, _ = await create_tenant_with_user(db_session, tenant_name="Firm A", email="a@a.in")
    await create_tenant_with_user(db_session, tenant_name="Firm B", email="b@b.in")
    await add_user(db_session, tenant.id, email="view@a.in", role=UserRole.VIEWER)
    a_h = await login(client, "a@a.in", "AdminPass123!")
    b_h = await login(client, "b@b.in", "AdminPass123!")
    v_h = await login(client, "view@a.in", "Password123!")
    sid = await _session(client, a_h)

    assert (await client.get(f"/api/reports/sessions/{sid}/supplier-followups", headers=v_h)).status_code == 200
    assert (await client.get(f"/api/reports/sessions/{sid}/supplier-followups", headers=b_h)).status_code == 404
    assert (await client.get(f"/api/reports/sessions/{sid}/supplier-followups/download", headers=b_h)).status_code == 404

    # A session with nothing open still produces a valid workbook with a note.
    cid = await new_client(client, a_h, "Empty Co")
    empty = (await client.post(
        "/api/reconciliations/sessions",
        json={"client_id": cid, "period_month": 5, "period_year": 2024, "name": "May"},
        headers=a_h,
    )).json()["id"]
    assert (await client.get(f"/api/reports/sessions/{empty}/supplier-followups", headers=a_h)).json()["suppliers"] == []
    wb = openpyxl.load_workbook(io.BytesIO((await client.get(
        f"/api/reports/sessions/{empty}/supplier-followups/download", headers=a_h)).content), read_only=True)
    assert wb.sheetnames == ["Index"]
    assert any("No open items" in str(c) for row in wb["Index"].iter_rows(values_only=True) for c in row if c)
