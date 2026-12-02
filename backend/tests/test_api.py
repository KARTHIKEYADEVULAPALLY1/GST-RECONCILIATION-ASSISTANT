"""End-to-end API integration tests verifying full lifecycle workflows."""

import io
import openpyxl
import pytest

from tests.conftest import new_client



def make_excel_bytes(headers: list[str], rows: list[list]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


@pytest.mark.asyncio
async def test_full_reconciliation_workflow(client):
    """Test full flow: tenant creation, user signup, session setup, uploads, matching, review, report, audit."""
    # 1. Health check
    res = await client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"

    # 2. Create Tenant
    tenant_payload = {"name": "Sharma & Associates CA", "gstin": "27AAPFU0939F1ZV"}
    res = await client.post("/api/tenants/", json=tenant_payload)
    assert res.status_code == 201
    tenant_data = res.json()
    tenant_id = tenant_data["id"]

    # 3. Create Admin User directly in DB or via seed
    from app.models.user import User, UserRole
    from app.dependencies.auth import get_password_hash
    from uuid import UUID

    # Let's seed an initial admin user in the database session
    # Note: we can use client to call tenant user creation if we have admin token,
    # so let's create the first admin user in db
    from app.main import app
    from app.database import get_db

    db_gen = app.dependency_overrides[get_db]()
    db = await anext(db_gen)

    admin_user = User(
        tenant_id=UUID(tenant_id),
        email="admin@sharmaca.com",
        hashed_password=get_password_hash("AdminPass123!"),
        full_name="Karthik Sharma",
        role=UserRole.ADMIN,
        is_active=True,
    )
    db.add(admin_user)
    await db.commit()

    # 4. Login to obtain JWT
    login_res = await client.post(
        "/api/auth/token",
        json={"email": "admin@sharmaca.com", "password": "AdminPass123!"},
    )
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 5. Check /auth/me
    me_res = await client.get("/api/auth/me", headers=headers)
    assert me_res.status_code == 200
    assert me_res.json()["email"] == "admin@sharmaca.com"

    # 6. Create Reconciliation Session
    session_res = await client.post(
        "/api/reconciliations/sessions",
        json={"client_id": await new_client(client, headers), "period_month": 4, "period_year": 2024, "name": "April 2024 Reconciliation"},
        headers=headers,
    )
    assert session_res.status_code == 201
    session_id = session_res.json()["id"]

    # 7. Upload PR File
    pr_headers = [
        "Supplier GSTIN", "Supplier Name", "Invoice Number", "Invoice Date",
        "Taxable Value", "IGST", "CGST", "SGST",
    ]
    pr_rows = [
        ["27AAPFU0939F1ZV", "Alpha Ltd", "INV-101", "01/04/2024", "10000.00", "0.00", "900.00", "900.00"],
        ["29GGGGG1314R9Z6", "Beta Ltd", "INV-102", "02/04/2024", "5000.00", "900.00", "0.00", "0.00"],
    ]
    pr_bytes = make_excel_bytes(pr_headers, pr_rows)
    upload_pr_res = await client.post(
        f"/api/reconciliations/sessions/{session_id}/upload/pr",
        files={"file": ("pr.xlsx", pr_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=headers,
    )
    assert upload_pr_res.status_code == 200
    assert upload_pr_res.json()["pr_record_count"] == 2

    # 8. Upload GSTR-2B File
    gstr_headers = [
        "GSTIN of supplier", "Trade/Legal name of the Supplier", "Invoice number", "Invoice Date",
        "Taxable Value (\u20b9)", "Integrated Tax(\u20b9)", "Central Tax(\u20b9)", "State/UT tax(\u20b9)",
        "Document type", "Reverse charge", "Place of supply",
    ]
    gstr_rows = [
        # Exactly matches INV-101
        ["27AAPFU0939F1ZV", "Alpha Ltd", "INV-101", "01/04/2024", "10000.00", "0.00", "900.00", "900.00", "Invoice", "N", "27"],
        # Missing INV-102, has excess INV-999
        ["27AAPFU0939F1ZV", "Alpha Ltd", "INV-999", "03/04/2024", "7000.00", "1260.00", "0.00", "0.00", "Invoice", "N", "27"],
    ]
    gstr_bytes = make_excel_bytes(gstr_headers, gstr_rows)
    upload_gstr_res = await client.post(
        f"/api/reconciliations/sessions/{session_id}/upload/gstr2b",
        files={"file": ("gstr2b.xlsx", gstr_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=headers,
    )
    assert upload_gstr_res.status_code == 200
    assert upload_gstr_res.json()["gstr2b_record_count"] == 2
    assert upload_gstr_res.json()["status"] == "files_uploaded"

    # 9. Validation Preview
    val_res = await client.get(
        f"/api/reconciliations/sessions/{session_id}/validation-preview",
        headers=headers,
    )
    assert val_res.status_code == 200
    assert val_res.json()["pr_valid_count"] == 2
    assert val_res.json()["gstr2b_valid_count"] == 2

    # 10. Run Matching Engine
    match_run_res = await client.post(
        f"/api/reconciliations/sessions/{session_id}/run-matching?tolerance=0.00",
        headers=headers,
    )
    assert match_run_res.status_code == 200
    summary = match_run_res.json()
    assert summary["total_pr"] == 2
    assert summary["total_gstr2b"] == 2
    assert summary["matched"] == 1
    assert summary["pr_only"] == 1
    assert summary["gstr2b_only"] == 1

    # 11. List Match Results
    results_res = await client.get(
        f"/api/reconciliations/sessions/{session_id}/results",
        headers=headers,
    )
    assert results_res.status_code == 200
    results_data = results_res.json()
    assert results_data["total"] == 3
    matched_item = next(i for i in results_data["items"] if i["match_status"] == "matched")

    # 12. Reviewer Action: Accept Match
    accept_res = await client.patch(
        f"/api/review/matches/{matched_item['id']}/accept",
        json={"reviewer_note": "Verified with e-way bill"},
        headers=headers,
    )
    assert accept_res.status_code == 200
    assert accept_res.json()["match_status"] == "accepted_by_reviewer"
    assert accept_res.json()["reviewer_note"] == "Verified with e-way bill"

    # 13. Generate and Download Excel Report
    gen_report_res = await client.post(
        f"/api/reports/sessions/{session_id}/generate",
        json={},
        headers=headers,
    )
    assert gen_report_res.status_code == 200
    assert gen_report_res.json()["status"] == "ready"

    download_res = await client.get(
        f"/api/reports/sessions/{session_id}/download",
        headers=headers,
    )
    assert download_res.status_code == 200
    assert download_res.headers["content-type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    assert len(download_res.content) > 1000  # Valid Excel file generated

    # 14. Audit Logs Verification
    audit_res = await client.get(
        f"/api/audit/sessions/{session_id}/logs",
        headers=headers,
    )
    assert audit_res.status_code == 200
    logs = audit_res.json()["items"]
    actions = [l["action"] for l in logs]
    assert "session_created" in actions
    assert "file_uploaded" in actions
    assert "matching_started" in actions
    assert "matching_completed" in actions
    assert "match_accepted" in actions
    assert "report_generated" in actions
