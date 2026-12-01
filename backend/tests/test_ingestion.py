"""Unit tests for ingestion parser, column mapping, error collection, and Decimal validation."""

import csv
from decimal import Decimal
import io

import openpyxl
import pytest

from app.services.ingestion.normalizer import to_decimal
from app.services.ingestion.parser import (
    EmptyFileError,
    ParseResult,
    parse_gstr2b_file,
    parse_pr_file,
)


def make_excel_bytes(headers: list[str], rows: list[list]) -> bytes:
    """Helper to generate in-memory .xlsx file bytes."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def make_csv_bytes(headers: list[str], rows: list[list]) -> bytes:
    """Helper to generate in-memory .csv file bytes."""
    bio = io.StringIO()
    writer = csv.writer(bio)
    writer.writerow(headers)
    for r in rows:
        writer.writerow(r)
    return bio.getvalue().encode('utf-8')


def test_parse_pr_file_valid_data():
    """Verify parse_pr_file processes valid rows into ParseResult without errors."""
    headers = [
        "Supplier GSTIN",
        "Supplier Name",
        "Invoice Number",
        "Invoice Date",
        "Taxable Value",
        "IGST",
        "CGST",
        "SGST",
    ]
    rows = [
        ["27AAPFU0939F1ZV", "Alpha Traders", "INV/2024/001", "01/04/2024", "10000.00", "0.00", "900.00", "900.00"],
        ["29GGGGG1314R9Z6", "Beta Corp", "INV-102", "05/04/2024", "25000.50", "4500.09", "0.00", "0.00"],
    ]
    file_bytes = make_excel_bytes(headers, rows)

    result = parse_pr_file(file_bytes, "purchase_register.xlsx")

    assert isinstance(result, ParseResult)
    assert len(result.errors) == 0
    assert len(result.records) == 2
    assert result.records[0]["supplier_gstin"] == "27AAPFU0939F1ZV"
    assert result.records[0]["invoice_number_normalized"] == "INV2024001"
    assert result.records[0]["taxable_value"] == Decimal("10000.00")
    assert result.records[0]["total_tax"] == Decimal("1800.00")

    # Verify strict Decimal arithmetic: no float values anywhere in parsed records
    for rec in result.records:
        for field in ("taxable_value", "igst", "cgst", "sgst", "total_tax"):
            assert isinstance(rec[field], Decimal), f"Field {field} is not a Decimal instance"
            assert not isinstance(rec[field], float), f"Field {field} must not be float"


def test_parse_pr_file_invalid_gstin():
    """Verify that rows with invalid GSTIN format are collected in ParseError list."""
    headers = ["Supplier GSTIN", "Invoice Number", "Taxable Value"]
    rows = [
        ["INVALID_GSTIN_123", "INV-001", "5000.00"],
        ["27AAPFU0939F1ZV", "INV-002", "8000.00"],
    ]
    file_bytes = make_csv_bytes(headers, rows)

    result = parse_pr_file(file_bytes, "pr.csv")

    assert len(result.errors) == 1
    assert result.errors[0].field == "supplier_gstin"
    assert result.errors[0].row_number == 2
    assert len(result.records) == 1
    assert result.records[0]["invoice_number_normalized"] == "INV002"


def test_parse_pr_file_empty_file():
    """Verify that empty file bytes raise EmptyFileError."""
    with pytest.raises(EmptyFileError):
        parse_pr_file(b"", "empty.xlsx")


def test_parse_pr_file_missing_required_columns():
    """Verify that missing mandatory columns raise a descriptive ValueError."""
    headers = ["Supplier Name", "Invoice Date"]  # Missing GSTIN, Invoice Number, Taxable Value
    rows = [["Vendor A", "01/04/2024"]]
    file_bytes = make_excel_bytes(headers, rows)

    with pytest.raises(ValueError) as excinfo:
        parse_pr_file(file_bytes, "missing_cols.xlsx")

    assert "missing required columns" in str(excinfo.value).lower()


def test_to_decimal_always_returns_decimal():
    """Confirm to_decimal converts diverse inputs strictly to Decimal."""
    d1 = to_decimal("4500.25")
    d2 = to_decimal(4500)
    d3 = to_decimal(Decimal("4500.250"))
    assert isinstance(d1, Decimal)
    assert isinstance(d2, Decimal)
    assert isinstance(d3, Decimal)
    assert not isinstance(d1, float)


def test_parse_gstr2b_official_format():
    """Verify parsing government GSTR-2B official column layout."""
    headers = [
        "GSTIN of supplier",
        "Trade/Legal name of the Supplier",
        "Invoice number",
        "Invoice Date",
        "Taxable Value (\u20b9)",
        "Integrated Tax(\u20b9)",
        "Central Tax(\u20b9)",
        "State/UT tax(\u20b9)",
        "Document type",
        "Reverse charge",
        "Place of supply",
    ]
    rows = [
        [
            "27AAPFU0939F1ZV",
            "Govt Supplier Ltd",
            "GOV/2024/99",
            "15/04/2024",
            "50000.00",
            "9000.00",
            "0.00",
            "0.00",
            "Invoice",
            "N",
            "27-Maharashtra",
        ]
    ]
    file_bytes = make_excel_bytes(headers, rows)
    result = parse_gstr2b_file(file_bytes, "gstr2b.xlsx")

    assert len(result.errors) == 0
    assert len(result.records) == 1
    rec = result.records[0]
    assert rec["supplier_gstin"] == "27AAPFU0939F1ZV"
    assert rec["invoice_number_normalized"] == "GOV202499"
    assert rec["taxable_value"] == Decimal("50000.00")
    assert rec["total_tax"] == Decimal("9000.00")
    assert rec["reverse_charge"] is False
    assert isinstance(rec["total_tax"], Decimal)
