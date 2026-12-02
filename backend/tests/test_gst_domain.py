"""GST domain edge cases: portal GSTR-2B layout, CESS, number formats, credit/debit notes,
tax-head checks and tolerance boundaries."""

from datetime import date
from decimal import Decimal
import io

import openpyxl
import pytest

from app.models.reconciliation import MatchStatus
from app.services.ingestion.normalizer import to_decimal, to_optional_decimal
from app.services.ingestion.parser import (
    MissingColumnsError,
    UnsupportedFileFormatError,
    parse_gstr2b_file,
    parse_pr_file,
)
from app.services.ingestion.validator import validate_pr_records
from app.services.matching.classifier import classify_document_type
from app.services.matching.engine import MatchInput, ReconciliationEngine

GSTIN_A = "27AAPFU0939F1ZV"
GSTIN_B = "29GGGGG1314R9Z6"


# ─── Portal-format GSTR-2B workbook ─────────────────────────────────────────────────────

def _portal_workbook() -> bytes:
    """Mimic the GST portal export: Read-me sheet, title rows, two-row merged headers,
    B2B + B2B-CDNR data sheets and an amendment sheet."""
    wb = openpyxl.Workbook()
    wb.active.title = "Read me"
    wb.active.append(["Goods and Services Tax - GSTR-2B"])

    b2b = wb.create_sheet("B2B")
    b2b.append(["Goods and Services Tax - GSTR 2B"])
    b2b.append([])
    b2b.append(["Taxable inward supplies received from registered persons"])
    b2b.append([])
    b2b.append([
        "GSTIN of supplier", "Trade/Legal name", "Invoice Details", None, None, None,
        "Place of supply", "Supply Attract Reverse Charge", "Taxable Value (₹)",
        "Tax Amount", None, None, None, "GSTR-1/IFF/GSTR-5 Period", "GSTR-1/IFF/GSTR-5 Filing Date",
        "ITC Availability", "Reason", "Applicable % of Tax Rate", "Source", "IRN", "IRN Date",
    ])
    b2b.merge_cells("C5:F5")
    b2b.merge_cells("J5:M5")
    b2b.append([
        None, None, "Invoice number", "Invoice type", "Invoice Date", "Invoice Value(₹)",
        None, None, None, "Integrated Tax(₹)", "Central Tax(₹)", "State/UT Tax(₹)", "Cess(₹)",
    ])
    b2b.append([GSTIN_A, "Alpha Ltd", "INV/001", "Regular", "01/04/2024", 1180, "27-Maharashtra", "N",
                1000, 0, 90, 90, 0, "Apr'24", "11/05/2024", "Yes", None, None, None, None, None])
    b2b.append([GSTIN_B, "Beta Motors", "BM-77", "Regular", "05/04/2024", 1530, "29-Karnataka", "Y",
                1000, 280, 0, 0, 250, "Apr'24", "11/05/2024", "No", "POS rule", None, None, None, None])
    b2b.append(["BADGSTIN", "Broken", "X-1", "Regular", "05/04/2024", 100, None, "N",
                100, 18, 0, 0, 0, None, None, "Yes", None, None, None, None, None])
    b2b.append([None, "Total", None, None, None, 2810, None, None, 2100, 298, 90, 90, 250])

    cdnr = wb.create_sheet("B2B-CDNR")
    cdnr.append(["Credit/Debit notes (Original)"])
    cdnr.append([])
    cdnr.append([
        "GSTIN of supplier", "Trade/Legal name", "Credit note/Debit note details", None, None, None, None,
        "Place of supply", "Supply Attract Reverse Charge", "Taxable Value (₹)", "Tax Amount", None, None, None,
    ])
    cdnr.append([
        None, None, "Note number", "Note type", "Note Supply type", "Note date", "Note Value (₹)",
        None, None, None, "Integrated Tax(₹)", "Central Tax(₹)", "State/UT Tax(₹)", "Cess(₹)",
    ])
    cdnr.append([GSTIN_A, "Alpha Ltd", "INV/001", "Credit Note", "Regular", "20/04/2024", 118,
                 "27-Maharashtra", "N", 100, 0, 9, 9, 0])

    b2ba = wb.create_sheet("B2BA")
    b2ba.append(["Amendments"])
    b2ba.append(["something"])

    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def test_portal_gstr2b_multi_row_headers_and_cdnr_sheet():
    result = parse_gstr2b_file(_portal_workbook(), "GSTR2B_042024.xlsx")

    assert result.sheets_used == ["B2B", "B2B-CDNR"]
    assert result.total_rows == 4  # 3 B2B documents (one invalid) + 1 credit note; total row skipped
    assert result.skipped_rows == 1
    assert len(result.records) == 3
    assert len(result.errors) == 1
    assert result.errors[0].sheet == "B2B"
    assert result.errors[0].row_number == 9
    assert result.errors[0].field == "supplier_gstin"
    assert any("B2BA" in n for n in result.notices)

    alpha, beta, note = result.records
    assert alpha["invoice_number"] == "INV/001"
    assert alpha["invoice_date"] == date(2024, 4, 1)
    assert alpha["taxable_value"] == Decimal("1000.00")
    assert alpha["total_tax"] == Decimal("180.00")
    assert alpha["place_of_supply"] == "27-Maharashtra"
    assert alpha["source_sheet"] == "B2B"

    assert beta["reverse_charge"] is True
    assert beta["cess"] == Decimal("250.00")
    assert beta["total_tax"] == Decimal("530.00")  # IGST 280 + cess 250
    assert beta["itc_availability"] == "No"

    assert note["document_type"] == "Credit Note"
    assert note["invoice_date"] == date(2024, 4, 20)
    assert note["source_sheet"] == "B2B-CDNR"
    assert note["total_tax"] == Decimal("18.00")


def test_pr_csv_with_indian_number_formats_cess_and_semicolons():
    csv_text = (
        "Party GSTIN;Party Name;Bill No;Bill Date;Taxable Amount;IGST Amount;CGST Amount;SGST Amount;Cess Amount\n"
        f"{GSTIN_A};Alpha;A-1;01/04/2024;\"1,00,000.50\";-;₹ 9,000.05;9000.05;\n"
        f"{GSTIN_B};Beta;CN-9;02/04/2024;(500.00);(90.00);0;0;(10.00)\n"
    )
    result = parse_pr_file(csv_text.encode("utf-8-sig"), "books.csv")
    assert result.errors == []
    first, second = result.records
    assert first["taxable_value"] == Decimal("100000.50")
    assert first["igst"] == Decimal("0.00")
    assert first["total_tax"] == Decimal("18000.10")
    assert second["taxable_value"] == Decimal("-500.00")
    assert second["cess"] == Decimal("-10.00")
    assert second["total_tax"] == Decimal("-100.00")


def test_rows_are_never_silently_dropped():
    csv_text = (
        "GSTIN,Invoice No,Taxable Value\n"
        f"{GSTIN_A},A-1,100\n"
        f"{GSTIN_A},,100\n"
        f"{GSTIN_A},A-3,abc\n"
        ",,\n"
    )
    result = parse_pr_file(csv_text.encode(), "pr.csv")
    assert result.total_rows == 3
    assert len(result.records) == 1
    assert result.rejected_row_count == 2
    assert {e.field for e in result.errors} == {"invoice_number", "taxable_value"}


def test_xls_and_missing_columns_give_clear_errors():
    with pytest.raises(UnsupportedFileFormatError, match="save it as .xlsx"):
        parse_pr_file(b"\xd0\xcf\x11\xe0 fake ole", "legacy.xls")
    with pytest.raises(MissingColumnsError):
        parse_pr_file(b"foo,bar\n1,2\n", "pr.csv")
    with pytest.raises(UnsupportedFileFormatError):
        parse_pr_file(b"not a zip", "pr.xlsx")


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("1,23,456.78", Decimal("123456.78")),
        ("₹ 1,000", Decimal("1000.00")),
        ("Rs. 250.005", Decimal("250.01")),
        ("INR 10", Decimal("10.00")),
        ("(1,500.00)", Decimal("-1500.00")),
        ("75.50-", Decimal("-75.50")),
        (Decimal("2.675"), Decimal("2.68")),
        (2.675, Decimal("2.68")),
    ],
)
def test_to_decimal_indian_formats(raw, expected):
    assert to_decimal(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "  ", "-", "NA", "nil"])
def test_optional_amounts_treat_nil_markers_as_zero(raw):
    assert to_optional_decimal(raw) == Decimal("0.00")


def test_validator_includes_cess_in_total_check():
    records = [{
        "row_number": 2, "supplier_gstin": GSTIN_A, "invoice_number": "A", "invoice_number_normalized": "A",
        "taxable_value": Decimal("100"), "igst": Decimal("28"), "cgst": Decimal("0"), "sgst": Decimal("0"),
        "cess": Decimal("12"), "total_tax": Decimal("40"), "invoice_date": date(2024, 4, 1),
    }]
    assert [w for w in validate_pr_records(records) if w.field == "total_tax"] == []
    records[0]["total_tax"] = Decimal("28")
    assert any(w.field == "total_tax" for w in validate_pr_records(records))


# ─── Matching engine: GST specifics ─────────────────────────────────────────────────────

def _rec(rid, inv, taxable, igst="0", cgst="0", sgst="0", cess="0", gstin=GSTIN_A, doc=None, dt=None):
    igst, cgst, sgst, cess = (Decimal(x) for x in (igst, cgst, sgst, cess))
    return MatchInput(
        id=rid, supplier_gstin=gstin, invoice_number_normalized=inv, taxable_value=Decimal(taxable),
        total_tax=igst + cgst + sgst + cess, igst=igst, cgst=cgst, sgst=sgst, cess=cess,
        document_type=doc, invoice_date=dt,
    )


def _by_pr(results):
    return {r.pr_record_id: r for r in results if r.pr_record_id}


def test_credit_note_with_same_number_as_invoice_is_not_a_duplicate():
    pr = [_rec("p1", "45", "1000", igst="180"), _rec("p2", "45", "-100", igst="-18")]
    g = [_rec("g1", "45", "1000", igst="180", doc="Invoice"), _rec("g2", "45", "100", igst="18", doc="Credit Note")]
    results = ReconciliationEngine().run(pr, g)
    statuses = {(r.pr_record_id, r.gstr2b_record_id): r.match_status for r in results}
    assert statuses == {("p1", "g1"): MatchStatus.MATCHED, ("p2", "g2"): MatchStatus.MATCHED}


def test_tax_head_mismatch_is_flagged_even_when_total_tax_agrees():
    pr = [_rec("p1", "A1", "1000", cgst="90", sgst="90")]
    g = [_rec("g1", "A1", "1000", igst="180")]
    result = ReconciliationEngine().run(pr, g)[0]
    assert result.match_status == MatchStatus.AMOUNT_MISMATCH
    assert result.tax_diff == Decimal("0.00")
    assert "Tax head mismatch" in result.mismatch_reason


def test_cess_difference_is_flagged():
    pr = [_rec("p1", "A1", "1000", igst="280", cess="120")]
    g = [_rec("g1", "A1", "1000", igst="280", cess="100")]
    result = ReconciliationEngine().run(pr, g)[0]
    assert result.match_status == MatchStatus.AMOUNT_MISMATCH
    assert result.tax_diff == Decimal("20.00")


def test_document_class_fallback_pairs_records_and_explains():
    pr = [_rec("p1", "77", "500", igst="90")]  # books have no doc-type column
    g = [_rec("g1", "77", "500", igst="90", doc="Credit Note")]
    result = ReconciliationEngine().run(pr, g)[0]
    assert (result.pr_record_id, result.gstr2b_record_id) == ("p1", "g1")
    assert result.match_status == MatchStatus.MATCHED
    assert "Document type differs" in result.mismatch_reason


def test_invoice_date_difference_is_noted_without_changing_status():
    pr = [_rec("p1", "A1", "100", igst="18", dt=date(2024, 4, 1))]
    g = [_rec("g1", "A1", "100", igst="18", dt=date(2024, 4, 3))]
    result = ReconciliationEngine().run(pr, g)[0]
    assert result.match_status == MatchStatus.MATCHED
    assert "Invoice date differs" in result.mismatch_reason


@pytest.mark.parametrize(
    "pr_taxable, expected",
    [
        ("1001.00", MatchStatus.MATCHED_WITH_TOLERANCE),  # diff exactly equals tolerance → inclusive
        ("1001.01", MatchStatus.AMOUNT_MISMATCH),  # one paisa over
        ("999.00", MatchStatus.MATCHED_WITH_TOLERANCE),  # negative direction
    ],
)
def test_tolerance_boundaries(pr_taxable, expected):
    pr = [_rec("p1", "A1", pr_taxable, igst="180")]
    g = [_rec("g1", "A1", "1000", igst="180")]
    assert ReconciliationEngine(tolerance=Decimal("1.00")).run(pr, g)[0].match_status == expected


def test_every_record_appears_exactly_once():
    pr = [_rec("p1", "A", "1"), _rec("p2", "A", "1"), _rec("p3", "B", "1"), _rec("p4", "C", "1", gstin=GSTIN_B)]
    g = [_rec("g1", "B", "1"), _rec("g2", "B", "1"), _rec("g3", "D", "1"), _rec("g4", "C", "2", gstin=GSTIN_B)]
    results = ReconciliationEngine().run(pr, g)
    pr_ids = [r.pr_record_id for r in results if r.pr_record_id]
    g_ids = [r.gstr2b_record_id for r in results if r.gstr2b_record_id]
    assert sorted(pr_ids) == ["p1", "p2", "p3", "p4"]
    assert sorted(g_ids) == ["g1", "g2", "g3", "g4"]


def test_negative_tolerance_rejected():
    with pytest.raises(ValueError):
        ReconciliationEngine(tolerance=Decimal("-1"))


@pytest.mark.parametrize(
    "number, doc_type, taxable, expected",
    [
        ("123", "Credit Note", None, "credit_note"),
        ("123", "C", None, "credit_note"),
        ("123", "Debit Note", None, "debit_note"),
        ("CN123", "Invoice", None, "invoice"),  # explicit type wins over prefix
        ("123", None, Decimal("-5"), "credit_note"),
        ("CRN55", None, None, "credit_note"),
        ("DN55", None, None, "debit_note"),
        ("INV55", "Regular", None, "invoice"),
    ],
)
def test_classify_document_type(number, doc_type, taxable, expected):
    assert classify_document_type(number, doc_type, taxable) == expected


# ─── GSTIN check digit & export date formats ───────────────────────────────────────────

from app.services.ingestion.normalizer import gstin_checksum_valid, parse_date  # noqa: E402


@pytest.mark.parametrize(
    "gstin, expected",
    [
        ("27AAPFU0939F1ZV", True),
        ("27aapfu0939f1zv", True),   # case-insensitive
        ("27AAPFU0939F1ZW", False),  # last character altered
        ("27AAPFU0939F1Z", False),   # wrong length
        ("", False),
        (None, False),
    ],
)
def test_gstin_checksum(gstin, expected):
    assert gstin_checksum_valid(gstin) is expected


def test_checksum_failure_is_a_warning_not_a_rejection():
    record = {
        "row_number": 2, "supplier_gstin": "27AAPFU0939F1ZW", "invoice_number": "A",
        "invoice_number_normalized": "A", "taxable_value": Decimal("100"), "igst": Decimal("18"),
        "cgst": Decimal("0"), "sgst": Decimal("0"), "cess": Decimal("0"), "total_tax": Decimal("18"),
        "invoice_date": date(2024, 4, 1),
    }
    findings = [w for w in validate_pr_records([record]) if w.field == "supplier_gstin"]
    assert len(findings) == 1
    assert findings[0].severity == "warning" and "check digit" in findings[0].message
    # The row still parses and imports.
    csv_text = "GSTIN,Invoice No,Taxable Value\n27AAPFU0939F1ZW,A-1,100\n"
    assert len(parse_pr_file(csv_text.encode(), "pr.csv").records) == 1


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("2024-04-15 00:00:00", date(2024, 4, 15)),     # CSV export of an Excel date cell
        ("2024-04-15T00:00:00.000", date(2024, 4, 15)),
        ("15.04.2024", date(2024, 4, 15)),
        ("15/04/24", date(2024, 4, 15)),
        ("15-Apr-24", date(2024, 4, 15)),
        ("15/04/2024", date(2024, 4, 15)),              # day-first still wins
        ("not a date", None),
    ],
)
def test_parse_date_export_formats(raw, expected):
    assert parse_date(raw) == expected
