"""Workflow behaviour: import reporting, re-upload invalidation, review persistence,
sign-off locking, manual-link safety and always-fresh Excel reports."""

import io

import openpyxl

from app.models.user import UserRole
from tests.conftest import add_user, create_tenant_with_user, first_client_id, login, make_excel_bytes, new_client

A = "27AAPFU0939F1ZV"
B = "29GGGGG1314R9Z6"
PR_HEADERS = ["Supplier GSTIN", "Supplier Name", "Invoice Number", "Invoice Date", "Taxable Value", "IGST", "CGST", "SGST", "Cess"]
G_HEADERS = ["GSTIN of supplier", "Trade/Legal name", "Invoice number", "Invoice Date", "Taxable Value (₹)",
             "Integrated Tax(₹)", "Central Tax(₹)", "State/UT Tax(₹)", "Cess(₹)"]

PR_ROWS = [
    [A, "Alpha", "INV-1", "01/04/2024", 1000, 0, 90, 90, 0],     # matched
    [A, "Alpha", "INV-2", "02/04/2024", 2000, 0, 180, 180, 0],   # amount mismatch
    [B, "Beta", "B-9", "03/04/2024", 500, 90, 0, 0, 0],          # PR only
    ["BAD-GSTIN", "Bad", "X-1", "03/04/2024", 1, 0, 0, 0, 0],    # rejected at import
]
G_ROWS = [
    [A, "Alpha", "INV/1", "01/04/2024", 1000, 0, 90, 90, 0],
    [A, "Alpha", "INV 2", "02/04/2024", 2000, 0, 170, 170, 0],
    [B, "Beta", "B-10", "04/04/2024", 700, 126, 0, 0, 0],        # 2B only
]


async def _setup(client, db_session, role=UserRole.ADMIN):
    tenant, _ = await create_tenant_with_user(db_session, email="admin@a.com")
    admin_h = await login(client, "admin@a.com", "AdminPass123!")
    await add_user(db_session, tenant.id, email="rev@a.com", role=UserRole.REVIEWER)
    rev_h = await login(client, "rev@a.com", "Password123!")
    cid = await new_client(client, admin_h, gstin="27AAPFU0939F1ZV")
    res = await client.post("/api/reconciliations/sessions", json={"client_id": cid, "period_month": 4, "period_year": 2024, "name": " Apr 24 "}, headers=admin_h)
    assert res.status_code == 201
    assert res.json()["name"] == "Apr 24"
    return res.json()["id"], admin_h, rev_h


async def _upload(client, sid, headers, kind, headers_row, rows, name="f.xlsx"):
    return await client.post(
        f"/api/reconciliations/sessions/{sid}/upload/{kind}",
        files={"file": (name, make_excel_bytes(headers_row, rows))},
        headers=headers,
    )


async def _matched_session(client, db_session):
    sid, admin_h, rev_h = await _setup(client, db_session)
    assert (await _upload(client, sid, rev_h, "pr", PR_HEADERS, PR_ROWS)).status_code == 200
    assert (await _upload(client, sid, rev_h, "gstr2b", G_HEADERS, G_ROWS)).status_code == 200
    res = await client.post(f"/api/reconciliations/sessions/{sid}/run-matching?tolerance=0.50", headers=rev_h)
    assert res.status_code == 200, res.text
    return sid, admin_h, rev_h, res.json()


async def _results(client, sid, headers, status=None):
    url = f"/api/reconciliations/sessions/{sid}/results?page_size=200" + (f"&status={status}" if status else "")
    res = await client.get(url, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["items"]


async def test_upload_reports_rejected_rows(client, db_session):
    sid, _, rev_h = await _setup(client, db_session)
    res = await _upload(client, sid, rev_h, "pr", PR_HEADERS, PR_ROWS)
    body = res.json()
    assert res.status_code == 200
    assert body["pr_record_count"] == 3 and body["imported_count"] == 3
    assert body["total_rows"] == 4 and body["rejected_row_count"] == 1
    assert body["errors"][0]["field"] == "supplier_gstin"
    assert body["errors"][0]["row_number"] == 5

    preview = (await client.get(f"/api/reconciliations/sessions/{sid}/validation-preview", headers=rev_h)).json()
    assert len(preview["pr_errors"]) == 1  # persisted, still visible after reload
    # B ("29GGGGG1314R9Z6") is format-valid but fails the check digit: imported, flagged as a warning.
    checksum = [w for w in preview["pr_warnings"] if "check digit" in w["message"]]
    assert checksum and all(w["severity"] == "warning" for w in checksum)


async def test_upload_rejects_bad_type_and_oversize(client, db_session, monkeypatch):
    from app.config import settings

    sid, _, rev_h = await _setup(client, db_session)
    res = await client.post(f"/api/reconciliations/sessions/{sid}/upload/pr", files={"file": ("pr.pdf", b"%PDF")}, headers=rev_h)
    assert res.status_code == 400
    monkeypatch.setattr(settings, "MAX_UPLOAD_SIZE_MB", 0)
    res = await _upload(client, sid, rev_h, "pr", PR_HEADERS, PR_ROWS)
    assert res.status_code == 413


async def test_matching_summary_amounts_and_tolerance(client, db_session):
    sid, _, rev_h, summary = await _matched_session(client, db_session)
    assert (summary["matched"], summary["amount_mismatch"], summary["pr_only"], summary["gstr2b_only"]) == (1, 1, 1, 1)
    assert summary["pending_review"] == 3
    assert summary["pr_total_tax"] == "630.00"
    assert summary["pr_only_tax"] == "90.00"
    assert summary["gstr2b_only_tax"] == "126.00"
    assert summary["mismatch_tax_diff"] == "20.00"

    session = (await client.get(f"/api/reconciliations/sessions/{sid}", headers=rev_h)).json()
    assert session["match_tolerance"] == "0.50"
    assert (await client.post(f"/api/reconciliations/sessions/{sid}/run-matching?tolerance=1000", headers=rev_h)).status_code == 400


async def test_results_are_ordered_exceptions_first_and_filterable(client, db_session):
    sid, _, rev_h, _ = await _matched_session(client, db_session)
    items = await _results(client, sid, rev_h)
    assert [i["original_status"] for i in items] == ["amount_mismatch", "pr_only", "gstr2b_only", "matched"]
    assert len(await _results(client, sid, rev_h, "pending")) == 3
    assert len(await _results(client, sid, rev_h, "mismatch")) == 1
    assert len(await _results(client, sid, rev_h, "pr_only")) == 1
    bad = await client.get(f"/api/reconciliations/sessions/{sid}/results?status=bogus", headers=rev_h)
    assert bad.status_code == 400
    # LIKE wildcards in search are treated literally
    assert (await client.get(f"/api/reconciliations/sessions/{sid}/results?search=%25", headers=rev_h)).json()["total"] == 0


async def test_review_keeps_category_and_can_be_reset(client, db_session):
    sid, _, rev_h, _ = await _matched_session(client, db_session)
    pr_only = (await _results(client, sid, rev_h, "pr_only"))[0]

    res = await client.patch(f"/api/review/matches/{pr_only['id']}/reject", json={"reviewer_note": "Supplier to file GSTR-1"}, headers=rev_h)
    assert res.json()["match_status"] == "rejected_by_reviewer"
    assert res.json()["original_status"] == "pr_only"

    summary = (await client.get(f"/api/reconciliations/sessions/{sid}/summary", headers=rev_h)).json()
    assert summary["pr_only"] == 1 and summary["reviewed"] == 1 and summary["pending_review"] == 2
    assert len(await _results(client, sid, rev_h, "pr_only")) == 1

    res = await client.patch(f"/api/review/matches/{pr_only['id']}/reset", headers=rev_h)
    assert res.status_code == 200
    assert res.json()["match_status"] == "pr_only" and res.json()["reviewed_at"] is None


async def test_reupload_invalidates_previous_matching(client, db_session):
    sid, _, rev_h, _ = await _matched_session(client, db_session)
    res = await _upload(client, sid, rev_h, "pr", PR_HEADERS, PR_ROWS[:1])
    assert res.json()["status"] == "files_uploaded"
    assert res.json()["match_tolerance"] is None
    assert await _results(client, sid, rev_h) == []


async def test_sign_off_locks_session_until_reopened(client, db_session):
    sid, admin_h, rev_h, _ = await _matched_session(client, db_session)
    complete = f"/api/reconciliations/sessions/{sid}/complete"

    res = await client.post(complete, json={}, headers=rev_h)
    assert res.status_code == 409 and "unreviewed" in res.json()["detail"]
    assert (await client.post(complete, json={"force": True}, headers=rev_h)).status_code == 409  # reviewer cannot force

    res = await client.post(complete, json={"force": True, "note": "Partner approval"}, headers=admin_h)
    assert res.status_code == 200 and res.json()["status"] == "completed" and res.json()["completed_at"]

    match_id = (await _results(client, sid, rev_h))[0]["id"]
    assert (await client.patch(f"/api/review/matches/{match_id}/accept", json={}, headers=rev_h)).status_code == 409
    assert (await _upload(client, sid, rev_h, "pr", PR_HEADERS, PR_ROWS)).status_code == 409
    assert (await client.post(f"/api/reconciliations/sessions/{sid}/run-matching", headers=rev_h)).status_code == 409

    assert (await client.post(f"/api/reconciliations/sessions/{sid}/reopen", headers=admin_h)).status_code == 200
    assert (await client.patch(f"/api/review/matches/{match_id}/accept", json={}, headers=rev_h)).status_code == 200

    actions = [log["action"] for log in (await client.get(f"/api/audit/sessions/{sid}/logs", headers=admin_h)).json()["items"]]
    assert "session_completed" in actions and "session_reopened" in actions


async def test_complete_after_all_exceptions_reviewed(client, db_session):
    sid, _, rev_h, _ = await _matched_session(client, db_session)
    for item in await _results(client, sid, rev_h, "pending"):
        assert (await client.patch(f"/api/review/matches/{item['id']}/accept", json={}, headers=rev_h)).status_code == 200
    assert (await client.post(f"/api/reconciliations/sessions/{sid}/complete", json={}, headers=rev_h)).status_code == 200


async def test_manual_link_only_for_unmatched_records(client, db_session):
    sid, _, rev_h, _ = await _matched_session(client, db_session)
    pr_only = (await _results(client, sid, rev_h, "pr_only"))[0]
    g_only = (await _results(client, sid, rev_h, "gstr2b_only"))[0]
    matched = (await _results(client, sid, rev_h, "matched"))[0]

    conflict = await client.post(
        "/api/review/matches/manual-link",
        json={"pr_record_id": pr_only["pr_record"]["id"], "gstr2b_record_id": matched["gstr2b_record"]["id"]},
        headers=rev_h,
    )
    assert conflict.status_code == 409

    res = await client.post(
        "/api/review/matches/manual-link",
        json={"pr_record_id": pr_only["pr_record"]["id"], "gstr2b_record_id": g_only["gstr2b_record"]["id"], "reviewer_note": "Same supply, typo in number"},
        headers=rev_h,
    )
    assert res.status_code == 200
    assert res.json()["match_status"] == "manually_linked"
    assert res.json()["original_status"] == "amount_mismatch"  # amounts differ
    summary = (await client.get(f"/api/reconciliations/sessions/{sid}/summary", headers=rev_h)).json()
    assert summary["total_records"] == 3 and summary["pr_only"] == 0 and summary["gstr2b_only"] == 0


async def test_report_is_fresh_and_respects_sections(client, db_session):
    sid, _, rev_h, _ = await _matched_session(client, db_session)
    url = f"/api/reports/sessions/{sid}/download"

    wb = openpyxl.load_workbook(io.BytesIO((await client.get(url, headers=rev_h)).content), read_only=True)
    assert wb.sheetnames == ["Summary", "All Records", "Matched", "Amount Mismatches", "PR Only (Not in 2B)",
                             "2B Only (Not in PR)", "Duplicates", "Reviewer Actions"]
    assert list(wb["All Records"].iter_rows(min_row=2, max_row=2, max_col=3, values_only=True))[0][2] == "Pending"

    mismatch = (await _results(client, sid, rev_h, "mismatch"))[0]
    await client.patch(f"/api/review/matches/{mismatch['id']}/accept", json={"reviewer_note": "Rounding"}, headers=rev_h)

    res = await client.get(url + "?sections=pr_only&sections=audit_log", headers=rev_h)
    assert res.status_code == 200
    assert "no-store" in res.headers["cache-control"]
    wb = openpyxl.load_workbook(io.BytesIO(res.content), read_only=True)
    assert wb.sheetnames == ["Summary", "All Records", "PR Only (Not in 2B)", "Reviewer Actions"]
    first = list(wb["All Records"].iter_rows(min_row=2, max_row=2, values_only=True))[0]
    assert first[0] == "Amount / Tax Mismatch" and first[2] == "Accepted"
    reviewed = list(wb["Reviewer Actions"].iter_rows(min_row=2, max_row=2, values_only=True))[0]
    assert "Rounding" in reviewed

    gen = await client.post(f"/api/reports/sessions/{sid}/generate", json={"sections": ["pr_only"]}, headers=rev_h)
    assert gen.json()["download_url"].endswith("?sections=pr_only")
    assert (await client.get(url + "?sections=nope", headers=rev_h)).status_code == 422


async def test_duplicate_period_and_delete_rules(client, db_session):
    sid, admin_h, _, _ = await _matched_session(client, db_session)
    cid = await first_client_id(client, admin_h)
    dup = await client.post("/api/reconciliations/sessions", json={"client_id": cid, "period_month": 4, "period_year": 2024, "name": "again"}, headers=admin_h)
    assert dup.status_code == 409
    assert (await client.delete(f"/api/reconciliations/sessions/{sid}", headers=admin_h)).status_code == 400

    draft = (await client.post("/api/reconciliations/sessions", json={"client_id": cid, "period_month": 5, "period_year": 2024, "name": "May"}, headers=admin_h)).json()
    assert (await client.delete(f"/api/reconciliations/sessions/{draft['id']}", headers=admin_h)).status_code == 204
    logs = (await client.get("/api/audit/logs", headers=admin_h)).json()["items"]
    assert any(log["action"] == "session_deleted" for log in logs)
