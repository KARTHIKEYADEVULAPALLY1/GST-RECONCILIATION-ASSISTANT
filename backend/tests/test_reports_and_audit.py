"""Tests for Audit Findings #6 & #7: empty report sections vs omitted, workbook contents, and audit API."""

import io
import openpyxl

from app.models.audit import AuditAction, AuditLog
from tests.test_workflow import _matched_session


async def test_report_omitted_vs_empty_sections_and_workbook_contents(client, db_session):
    sid, _, rev_h, _ = await _matched_session(client, db_session)
    base_url = f"/api/reports/sessions/{sid}/download"

    # 1. Omitted sections in POST /generate -> URL with no filter -> all 8 sheets
    gen_omitted = await client.post(f"/api/reports/sessions/{sid}/generate", json={}, headers=rev_h)
    assert gen_omitted.status_code == 200
    assert gen_omitted.json()["download_url"] == base_url

    full_wb = openpyxl.load_workbook(io.BytesIO((await client.get(base_url, headers=rev_h)).content), read_only=True)
    assert full_wb.sheetnames == [
        "Summary",
        "All Records",
        "Matched",
        "Amount Mismatches",
        "PR Only (Not in 2B)",
        "2B Only (Not in PR)",
        "Duplicates",
        "Reviewer Actions",
    ]

    # 2. Explicitly empty sections=[] (Deselect All) -> distinct URL with ?include_sections=false -> ONLY Summary & All Records
    gen_empty = await client.post(f"/api/reports/sessions/{sid}/generate", json={"sections": []}, headers=rev_h)
    assert gen_empty.status_code == 200
    empty_url = gen_empty.json()["download_url"]
    assert empty_url == f"{base_url}?include_sections=false"
    assert empty_url != gen_omitted.json()["download_url"]

    minimal_res = await client.get(empty_url, headers=rev_h)
    assert minimal_res.status_code == 200
    minimal_wb = openpyxl.load_workbook(io.BytesIO(minimal_res.content), read_only=True)
    assert minimal_wb.sheetnames == ["Summary", "All Records"]

    # Verify actual Summary & All Records workbook contents contain session data
    summary_text = " ".join(str(c) for row in minimal_wb["Summary"].iter_rows(values_only=True) for c in row if c is not None)
    assert "04/2024" in summary_text
    assert "Acme Traders" in summary_text
    all_rows = list(minimal_wb["All Records"].iter_rows(values_only=True))
    # Header row + 4 records + trailing blank/disclaimer
    data_rows = [r for r in all_rows[1:] if r and r[0] in ("Matched", "Amount / Tax Mismatch", "In PR, not in GSTR-2B", "In GSTR-2B, not in PR", "Duplicate")]
    assert len(data_rows) == 4


async def test_audit_pagination_cross_page_filtering_and_all_event_types(client, db_session):
    sid, admin_h, _, _ = await _matched_session(client, db_session)
    me = (await client.get("/api/auth/me", headers=admin_h)).json()

    # Ensure there are enough distinct AuditAction rows across multiple pages
    tenant_id = me["tenant_id"]
    for idx, act in enumerate(AuditAction):
        db_session.add(
            AuditLog(
                tenant_id=__import__("uuid").UUID(tenant_id),
                session_id=__import__("uuid").UUID(sid),
                user_id=__import__("uuid").UUID(me["id"]),
                user_email=me["email"],
                action=act,
                entity_type="AuditCheck",
                new_value={"seq": idx, "action": act.value},
            )
        )
    await db_session.commit()

    # Check accurate total_pages & terminal page behavior with small page_size
    p1 = (await client.get(f"/api/audit/sessions/{sid}/logs?page=1&page_size=5", headers=admin_h)).json()
    assert p1["page"] == 1
    assert p1["page_size"] == 5
    assert p1["total"] >= len(list(AuditAction))
    expected_pages = (p1["total"] + 4) // 5
    assert p1["total_pages"] == expected_pages

    last_page = (await client.get(f"/api/audit/sessions/{sid}/logs?page={expected_pages}&page_size=5", headers=admin_h)).json()
    assert len(last_page["items"]) == (p1["total"] - (expected_pages - 1) * 5)
    past_end = (await client.get(f"/api/audit/sessions/{sid}/logs?page={expected_pages + 1}&page_size=5", headers=admin_h)).json()
    assert past_end["items"] == []

    # Every single supported AuditAction enum value is filterable server-side across pages
    for act in AuditAction:
        filtered = (await client.get(f"/api/audit/sessions/{sid}/logs?action={act.value}&page=1&page_size=5", headers=admin_h)).json()
        assert filtered["total"] >= 1, f"Missing audit filter results for {act.value}"
        assert all(item["action"] == act.value for item in filtered["items"])

    # Comma-separated multi-action filter works cleanly
    combo = (await client.get(f"/api/audit/sessions/{sid}/logs?action=matching_started,matching_completed", headers=admin_h)).json()
    assert combo["total"] >= 2
    assert {item["action"] for item in combo["items"]} == {"matching_started", "matching_completed"}
