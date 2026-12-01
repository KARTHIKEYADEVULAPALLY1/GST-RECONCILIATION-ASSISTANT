"""File parser for Purchase Register and GSTR-2B spreadsheets (Excel/CSV) using Polars."""

from dataclasses import dataclass
from decimal import Decimal
import io
import re
from typing import Any, Optional

import polars as pl

from app.config import settings
from app.services.ingestion.normalizer import (
    normalize_invoice_number,
    parse_date,
    to_decimal,
    validate_gstin,
)


class FileTooLargeError(Exception):
    """Raised when file size exceeds configured MAX_UPLOAD_SIZE_MB."""
    pass


class UnsupportedFileFormatError(Exception):
    """Raised when file extension or MIME type is not supported."""
    pass


class EmptyFileError(Exception):
    """Raised when file has no content or zero data rows."""
    pass


@dataclass
class ParseError:
    """Error encountered during row-level ingestion."""

    row_number: int
    field: str
    raw_value: Any
    message: str


@dataclass
class ParseResult:
    """Ingestion parse output containing valid rows and collected errors."""

    records: list[dict[str, Any]]
    errors: list[ParseError]
    total_rows: int
    source_type: str


# Canonical column mappings
PR_COLUMN_MAP = {
    # GSTIN
    "supplier_gstin": "supplier_gstin",
    "supplier gstin": "supplier_gstin",
    "vendor_gstin": "supplier_gstin",
    "vendor gstin": "supplier_gstin",
    "gstin": "supplier_gstin",
    "gstin of supplier": "supplier_gstin",
    # Supplier Name
    "supplier_name": "supplier_name",
    "supplier name": "supplier_name",
    "vendor_name": "supplier_name",
    "vendor name": "supplier_name",
    "party_name": "supplier_name",
    "party name": "supplier_name",
    "name": "supplier_name",
    # Invoice Number
    "invoice_number": "invoice_number",
    "invoice number": "invoice_number",
    "invoice_no": "invoice_number",
    "invoice no": "invoice_number",
    "bill_number": "invoice_number",
    "bill number": "invoice_number",
    "bill_no": "invoice_number",
    "bill no": "invoice_number",
    "inv_no": "invoice_number",
    "inv no": "invoice_number",
    # Invoice Date
    "invoice_date": "invoice_date",
    "invoice date": "invoice_date",
    "bill_date": "invoice_date",
    "bill date": "invoice_date",
    "date": "invoice_date",
    # Taxable Value
    "taxable_value": "taxable_value",
    "taxable value": "taxable_value",
    "taxable_amount": "taxable_value",
    "taxable amount": "taxable_value",
    "base_amount": "taxable_value",
    "base amount": "taxable_value",
    # IGST
    "igst": "igst",
    "integrated_tax": "igst",
    "integrated tax": "igst",
    "igst_amount": "igst",
    "igst amount": "igst",
    # CGST
    "cgst": "cgst",
    "central_tax": "cgst",
    "central tax": "cgst",
    "cgst_amount": "cgst",
    "cgst amount": "cgst",
    # SGST
    "sgst": "sgst",
    "state_tax": "sgst",
    "state tax": "sgst",
    "sgst_amount": "sgst",
    "sgst amount": "sgst",
    "ut_tax": "sgst",
    "ut tax": "sgst",
    "utgst": "sgst",
    "state/ut tax": "sgst",
}

GSTR2B_COLUMN_MAP = {
    # GSTIN
    "gstin of supplier": "supplier_gstin",
    "supplier_gstin": "supplier_gstin",
    "supplier gstin": "supplier_gstin",
    "gstin": "supplier_gstin",
    # Supplier Name
    "trade/legal name of the supplier": "supplier_name",
    "trade/legal name": "supplier_name",
    "trade legal name": "supplier_name",
    "trade name": "supplier_name",
    "legal name": "supplier_name",
    "supplier_name": "supplier_name",
    "supplier name": "supplier_name",
    # Invoice Number
    "invoice number": "invoice_number",
    "invoice_number": "invoice_number",
    "invoice no": "invoice_number",
    "invoice_no": "invoice_number",
    # Invoice Date
    "invoice date": "invoice_date",
    "invoice_date": "invoice_date",
    "date": "invoice_date",
    # Document Type
    "document type": "document_type",
    "document_type": "document_type",
    "doc type": "document_type",
    # Place of Supply
    "place of supply": "place_of_supply",
    "place_of_supply": "place_of_supply",
    "pos": "place_of_supply",
    # Reverse Charge
    "reverse charge": "reverse_charge",
    "reverse_charge": "reverse_charge",
    "rcm": "reverse_charge",
    # Taxable Value
    "taxable value (\u20b9)": "taxable_value",
    "taxable value": "taxable_value",
    "taxable_value": "taxable_value",
    "taxable amount": "taxable_value",
    # IGST
    "integrated tax (\u20b9)": "igst",
    "integrated tax(\u20b9)": "igst",
    "integrated tax": "igst",
    "integrated_tax": "igst",
    "igst": "igst",
    # CGST
    "central tax (\u20b9)": "cgst",
    "central tax(\u20b9)": "cgst",
    "central tax": "cgst",
    "central_tax": "cgst",
    "cgst": "cgst",
    # SGST
    "state/ut tax (\u20b9)": "sgst",
    "state/ut tax(\u20b9)": "sgst",
    "state/ut tax": "sgst",
    "state tax": "sgst",
    "sgst": "sgst",
}


def _clean_header(name: str) -> str:
    """Normalize column header string by trimming, removing excessive whitespace, and lowercasing."""
    if not name:
        return ""
    cleaned = re.sub(r'\s+', ' ', str(name).strip().lower())
    return cleaned


def _load_dataframe(file_bytes: bytes, filename: str) -> pl.DataFrame:
    """Load raw bytes into Polars DataFrame according to file extension."""
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(file_bytes) > max_bytes:
        raise FileTooLargeError(
            f"File size ({len(file_bytes)} bytes) exceeds configured limit of {settings.MAX_UPLOAD_SIZE_MB}MB"
        )

    if not file_bytes or not file_bytes.strip():
        raise EmptyFileError("Uploaded file is empty")

    lower_name = filename.lower()
    bio = io.BytesIO(file_bytes)

    if lower_name.endswith('.csv'):
        try:
            df = pl.read_csv(
                bio,
                infer_schema_length=0,
                truncate_ragged_lines=True,
                ignore_errors=True,
            )
        except Exception as exc:
            raise EmptyFileError(f"Failed to parse CSV file: {exc}") from exc
    elif lower_name.endswith(('.xlsx', '.xls')):
        try:
            df = pl.read_excel(bio)
        except Exception:
            # Fallback to openpyxl directly if fastexcel is not compatible
            try:
                import openpyxl
                bio.seek(0)
                wb = openpyxl.load_workbook(bio, data_only=True)
                ws = wb.active
                data = list(ws.iter_rows(values_only=True))
                if not data or len(data) < 1:
                    raise EmptyFileError("Excel sheet is empty")
                headers = [str(c or "").strip() for c in data[0]]
                rows = data[1:]
                col_dict = {h: [row[i] if i < len(row) else None for row in rows] for i, h in enumerate(headers)}
                df = pl.DataFrame(col_dict)
            except Exception as e:
                raise EmptyFileError(f"Failed to parse Excel file: {e}") from e
    else:
        raise UnsupportedFileFormatError(
            f"Unsupported file format for '{filename}'. Only .xlsx and .csv are supported."
        )

    if df.height == 0:
        raise EmptyFileError(f"File '{filename}' contains no data rows")

    return df


def parse_pr_file(file_bytes: bytes, filename: str) -> ParseResult:
    """Parse Purchase Register file into validated records and error logs.

    Expected columns:
    - supplier_gstin (required)
    - supplier_name (optional)
    - invoice_number (required)
    - invoice_date (optional)
    - taxable_value (required)
    - igst (optional, default 0)
    - cgst (optional, default 0)
    - sgst (optional, default 0)
    """
    df = _load_dataframe(file_bytes, filename)

    # Map column headers
    header_mapping: dict[str, str] = {}
    for col in df.columns:
        norm = _clean_header(col)
        if norm in PR_COLUMN_MAP:
            header_mapping[col] = PR_COLUMN_MAP[norm]

    # Validate mandatory columns
    mapped_targets = set(header_mapping.values())
    required_cols = {"supplier_gstin", "invoice_number", "taxable_value"}
    missing = required_cols - mapped_targets
    if missing:
        raise ValueError(
            f"Purchase Register file missing required columns: {', '.join(sorted(missing))}. "
            f"Found headers: {df.columns}"
        )

    records: list[dict[str, Any]] = []
    errors: list[ParseError] = []

    # Iterate through rows
    rows = df.to_dicts()
    for idx, raw_row in enumerate(rows, start=2):  # Row 1 is header
        row_errors: list[ParseError] = []

        # Extract mapped values
        mapped_row: dict[str, Any] = {}
        for original_col, canonical_key in header_mapping.items():
            mapped_row[canonical_key] = raw_row.get(original_col)

        # 1. Supplier GSTIN
        raw_gstin = mapped_row.get("supplier_gstin")
        gstin_str = str(raw_gstin).strip().upper() if raw_gstin is not None else ""
        if not gstin_str or not validate_gstin(gstin_str):
            row_errors.append(
                ParseError(
                    row_number=idx,
                    field="supplier_gstin",
                    raw_value=raw_gstin,
                    message=f"Invalid GSTIN format: '{raw_gstin}'",
                )
            )

        # 2. Invoice Number
        raw_inv = mapped_row.get("invoice_number")
        try:
            norm_inv = normalize_invoice_number(raw_inv)
        except ValueError as e:
            row_errors.append(
                ParseError(
                    row_number=idx,
                    field="invoice_number",
                    raw_value=raw_inv,
                    message=str(e),
                )
            )
            norm_inv = ""

        # 3. Taxable Value
        raw_taxable = mapped_row.get("taxable_value")
        try:
            taxable_val = to_decimal(raw_taxable, "taxable_value")
        except ValueError as e:
            row_errors.append(
                ParseError(
                    row_number=idx,
                    field="taxable_value",
                    raw_value=raw_taxable,
                    message=str(e),
                )
            )
            taxable_val = Decimal("0.00")

        # 4. IGST
        raw_igst = mapped_row.get("igst")
        if raw_igst is not None and str(raw_igst).strip() != "":
            try:
                igst_val = to_decimal(raw_igst, "igst")
            except ValueError as e:
                row_errors.append(
                    ParseError(
                        row_number=idx,
                        field="igst",
                        raw_value=raw_igst,
                        message=str(e),
                    )
                )
                igst_val = Decimal("0.00")
        else:
            igst_val = Decimal("0.00")

        # 5. CGST
        raw_cgst = mapped_row.get("cgst")
        if raw_cgst is not None and str(raw_cgst).strip() != "":
            try:
                cgst_val = to_decimal(raw_cgst, "cgst")
            except ValueError as e:
                row_errors.append(
                    ParseError(
                        row_number=idx,
                        field="cgst",
                        raw_value=raw_cgst,
                        message=str(e),
                    )
                )
                cgst_val = Decimal("0.00")
        else:
            cgst_val = Decimal("0.00")

        # 6. SGST
        raw_sgst = mapped_row.get("sgst")
        if raw_sgst is not None and str(raw_sgst).strip() != "":
            try:
                sgst_val = to_decimal(raw_sgst, "sgst")
            except ValueError as e:
                row_errors.append(
                    ParseError(
                        row_number=idx,
                        field="sgst",
                        raw_value=raw_sgst,
                        message=str(e),
                    )
                )
                sgst_val = Decimal("0.00")
        else:
            sgst_val = Decimal("0.00")

        # Invoice Date
        inv_date = parse_date(mapped_row.get("invoice_date"))

        # Supplier Name
        raw_name = mapped_row.get("supplier_name")
        supp_name = str(raw_name).strip() if raw_name is not None else None

        if row_errors:
            errors.extend(row_errors)
        else:
            total_tax = igst_val + cgst_val + sgst_val
            records.append({
                "row_number": idx,
                "supplier_gstin": gstin_str,
                "supplier_name": supp_name,
                "invoice_number": str(raw_inv).strip(),
                "invoice_number_normalized": norm_inv,
                "invoice_date": inv_date,
                "taxable_value": taxable_val,
                "igst": igst_val,
                "cgst": cgst_val,
                "sgst": sgst_val,
                "total_tax": total_tax,
                "raw_data": {k: (str(v) if v is not None else None) for k, v in raw_row.items()},
            })

    return ParseResult(
        records=records,
        errors=errors,
        total_rows=len(rows),
        source_type="PR",
    )


def parse_gstr2b_file(file_bytes: bytes, filename: str) -> ParseResult:
    """Parse government portal GSTR-2B file into validated records and error logs.

    Expected columns:
    - GSTIN of supplier (required)
    - Trade/Legal name of the Supplier (optional)
    - Invoice number (required)
    - Invoice Date (optional)
    - Taxable Value (₹) (required)
    - Integrated Tax(₹) (optional, default 0)
    - Central Tax(₹) (optional, default 0)
    - State/UT tax(₹) (optional, default 0)
    - Document type (optional)
    - Place of supply (optional)
    - Reverse charge (optional)
    """
    df = _load_dataframe(file_bytes, filename)

    header_mapping: dict[str, str] = {}
    for col in df.columns:
        norm = _clean_header(col)
        if norm in GSTR2B_COLUMN_MAP:
            header_mapping[col] = GSTR2B_COLUMN_MAP[norm]

    mapped_targets = set(header_mapping.values())
    required_cols = {"supplier_gstin", "invoice_number", "taxable_value"}
    missing = required_cols - mapped_targets
    if missing:
        raise ValueError(
            f"GSTR-2B file missing required columns: {', '.join(sorted(missing))}. "
            f"Found headers: {df.columns}"
        )

    records: list[dict[str, Any]] = []
    errors: list[ParseError] = []

    rows = df.to_dicts()
    for idx, raw_row in enumerate(rows, start=2):
        row_errors: list[ParseError] = []

        mapped_row: dict[str, Any] = {}
        for original_col, canonical_key in header_mapping.items():
            mapped_row[canonical_key] = raw_row.get(original_col)

        # 1. Supplier GSTIN
        raw_gstin = mapped_row.get("supplier_gstin")
        gstin_str = str(raw_gstin).strip().upper() if raw_gstin is not None else ""
        if not gstin_str or not validate_gstin(gstin_str):
            row_errors.append(
                ParseError(
                    row_number=idx,
                    field="supplier_gstin",
                    raw_value=raw_gstin,
                    message=f"Invalid GSTIN format: '{raw_gstin}'",
                )
            )

        # 2. Invoice Number
        raw_inv = mapped_row.get("invoice_number")
        try:
            norm_inv = normalize_invoice_number(raw_inv)
        except ValueError as e:
            row_errors.append(
                ParseError(
                    row_number=idx,
                    field="invoice_number",
                    raw_value=raw_inv,
                    message=str(e),
                )
            )
            norm_inv = ""

        # 3. Taxable Value
        raw_taxable = mapped_row.get("taxable_value")
        try:
            taxable_val = to_decimal(raw_taxable, "taxable_value")
        except ValueError as e:
            row_errors.append(
                ParseError(
                    row_number=idx,
                    field="taxable_value",
                    raw_value=raw_taxable,
                    message=str(e),
                )
            )
            taxable_val = Decimal("0.00")

        # 4. IGST
        raw_igst = mapped_row.get("igst")
        if raw_igst is not None and str(raw_igst).strip() != "":
            try:
                igst_val = to_decimal(raw_igst, "igst")
            except ValueError as e:
                row_errors.append(
                    ParseError(
                        row_number=idx,
                        field="igst",
                        raw_value=raw_igst,
                        message=str(e),
                    )
                )
                igst_val = Decimal("0.00")
        else:
            igst_val = Decimal("0.00")

        # 5. CGST
        raw_cgst = mapped_row.get("cgst")
        if raw_cgst is not None and str(raw_cgst).strip() != "":
            try:
                cgst_val = to_decimal(raw_cgst, "cgst")
            except ValueError as e:
                row_errors.append(
                    ParseError(
                        row_number=idx,
                        field="cgst",
                        raw_value=raw_cgst,
                        message=str(e),
                    )
                )
                cgst_val = Decimal("0.00")
        else:
            cgst_val = Decimal("0.00")

        # 6. SGST
        raw_sgst = mapped_row.get("sgst")
        if raw_sgst is not None and str(raw_sgst).strip() != "":
            try:
                sgst_val = to_decimal(raw_sgst, "sgst")
            except ValueError as e:
                row_errors.append(
                    ParseError(
                        row_number=idx,
                        field="sgst",
                        raw_value=raw_sgst,
                        message=str(e),
                    )
                )
                sgst_val = Decimal("0.00")
        else:
            sgst_val = Decimal("0.00")

        inv_date = parse_date(mapped_row.get("invoice_date"))

        raw_name = mapped_row.get("supplier_name")
        supp_name = str(raw_name).strip() if raw_name is not None else None

        raw_doc_type = mapped_row.get("document_type")
        doc_type = str(raw_doc_type).strip() if raw_doc_type is not None else None

        raw_pos = mapped_row.get("place_of_supply")
        pos = str(raw_pos).strip() if raw_pos is not None else None

        # Reverse Charge parsing: Y/N/True/False
        raw_rc = mapped_row.get("reverse_charge")
        reverse_charge = False
        if raw_rc is not None:
            rc_str = str(raw_rc).strip().upper()
            reverse_charge = rc_str in {"Y", "YES", "TRUE", "1"}

        if row_errors:
            errors.extend(row_errors)
        else:
            total_tax = igst_val + cgst_val + sgst_val
            records.append({
                "supplier_gstin": gstin_str,
                "supplier_name": supp_name,
                "invoice_number": str(raw_inv).strip(),
                "invoice_number_normalized": norm_inv,
                "invoice_date": inv_date,
                "document_type": doc_type,
                "place_of_supply": pos,
                "reverse_charge": reverse_charge,
                "taxable_value": taxable_val,
                "igst": igst_val,
                "cgst": cgst_val,
                "sgst": sgst_val,
                "total_tax": total_tax,
                "raw_data": {k: (str(v) if v is not None else None) for k, v in raw_row.items()},
            })

    return ParseResult(
        records=records,
        errors=errors,
        total_rows=len(rows),
        source_type="GSTR2B",
    )
