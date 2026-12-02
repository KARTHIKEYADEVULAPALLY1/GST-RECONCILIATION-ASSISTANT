"""Suggested matches: invoice-number normalisation, scoring, one-to-one assignment, and the
review endpoint (read-only, confirmed through manual-link)."""

from datetime import date
from decimal import Decimal

import pytest

from app.models.user import UserRole
from app.services.matching.suggestions import (
    HIGH_CONFIDENCE,
    Candidate,
    core_invoice_number,
    pair_differences,
    score_pair,
    suggest_matches,
)
from tests.conftest import add_user, create_tenant_with_user, login, make_excel_bytes, new_client

A = "27AAPFU0939F1ZV"
B = "29GGGGG1314R9Z6"


@pytest.mark.parametrize(
    "raw, core",
    [
        ("INV/001/24-25", "1"),
        ("INV-0001", "1"),
        ("001", "1"),
        ("TI/123/2024-2025", "123"),
        ("FY24-25/123", "123"),
        ("123/2024-25", "123"),
        ("Bill No. 77", "77"),
        ("GST/A-0045", "A45"),
        ("A-45", "A45"),
        ("B-45", "B45"),          # series letters are kept
        ("2024/1234", "20241234"),
        ("INV/2425", "2425"),     # year rule never empties a number
    ],
)
def test_core_invoice_number(raw, core):
    assert core_invoice_number(raw) == core


def _c(rid, number, taxable="1000", tax="180", gstin=A, dt=date(2024, 4, 10), doc=None):
    return Candidate(
        match_id=f"m-{rid}", record_id=rid, supplier_gstin=gstin, invoice_number=number,
        document_type=doc, invoice_date=dt, taxable_value=Decimal(taxable), total_tax=Decimal(tax),
    )


def test_format_difference_with_same_amounts_is_high_confidence():
    s = score_pair(_c("p", "INV/001/24-25"), _c("g", "1"))
    assert s is not None and s.score == 100 and s.confidence == "high"
    assert any("prefixes, year and leading zeros" in r for r in s.reasons)


def test_typo_in_number_is_suggested():
    s = score_pair(_c("p", "A1023"), _c("g", "A1032"))
    assert s is not None and s.score >= HIGH_CONFIDENCE - 5
    assert any("one character" in r for r in s.reasons)


def test_same_number_but_different_amounts_is_medium_and_flagged():
    s = score_pair(_c("p", "INV-7", taxable="1000"), _c("g", "7", taxable="5000", tax="900"))
    assert s is not None and s.confidence == "medium"
    assert any("Amounts differ" in r for r in s.reasons)


def test_no_number_evidence_needs_identical_amounts_and_date():
    assert score_pair(_c("p", "X-1"), _c("g", "Q-99")) is not None  # same amounts + date
    assert score_pair(_c("p", "X-1"), _c("g", "Q-99", dt=date(2024, 4, 12))) is None
    assert score_pair(_c("p", "X-1"), _c("g", "Q-99", taxable="1001")) is None


def test_never_across_suppliers_series_or_document_types():
    assert score_pair(_c("p", "INV/1"), _c("g", "1", gstin=B)) is None
    assert score_pair(_c("p", "A-45", taxable="1", tax="0"), _c("g", "B-45", taxable="9", tax="0")) is None
    assert score_pair(_c("p", "45"), _c("g", "45", doc="Credit Note")) is None


def test_credit_notes_compare_absolute_amounts():
    s = score_pair(
        _c("p", "CN/12/24-25", taxable="-500", tax="-90", doc="Credit Note"),
        _c("g", "12", taxable="500", tax="90", doc="Credit Note"),
    )
    assert s is not None and s.confidence == "high"
    assert pair_differences("CN/12", "Credit Note", Decimal("-500"), Decimal("-90"),
                            "12", "Credit Note", Decimal("500"), Decimal("90")) == (Decimal("0.00"), Decimal("0.00"))


def test_one_to_one_best_score_wins():
    prs = [_c("p1", "INV/001/24-25"), _c("p2", "INV-0001", taxable="999")]
    gs = [_c("g1", "1")]
    out = suggest_matches(prs, gs)
    assert len(out) == 1 and out[0].pr.record_id == "p1"


def test_unrelated_records_get_no_suggestion():
    assert suggest_matches([_c("p", "INV-5", taxable="100")], [_c("g", "77", taxable="9000", tax="5")]) == []


# ─── API ────────────────────────────────────────────────────────────────────────────────

PR_HEADERS = ["Supplier GSTIN", "Invoice Number", "Invoice Date", "Taxable Value", "IGST"]
G_HEADERS = ["GSTIN of supplier", "Invoice number", "Invoice Date", "Taxable Value", "Integrated Tax"]


async def _session_with_unmatched(client, headers):
    cid = await new_client(client, headers, "Acme")
    sid = (await client.post(
        "/api/reconciliations/sessions",
        json={"client_id": cid, "period_month": 4, "period_year": 2024, "name": "Apr"},
        headers=headers,
    )).json()["id"]
    pr = make_excel_bytes(PR_HEADERS, [
        [A, "INV/001/24-25", "10/04/2024", 1000, 180],   # same as 2B "1"
        [A, "A1023", "11/04/2024", 500, 90],             # typo of 2B "A1032"
        [A, "EXACT-9", "12/04/2024", 300, 54],           # exact match
        [B, "77", "13/04/2024", 100, 18],                # nothing similar
    ])
    gstr = make_excel_bytes(G_HEADERS, [
        [A, "1", "10/04/2024", 1000, 180],
        [A, "A1032", "11/04/2024", 500, 90],
        [A, "EXACT-9", "12/04/2024", 300, 54],
        [B, "5000", "20/04/2024", 7000, 1260],
    ])
    await client.post(f"/api/reconciliations/sessions/{sid}/upload/pr", files={"file": ("pr.xlsx", pr)}, headers=headers)
    await client.post(f"/api/reconciliations/sessions/{sid}/upload/gstr2b", files={"file": ("2b.xlsx", gstr)}, headers=headers)
    assert (await client.post(f"/api/reconciliations/sessions/{sid}/run-matching", headers=headers)).status_code == 200
    return sid


async def test_suggestions_endpoint_and_linking(client, db_session):
    tenant, _ = await create_tenant_with_user(db_session, email="admin@a.com")
    await add_user(db_session, tenant.id, email="view@a.com", role=UserRole.VIEWER)
    h = await login(client, "admin@a.com", "AdminPass123!")
    view_h = await login(client, "view@a.com", "Password123!")
    sid = await _session_with_unmatched(client, h)
    url = f"/api/review/sessions/{sid}/suggestions"

    body = (await client.get(url, headers=h)).json()
    pairs = {(i["pr_record"]["invoice_number"], i["gstr2b_record"]["invoice_number"]): i for i in body["items"]}
    assert set(pairs) == {("INV/001/24-25", "1"), ("A1023", "A1032")}
    assert body["total"] == 2 and body["high_confidence"] >= 1
    first = pairs[("INV/001/24-25", "1")]
    assert first["confidence"] == "high" and first["taxable_diff"] == "0.00" and first["reasons"]

    # Viewers can see suggestions but not act on them.
    assert (await client.get(url, headers=view_h)).status_code == 200
    link = {"pr_record_id": first["pr_record"]["id"], "gstr2b_record_id": first["gstr2b_record"]["id"]}
    assert (await client.post("/api/review/matches/manual-link", json=link, headers=view_h)).status_code == 403

    res = await client.post("/api/review/matches/manual-link", json={**link, "reviewer_note": "Suggested match"}, headers=h)
    assert res.status_code == 200 and res.json()["original_status"] == "matched"

    remaining = (await client.get(url, headers=h)).json()
    assert [(i["pr_record"]["invoice_number"], i["gstr2b_record"]["invoice_number"]) for i in remaining["items"]] == [("A1023", "A1032")]

    # A reviewed (e.g. rejected) single-sided record is no longer suggested.
    pr_only = (await client.get(f"/api/reconciliations/sessions/{sid}/results?status=pr_only", headers=h)).json()["items"]
    typo_row = next(i for i in pr_only if i["pr_record"]["invoice_number"] == "A1023")
    await client.patch(f"/api/review/matches/{typo_row['id']}/reject", json={}, headers=h)
    assert (await client.get(url, headers=h)).json()["total"] == 0


async def test_suggestions_are_tenant_scoped(client, db_session):
    await create_tenant_with_user(db_session, tenant_name="A", email="a@a.in")
    await create_tenant_with_user(db_session, tenant_name="B", email="b@b.in")
    a_h = await login(client, "a@a.in", "AdminPass123!")
    b_h = await login(client, "b@b.in", "AdminPass123!")
    sid = await _session_with_unmatched(client, a_h)
    assert (await client.get(f"/api/review/sessions/{sid}/suggestions", headers=b_h)).status_code == 404
