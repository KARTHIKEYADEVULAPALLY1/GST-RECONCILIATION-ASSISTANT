"""Security tests for Excel formula-injection protection (CWE-1236) across all workbooks."""

import io
from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

import openpyxl

from app.schemas.ims import ImsActionList, ImsItem, ImsSummary
from app.services.reporting.excel_generator import generate_reconciliation_report
from app.services.reporting.ims_workbook import build_ims_workbook
from app.services.reporting.safe_excel import safe_text_cell, sanitize_excel_text
from app.services.reporting.supplier_followup import (
    FollowUpItem,
    SupplierFollowUp,
    build_followup_workbook,
)
from tests.conftest import create_tenant_with_user, login, new_client


MALICIOUS_PAYLOADS = [
    "=CMD|'/C calc'!A0",
    "+1+1",
    "-2+3",
    "@SUM(1+1)*cmd|' /C calc'!A0",
    "\t=1+1",
    "\r+cmd()",
    "  =HYPERLINK(\"http://attacker.example\")",
]


def test_sanitize_excel_text_and_safe_text_cell_preserve_numbers_dates_and_trusted_formulas():
    # Every dangerous leading prefix is escaped with a leading quote
    for payload in MALICIOUS_PAYLOADS:
        escaped = sanitize_excel_text(payload)
        assert escaped == "'" + payload

    # Safe internal punctuation, dates, numbers (including negative floats/Decimals), and None stay untouched
    assert sanitize_excel_text("INV-2024/001") == "INV-2024/001"
    assert sanitize_excel_text("IGST vs CGST+SGST") == "IGST vs CGST+SGST"
    assert sanitize_excel_text(-50.25) == -50.25
    assert sanitize_excel_text(Decimal("-100.00")) == Decimal("-100.00")
    assert sanitize_excel_text(0) == 0
    assert sanitize_excel_text(date(2024, 4, 15)) == date(2024, 4, 15)
    assert sanitize_excel_text(None) is None

    # safe_text_cell blocks formulas by default, but allows explicit trusted formulas with allow_formula=True
    wb = openpyxl.Workbook(write_only=True)
    ws = wb.create_sheet("Check")
    ws.append([
        safe_text_cell(ws, "=SUM(B2:B5)"),
        safe_text_cell(ws, "=SUM(B2:B5)", allow_formula=True),
        safe_text_cell(ws, -180.0),
        safe_text_cell(ws, date(2024, 4, 15)),
    ])
    bio = io.BytesIO()
    wb.save(bio)

    loaded = openpyxl.load_workbook(io.BytesIO(bio.getvalue()))
    sheet = loaded["Check"]
    assert sheet["A1"].data_type == "s"
    assert sheet["A1"].value == "'=SUM(B2:B5)"
    assert sheet["B1"].data_type == "f"
    assert sheet["B1"].value == "=SUM(B2:B5)"
    assert sheet["C1"].value == -180
    assert isinstance(sheet["D1"].value, (date, datetime))


def test_all_excel_workbooks_neutralize_user_fields_and_keep_numeric_values():
    recon_bytes = generate_reconciliation_report(
        session_name="\t=SESSION()",
        summary={
            "total_pr": 1,
            "total_gstr2b": 1,
            "matched": 0,
            "amount_mismatch": 1,
            "pr_only": 0,
            "gstr2b_only": 0,
            "pr_total_tax": Decimal("180.00"),
            "mismatch_tax_diff": Decimal("-10.00"),
        },
        match_results=[
            {
                "category": "amount_mismatch",
                "match_status": "rejected_by_reviewer",
                "original_status": "amount_mismatch",
                "taxable_diff": Decimal("-100.00"),
                "tax_diff": Decimal("-18.00"),
                "mismatch_reason": "@MISMATCH()",
                "reviewer_note": "\r=NOTE_EVIL()",
                "reviewed_at": datetime(2024, 4, 20, 10, 0, tzinfo=timezone.utc),
                "pr_record": {
                    "supplier_gstin": "27ABCDE1234F1Z5",
                    "supplier_name": "+Supplier Corp",
                    "invoice_number": "=PR_INV_1",
                    "invoice_date": date(2024, 4, 15),
                    "taxable_value": Decimal("1000.00"),
                    "igst": Decimal("180.00"),
                    "cgst": Decimal("0.00"),
                    "sgst": Decimal("0.00"),
                    "cess": Decimal("0.00"),
                    "total_tax": Decimal("180.00"),
                },
                "gstr2b_record": {
                    "invoice_number": "-2B_INV_1",
                    "document_type": "+INV",
                    "invoice_date": date(2024, 4, 15),
                    "taxable_value": Decimal("900.00"),
                    "igst": Decimal("162.00"),
                    "cgst": Decimal("0.00"),
                    "sgst": Decimal("0.00"),
                    "cess": Decimal("0.00"),
                    "total_tax": Decimal("162.00"),
                },
            }
        ],
        period="04/2024",
    )
    wb = openpyxl.load_workbook(io.BytesIO(recon_bytes))
    ws_all = wb["All Records"]
    for row in ws_all.iter_rows(min_row=2, max_row=2):
        for cell in row:
            assert cell.data_type != "f"
    values = [c.value for c in ws_all[2]]
    assert "'@MISMATCH()" in values
    assert "'+Supplier Corp" in values
    assert "'=PR_INV_1" in values
    assert "'-2B_INV_1" in values
    assert "'+INV" in values
    assert any(isinstance(v, str) and v.startswith("'") and "NOTE_EVIL()" in v for v in values)
    # Numeric values and negative diffs preserved as numbers (not converted to strings)
    assert 1000 in values
    assert -100 in values
    assert -18 in values

    followup_bytes = build_followup_workbook(
        [
            SupplierFollowUp(
                supplier_gstin="27ABCDE1234F1Z5",
                supplier_name="-BadSupplier",
                items=[
                    FollowUpItem(
                        kind="value_mismatch",
                        invoice_number="\t=INV_FU",
                        invoice_date=date(2024, 4, 15),
                        document_type="@DN",
                        our_taxable=Decimal("1000.00"),
                        our_tax=Decimal("180.00"),
                        reported_taxable=Decimal("900.00"),
                        reported_tax=Decimal("162.00"),
                        reported_invoice_number="+2B_FU",
                        detail="\r=detail()",
                        review_status="rejected",
                    )
                ],
            )
        ],
        meta={"client_name": "Safe Client", "client_gstin": None, "period_label": "04/2024", "firm_name": "CA Firm"},
    )
    fwb = openpyxl.load_workbook(io.BytesIO(followup_bytes))
    for sheet_name in fwb.sheetnames:
        for cell in [c for row in fwb[sheet_name].iter_rows() for c in row]:
            assert cell.data_type != "f"

    ims_bytes = build_ims_workbook(
        ImsActionList(
            client_name="+ImsClient",
            client_gstin=None,
            period_label="04/2024",
            summary=ImsSummary(accept=0, reject=1, pending=0, not_in_ims=0),
            items=[
                ImsItem(
                    gstr2b_record_id=uuid4(),
                    supplier_gstin="27ABCDE1234F1Z5",
                    supplier_name="\t=Sup",
                    invoice_number="-INV_IMS",
                    invoice_date=date(2024, 4, 15),
                    document_type="=INV",
                    taxable_value=Decimal("500.00"),
                    total_tax=Decimal("90.00"),
                    reverse_charge=False,
                    action="reject",
                    recommended_action="reject",
                    source="reviewer",
                    reason="@evil_reason",
                    warnings=["\r+warning"],
                    override_action=None,
                    override_note=None,
                    override_at=None,
                )
            ],
            carry_forward=[],
        )
    )
    iwb = openpyxl.load_workbook(io.BytesIO(ims_bytes))
    for cell in [c for row in iwb["Reject"].iter_rows() for c in row]:
        assert cell.data_type != "f"


async def test_api_downloads_neutralize_malicious_uploaded_invoices_and_reviewer_notes(client, db_session):
    _, _ = await create_tenant_with_user(db_session, email="xlsec@firm.in")
    h = await login(client, "xlsec@firm.in", "AdminPass123!")
    cid = await new_client(client, h, "Excel Sec Client", "27ABCDE1234F1Z5")

    sid = (
        await client.post(
            "/api/reconciliations/sessions",
            json={"client_id": cid, "period_month": 4, "period_year": 2024, "name": "Sec Apr 2024"},
            headers=h,
        )
    ).json()["id"]

    pr_csv = (
        "Supplier GSTIN,Supplier Name,Invoice Number,Invoice Date,Taxable Value,IGST,CGST,SGST,Cess\n"
        "27ABCDE1234F1Z5,=EVIL_SUPPLIER(),+INV/01,15/04/2024,1000,180,0,0,0\n"
    ).encode()
    g2b_csv = (
        "Supplier GSTIN,Supplier Name,Invoice Number,Invoice Date,Taxable Value,IGST,CGST,SGST,Cess\n"
        "27ABCDE1234F1Z5,=EVIL_SUPPLIER(),+INV/01,15/04/2024,1100,198,0,0,0\n"
    ).encode()

    assert (await client.post(f"/api/reconciliations/sessions/{sid}/upload/pr", files={"file": ("pr.csv", pr_csv, "text/csv")}, headers=h)).status_code == 200
    assert (await client.post(f"/api/reconciliations/sessions/{sid}/upload/gstr2b", files={"file": ("2b.csv", g2b_csv, "text/csv")}, headers=h)).status_code == 200
    assert (await client.post(f"/api/reconciliations/sessions/{sid}/run-matching", headers=h)).status_code == 200

    match_id = (await client.get(f"/api/reconciliations/sessions/{sid}/results", headers=h)).json()["items"][0]["id"]
    rev = await client.patch(
        f"/api/review/matches/{match_id}/reject",
        json={"reviewer_note": "=CMD|'/C calc'!A0"},
        headers=h,
    )
    assert rev.status_code == 200

    for endpoint in (
        f"/api/reports/sessions/{sid}/download",
        f"/api/reports/sessions/{sid}/supplier-followups/download",
        f"/api/ims/sessions/{sid}/download",
    ):
        resp = await client.get(endpoint, headers=h)
        assert resp.status_code == 200
        wb = openpyxl.load_workbook(io.BytesIO(resp.content))
        for sheet_name in wb.sheetnames:
            for row in wb[sheet_name].iter_rows():
                for cell in row:
                    assert cell.data_type != "f", f"Unescaped formula in {endpoint} {sheet_name}: {cell.value}"
