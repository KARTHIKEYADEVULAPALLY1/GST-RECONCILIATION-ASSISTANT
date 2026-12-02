"""Tests for review summary counters, category preservation on review, and filter tabs."""

from decimal import Decimal
from uuid import UUID
import pytest

from tests.conftest import new_client
from app.models.reconciliation import MatchStatus, MatchResult, PRRecord, GSTR2BRecord
from app.models.user import User, UserRole
from app.dependencies.auth import get_password_hash


@pytest.mark.asyncio
async def test_summary_and_filter_counters_with_9_items(client):
    """Verify that a 9-item reconciliation session accurately reflects all counters,

    and that reviewing/accepting discrepancies increments 'reviewed' without zeroing
    out 'amount_mismatch', 'pr_only', or 'gstr2b_only'.
    """
    # 1. Setup tenant and user
    tenant_res = await client.post("/api/tenants/", json={"name": "Audit Test Firm", "gstin": "27AAACR1234A1Z5"})
    assert tenant_res.status_code == 201
    tenant_id = UUID(tenant_res.json()["id"])

    from app.main import app
    from app.database import get_db

    db_gen = app.dependency_overrides[get_db]()
    db = await anext(db_gen)

    user = User(
        tenant_id=tenant_id,
        email="auditor@testfirm.com",
        hashed_password=get_password_hash("Pass1234!"),
        full_name="Firm Auditor",
        role=UserRole.ADMIN,
        is_active=True,
    )
    db.add(user)
    await db.commit()

    # 2. Login
    login_res = await client.post("/api/auth/token", json={"email": "auditor@testfirm.com", "password": "Pass1234!"})
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 3. Create Session
    session_res = await client.post(
        "/api/reconciliations/sessions",
        json={"client_id": await new_client(client, headers), "period_month": 10, "period_year": 2024, "name": "October 2024 Reconciliation"},
        headers=headers,
    )
    assert session_res.status_code == 201
    session_id = UUID(session_res.json()["id"])

    # 4. Create 9 match results directly representing:
    #    - 4 Matched
    #    - 2 Amount Mismatch
    #    - 2 PR Only
    #    - 1 GSTR-2B Only
    #    Total = 9 items

    pr_records = []
    gstr_records = []

    # Helper to insert PR record
    for i in range(1, 9):  # 8 PR records total (4 matched, 2 mismatch, 2 pr_only)
        pr = PRRecord(
            tenant_id=tenant_id,
            session_id=session_id,
            row_number=i,
            supplier_gstin="27AAPFU0939F1ZV",
            supplier_name="Vendor A",
            invoice_number=f"INV-00{i}",
            invoice_number_normalized=f"INV00{i}",
            taxable_value=Decimal("10000.00"),
            igst=Decimal("0.00"),
            cgst=Decimal("900.00"),
            sgst=Decimal("900.00"),
            total_tax=Decimal("1800.00"),
        )
        db.add(pr)
        pr_records.append(pr)

    # Helper to insert GSTR-2B records (4 matched, 2 mismatch, 1 gstr2b_only = 7 total)
    for j in range(1, 8):
        gstr = GSTR2BRecord(
            tenant_id=tenant_id,
            session_id=session_id,
            supplier_gstin="27AAPFU0939F1ZV",
            supplier_name="Vendor A",
            invoice_number=f"INV-00{j}" if j <= 6 else "INV-GSTR-999",
            invoice_number_normalized=f"INV00{j}" if j <= 6 else "INVGSTR999",
            taxable_value=Decimal("10000.00") if j <= 4 else Decimal("12000.00"),
            igst=Decimal("0.00"),
            cgst=Decimal("900.00"),
            sgst=Decimal("900.00"),
            total_tax=Decimal("1800.00"),
        )
        db.add(gstr)
        gstr_records.append(gstr)

    await db.flush()

    match_results = []
    # 4 Exact Matches
    for idx in range(4):
        mr = MatchResult(
            tenant_id=tenant_id,
            session_id=session_id,
            pr_record_id=pr_records[idx].id,
            gstr2b_record_id=gstr_records[idx].id,
            match_status=MatchStatus.MATCHED,
            taxable_diff=Decimal("0.00"),
            tax_diff=Decimal("0.00"),
        )
        db.add(mr)
        match_results.append(mr)

    # 2 Amount Mismatches (idx 4 and 5)
    for idx in (4, 5):
        mr = MatchResult(
            tenant_id=tenant_id,
            session_id=session_id,
            pr_record_id=pr_records[idx].id,
            gstr2b_record_id=gstr_records[idx].id,
            match_status=MatchStatus.AMOUNT_MISMATCH,
            taxable_diff=Decimal("2000.00"),
            tax_diff=Decimal("360.00"),
            mismatch_reason="Taxable value difference between PR (₹10,000.00) and GSTR-2B (₹12,000.00)",
        )
        db.add(mr)
        match_results.append(mr)

    # 2 PR Only (idx 6 and 7)
    for idx in (6, 7):
        mr = MatchResult(
            tenant_id=tenant_id,
            session_id=session_id,
            pr_record_id=pr_records[idx].id,
            gstr2b_record_id=None,
            match_status=MatchStatus.PR_ONLY,
            mismatch_reason="Invoice present in purchase register but missing in GSTR-2B",
        )
        db.add(mr)
        match_results.append(mr)

    # 1 GSTR-2B Only (gstr index 6)
    mr_gstr = MatchResult(
        tenant_id=tenant_id,
        session_id=session_id,
        pr_record_id=None,
        gstr2b_record_id=gstr_records[6].id,
        match_status=MatchStatus.GSTR2B_ONLY,
        mismatch_reason="Invoice present in GSTR-2B but missing in purchase register",
    )
    db.add(mr_gstr)
    match_results.append(mr_gstr)

    await db.commit()
    assert len(match_results) == 9

    # 5. Check Initial Summary
    summary_res = await client.get(f"/api/reconciliations/sessions/{session_id}/summary", headers=headers)
    assert summary_res.status_code == 200
    summary = summary_res.json()
    assert summary["total_records"] == 9
    assert summary["matched"] == 4
    assert summary["amount_mismatch"] == 2
    assert summary["pr_only"] == 2
    assert summary["gstr2b_only"] == 1
    assert summary["reviewed"] == 0

    # 6. Check Initial List Results (All 9 items)
    all_res = await client.get(f"/api/reconciliations/sessions/{session_id}/results?status=all", headers=headers)
    assert all_res.status_code == 200
    assert all_res.json()["total"] == 9
    assert len(all_res.json()["items"]) == 9

    # Filter tabs initial counts
    mismatch_tab = await client.get(f"/api/reconciliations/sessions/{session_id}/results?status=mismatch", headers=headers)
    assert mismatch_tab.status_code == 200
    assert mismatch_tab.json()["total"] == 2

    pr_tab = await client.get(f"/api/reconciliations/sessions/{session_id}/results?status=pr_only", headers=headers)
    assert pr_tab.status_code == 200
    assert pr_tab.json()["total"] == 2

    gstr_tab = await client.get(f"/api/reconciliations/sessions/{session_id}/results?status=gstr2b_only", headers=headers)
    assert gstr_tab.status_code == 200
    assert gstr_tab.json()["total"] == 1

    matched_tab = await client.get(f"/api/reconciliations/sessions/{session_id}/results?status=matched", headers=headers)
    assert matched_tab.status_code == 200
    assert matched_tab.json()["total"] == 4

    reviewed_tab = await client.get(f"/api/reconciliations/sessions/{session_id}/results?status=reviewed", headers=headers)
    assert reviewed_tab.status_code == 200
    assert reviewed_tab.json()["total"] == 0

    # 7. Reviewer Action: Accept 1 Amount Mismatch
    mismatch_id = match_results[4].id
    accept_res = await client.patch(
        f"/api/review/matches/{mismatch_id}/accept",
        json={"reviewer_note": "Rate difference approved by management"},
        headers=headers,
    )
    assert accept_res.status_code == 200
    assert accept_res.json()["match_status"] == "accepted_by_reviewer"

    # Verify Summary AFTER Accepting Mismatch:
    # 'reviewed' MUST increment to 1
    # 'amount_mismatch' MUST REMAIN 2 (not zeroed out or decremented!)
    # 'total_records' MUST REMAIN 9
    summary_res2 = await client.get(f"/api/reconciliations/sessions/{session_id}/summary", headers=headers)
    assert summary_res2.status_code == 200
    s2 = summary_res2.json()
    assert s2["reviewed"] == 1
    assert s2["amount_mismatch"] == 2, "Underlying mismatch count must not be zeroed out!"
    assert s2["matched"] == 4
    assert s2["pr_only"] == 2
    assert s2["gstr2b_only"] == 1
    assert s2["total_records"] == 9

    # Filter tab check: Mismatches tab still returns both items!
    mismatch_tab2 = await client.get(f"/api/reconciliations/sessions/{session_id}/results?status=mismatch", headers=headers)
    assert mismatch_tab2.json()["total"] == 2

    # Reviewed tab now returns 1 item!
    reviewed_tab2 = await client.get(f"/api/reconciliations/sessions/{session_id}/results?status=reviewed", headers=headers)
    assert reviewed_tab2.json()["total"] == 1
    assert reviewed_tab2.json()["items"][0]["id"] == str(mismatch_id)

    # 8. Reviewer Action: Reject 1 PR-Only item
    pr_only_id = match_results[6].id
    reject_res = await client.patch(
        f"/api/review/matches/{pr_only_id}/reject",
        json={"reviewer_note": "Vendor did not file return, holding payment"},
        headers=headers,
    )
    assert reject_res.status_code == 200
    assert reject_res.json()["match_status"] == "rejected_by_reviewer"

    # Verify Summary AFTER Rejecting PR Only:
    # 'reviewed' MUST increment to 2
    # 'pr_only' MUST REMAIN 2 (not zeroed out!)
    # 'total_records' MUST REMAIN 9
    summary_res3 = await client.get(f"/api/reconciliations/sessions/{session_id}/summary", headers=headers)
    s3 = summary_res3.json()
    assert s3["reviewed"] == 2
    assert s3["pr_only"] == 2, "Underlying PR Only count must not be zeroed out!"
    assert s3["amount_mismatch"] == 2
    assert s3["matched"] == 4
    assert s3["gstr2b_only"] == 1
    assert s3["total_records"] == 9

    # Filter tab check: PR Only tab still returns 2 items!
    pr_tab3 = await client.get(f"/api/reconciliations/sessions/{session_id}/results?status=pr_only", headers=headers)
    assert pr_tab3.json()["total"] == 2

    # Reviewed tab now returns 2 items!
    reviewed_tab3 = await client.get(f"/api/reconciliations/sessions/{session_id}/results?status=reviewed", headers=headers)
    assert reviewed_tab3.json()["total"] == 2

    # All records tab still reflects all 9 items!
    all_tab3 = await client.get(f"/api/reconciliations/sessions/{session_id}/results?status=all", headers=headers)
    assert all_tab3.json()["total"] == 9
