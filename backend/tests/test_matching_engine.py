"""Unit tests for ReconciliationEngine covering all status outcomes and Decimal tolerance."""

from decimal import Decimal
from app.models.reconciliation import MatchStatus
from app.services.matching.engine import MatchInput, ReconciliationEngine


def make_pr(record_id: str, gstin: str, inv_no: str, taxable: str, total_tax: str) -> MatchInput:
    """Helper creating a PR MatchInput."""
    return MatchInput(
        id=record_id,
        supplier_gstin=gstin,
        invoice_number_normalized=inv_no,
        taxable_value=Decimal(taxable),
        total_tax=Decimal(total_tax),
    )


def make_gstr(record_id: str, gstin: str, inv_no: str, taxable: str, total_tax: str) -> MatchInput:
    """Helper creating a GSTR-2B MatchInput."""
    return MatchInput(
        id=record_id,
        supplier_gstin=gstin,
        invoice_number_normalized=inv_no,
        taxable_value=Decimal(taxable),
        total_tax=Decimal(total_tax),
    )


def test_exact_match():
    """Test 1: Identical GSTIN, invoice number, and amounts produce MATCHED."""
    engine = ReconciliationEngine()
    pr = [make_pr("pr-1", "27AAPFU0939F1ZV", "INV001", "10000.00", "1800.00")]
    gstr = [make_gstr("gstr-1", "27AAPFU0939F1ZV", "INV001", "10000.00", "1800.00")]

    results = engine.run(pr, gstr)
    assert len(results) == 1
    assert results[0].match_status == MatchStatus.MATCHED
    assert results[0].pr_record_id == "pr-1"
    assert results[0].gstr2b_record_id == "gstr-1"
    assert results[0].taxable_diff is None
    assert results[0].tax_diff is None


def test_amount_mismatch():
    """Test 2: Matching invoice with differing taxable value produces AMOUNT_MISMATCH."""
    engine = ReconciliationEngine()
    pr = [make_pr("pr-1", "27AAPFU0939F1ZV", "INV001", "10000.00", "1800.00")]
    gstr = [make_gstr("gstr-1", "27AAPFU0939F1ZV", "INV001", "9000.00", "1620.00")]

    results = engine.run(pr, gstr)
    assert len(results) == 1
    assert results[0].match_status == MatchStatus.AMOUNT_MISMATCH
    assert results[0].taxable_diff == Decimal("1000.00")
    assert results[0].tax_diff == Decimal("180.00")
    assert "Taxable value difference" in (results[0].mismatch_reason or "")


def test_pr_only():
    """Test 3: Invoice present only in PR produces PR_ONLY."""
    engine = ReconciliationEngine()
    pr = [make_pr("pr-1", "27AAPFU0939F1ZV", "INV001", "5000.00", "900.00")]
    gstr = []

    results = engine.run(pr, gstr)
    assert len(results) == 1
    assert results[0].match_status == MatchStatus.PR_ONLY
    assert results[0].pr_record_id == "pr-1"
    assert results[0].gstr2b_record_id is None


def test_gstr2b_only():
    """Test 4: Invoice present only in GSTR-2B produces GSTR2B_ONLY."""
    engine = ReconciliationEngine()
    pr = []
    gstr = [make_gstr("gstr-1", "27AAPFU0939F1ZV", "INV001", "5000.00", "900.00")]

    results = engine.run(pr, gstr)
    assert len(results) == 1
    assert results[0].match_status == MatchStatus.GSTR2B_ONLY
    assert results[0].pr_record_id is None
    assert results[0].gstr2b_record_id == "gstr-1"


def test_duplicate_in_pr():
    """Test 5: Multiple PR records with same GSTIN and normalized invoice number produce DUPLICATE_IN_PR."""
    engine = ReconciliationEngine()
    pr = [
        make_pr("pr-1", "27AAPFU0939F1ZV", "INV001", "5000.00", "900.00"),
        make_pr("pr-2", "27AAPFU0939F1ZV", "INV001", "5000.00", "900.00"),
    ]
    gstr = [make_gstr("gstr-1", "27AAPFU0939F1ZV", "INV001", "5000.00", "900.00")]

    results = engine.run(pr, gstr)
    pr_dups = [r for r in results if r.match_status == MatchStatus.DUPLICATE_IN_PR]
    assert len(pr_dups) == 2


def test_duplicate_in_gstr2b():
    """Test 6: Multiple GSTR-2B records for one PR invoice match one and flag the rest as DUPLICATE_IN_GSTR2B."""
    engine = ReconciliationEngine()
    pr = [make_pr("pr-1", "27AAPFU0939F1ZV", "INV001", "5000.00", "900.00")]
    gstr = [
        make_gstr("gstr-1", "27AAPFU0939F1ZV", "INV001", "5000.00", "900.00"),
        make_gstr("gstr-2", "27AAPFU0939F1ZV", "INV001", "5000.00", "900.00"),
    ]

    results = engine.run(pr, gstr)
    statuses = [r.match_status for r in results]
    assert MatchStatus.MATCHED in statuses
    assert MatchStatus.DUPLICATE_IN_GSTR2B in statuses


def test_tolerance_matching_success():
    """Test 7: Difference within tolerance threshold produces MATCHED_WITH_TOLERANCE."""
    engine = ReconciliationEngine(tolerance=Decimal("5.00"))
    pr = [make_pr("pr-1", "27AAPFU0939F1ZV", "INV001", "10004.50", "1802.00")]
    gstr = [make_gstr("gstr-1", "27AAPFU0939F1ZV", "INV001", "10000.00", "1800.00")]

    results = engine.run(pr, gstr)
    assert len(results) == 1
    assert results[0].match_status == MatchStatus.MATCHED_WITH_TOLERANCE
    assert "tolerance" in (results[0].mismatch_reason or "")


def test_tolerance_matching_failure():
    """Test 8: Difference exceeding tolerance threshold produces AMOUNT_MISMATCH."""
    engine = ReconciliationEngine(tolerance=Decimal("5.00"))
    pr = [make_pr("pr-1", "27AAPFU0939F1ZV", "INV001", "10010.00", "1800.00")]
    gstr = [make_gstr("gstr-1", "27AAPFU0939F1ZV", "INV001", "10000.00", "1800.00")]

    results = engine.run(pr, gstr)
    assert len(results) == 1
    assert results[0].match_status == MatchStatus.AMOUNT_MISMATCH


def test_decimal_rounding_subcent():
    """Test 9: Differences smaller than half a cent round to 0.00 (sub-cent tolerance)."""
    engine = ReconciliationEngine()
    pr = [make_pr("pr-1", "27AAPFU0939F1ZV", "INV001", "1000.004", "180.00")]
    gstr = [make_gstr("gstr-1", "27AAPFU0939F1ZV", "INV001", "1000.00", "180.00")]

    results = engine.run(pr, gstr)
    assert len(results) == 1
    assert results[0].match_status == MatchStatus.MATCHED


def test_empty_inputs():
    """Test 10: Both empty datasets return empty list without error."""
    engine = ReconciliationEngine()
    results = engine.run([], [])
    assert results == []


def test_mixed_statuses_scenario():
    """Test 11: Combined dataset with exact match, mismatch, PR only, and 2B only."""
    engine = ReconciliationEngine(tolerance=Decimal("1.00"))
    pr = [
        make_pr("pr-1", "27AAPFU0939F1ZV", "INV001", "1000.00", "180.00"),  # exact match
        make_pr("pr-2", "27AAPFU0939F1ZV", "INV002", "2000.00", "360.00"),  # amount mismatch
        make_pr("pr-3", "27AAPFU0939F1ZV", "INV003", "3000.00", "540.00"),  # PR only
    ]
    gstr = [
        make_gstr("gstr-1", "27AAPFU0939F1ZV", "INV001", "1000.00", "180.00"),
        make_gstr("gstr-2", "27AAPFU0939F1ZV", "INV002", "2500.00", "450.00"),
        make_gstr("gstr-4", "27AAPFU0939F1ZV", "INV004", "4000.00", "720.00"),  # GSTR only
    ]

    results = engine.run(pr, gstr)
    status_map = {r.match_status for r in results}
    assert MatchStatus.MATCHED in status_map
    assert MatchStatus.AMOUNT_MISMATCH in status_map
    assert MatchStatus.PR_ONLY in status_map
    assert MatchStatus.GSTR2B_ONLY in status_map
    assert len(results) == 4
