"""Parser for Purchase Register and GSTR-2B spreadsheets (.xlsx / .csv).

Design notes
------------
* The GST portal's GSTR-2B Excel export is not a flat table: each data sheet (``B2B``,
  ``B2B-CDNR`` ...) starts with title rows and uses a two-row header where a parent cell
  such as "Invoice Details" / "Tax Amount" spans the actual column names. The parser
  therefore *detects* the header row (scanning the first rows of every sheet) and resolves
  each column name from the header row, falling back to the parent row above it.
* When a workbook contains the portal's ``B2B`` / ``B2B-CDNR`` sheets, both are read so that
  invoices and credit/debit notes are reconciled together. Amendment and import sheets are
  reported as skipped instead of being silently mixed in.
* Every row either becomes a record or produces at least one :class:`ParseError` — rows are
  never dropped silently. Completely blank rows and subtotal rows (no GSTIN and no document
  number) are skipped and counted.
* Amounts are converted with :func:`to_decimal` (no float arithmetic).
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
import io
import re
from typing import Any, Iterable, Optional
import zipfile

from app.config import settings
from app.services.ingestion.normalizer import (
    normalize_invoice_number,
    parse_date,
    to_decimal,
    to_optional_decimal,
    validate_gstin,
)


class FileTooLargeError(Exception):
    """Raised when file size exceeds configured MAX_UPLOAD_SIZE_MB."""


class UnsupportedFileFormatError(Exception):
    """Raised when the file extension or content is not a supported spreadsheet."""


class EmptyFileError(Exception):
    """Raised when the file has no content or zero data rows."""


class MissingColumnsError(ValueError):
    """Raised when no sheet contains the mandatory columns."""


SUPPORTED_EXTENSIONS = (".xlsx", ".xlsm", ".csv")
REQUIRED_FIELDS = frozenset({"supplier_gstin", "invoice_number", "taxable_value"})
HEADER_SCAN_ROWS = 30
MAX_STORED_RAW_CELL = 500
MAX_XLSX_ZIP_ENTRIES = 2000
MAX_XLSX_COLUMNS = 500
_XML_ENTITY_PROBE_BYTES = 4096

AMOUNT_FIELDS = ("igst", "cgst", "sgst", "cess")


@dataclass
class ParseError:
    """Error encountered during row-level ingestion."""

    row_number: int
    field: str
    raw_value: Any
    message: str
    sheet: Optional[str] = None

    def as_dict(self) -> dict[str, Any]:
        raw = self.raw_value
        if raw is not None and not isinstance(raw, (str, int, float, bool)):
            raw = str(raw)
        return {
            "row_number": self.row_number,
            "field": self.field,
            "raw_value": raw,
            "message": self.message,
            "sheet": self.sheet,
        }


@dataclass
class ParseResult:
    """Ingestion output: valid records plus every row-level error."""

    records: list[dict[str, Any]]
    errors: list[ParseError]
    total_rows: int
    source_type: str
    sheets_used: list[str] = field(default_factory=list)
    skipped_rows: int = 0
    notices: list[str] = field(default_factory=list)
    # Taxpayer (recipient) GSTIN stated in a GSTR-2B portal export, when present.
    recipient_gstin: Optional[str] = None

    @property
    def rejected_row_count(self) -> int:
        return len({(e.sheet, e.row_number) for e in self.errors})


# ─── Column vocabularies ────────────────────────────────────────────────────────────────

_COMMON_COLUMNS: dict[str, str] = {
    # GSTIN
    "supplier_gstin": "supplier_gstin",
    "supplier gstin": "supplier_gstin",
    "gstin of supplier": "supplier_gstin",
    "gstin of the supplier": "supplier_gstin",
    "gstin/uin of supplier": "supplier_gstin",
    "gstin": "supplier_gstin",
    "gstin/uin": "supplier_gstin",
    "vendor_gstin": "supplier_gstin",
    "vendor gstin": "supplier_gstin",
    "party gstin": "supplier_gstin",
    "party gstin/uin": "supplier_gstin",
    "ctin": "supplier_gstin",
    # Supplier name
    "supplier_name": "supplier_name",
    "supplier name": "supplier_name",
    "trade/legal name of the supplier": "supplier_name",
    "trade/legal name": "supplier_name",
    "trade legal name": "supplier_name",
    "trade name": "supplier_name",
    "legal name": "supplier_name",
    "vendor_name": "supplier_name",
    "vendor name": "supplier_name",
    "party_name": "supplier_name",
    "party name": "supplier_name",
    "particulars": "supplier_name",
    "name": "supplier_name",
    # Document number (invoice / credit note / debit note)
    "invoice_number": "invoice_number",
    "invoice number": "invoice_number",
    "invoice_no": "invoice_number",
    "invoice no": "invoice_number",
    "invoice no.": "invoice_number",
    "inv_no": "invoice_number",
    "inv no": "invoice_number",
    "bill_number": "invoice_number",
    "bill number": "invoice_number",
    "bill_no": "invoice_number",
    "bill no": "invoice_number",
    "supplier invoice no": "invoice_number",
    "supplier invoice no.": "invoice_number",
    "document number": "invoice_number",
    "document no": "invoice_number",
    "note number": "invoice_number",
    "note no": "invoice_number",
    "credit/debit note no": "invoice_number",
    # Document date
    "invoice_date": "invoice_date",
    "invoice date": "invoice_date",
    "bill_date": "invoice_date",
    "bill date": "invoice_date",
    "document date": "invoice_date",
    "note date": "invoice_date",
    "date": "invoice_date",
    # Document type
    "document type": "document_type",
    "document_type": "document_type",
    "doc type": "document_type",
    "note type": "document_type",
    "voucher type": "document_type",
    # Taxable value
    "taxable_value": "taxable_value",
    "taxable value": "taxable_value",
    "taxable amount": "taxable_value",
    "taxable_amount": "taxable_value",
    "assessable value": "taxable_value",
    "base_amount": "taxable_value",
    "base amount": "taxable_value",
    # IGST
    "igst": "igst",
    "igst amount": "igst",
    "igst_amount": "igst",
    "integrated tax": "igst",
    "integrated_tax": "igst",
    # CGST
    "cgst": "cgst",
    "cgst amount": "cgst",
    "cgst_amount": "cgst",
    "central tax": "cgst",
    "central_tax": "cgst",
    # SGST / UTGST
    "sgst": "sgst",
    "sgst amount": "sgst",
    "sgst_amount": "sgst",
    "state tax": "sgst",
    "state_tax": "sgst",
    "state/ut tax": "sgst",
    "sgst/utgst": "sgst",
    "utgst": "sgst",
    "ut tax": "sgst",
    "ut_tax": "sgst",
    # Compensation cess
    "cess": "cess",
    "cess amount": "cess",
    "cess_amount": "cess",
    "compensation cess": "cess",
}

PR_COLUMN_MAP: dict[str, str] = dict(_COMMON_COLUMNS)

GSTR2B_COLUMN_MAP: dict[str, str] = {
    **_COMMON_COLUMNS,
    "invoice type": "invoice_type",
    "note supply type": "invoice_type",
    "place of supply": "place_of_supply",
    "place_of_supply": "place_of_supply",
    "pos": "place_of_supply",
    "reverse charge": "reverse_charge",
    "reverse_charge": "reverse_charge",
    "supply attract reverse charge": "reverse_charge",
    "rcm": "reverse_charge",
    "itc availability": "itc_availability",
    "itc available": "itc_availability",
}

# Portal sheets reconciled together, and portal sheets deliberately not read (yet).
GSTR2B_DATA_SHEETS = ("b2b", "b2b-cdnr", "b2b cdnr", "cdnr")
GSTR2B_UNSUPPORTED_SHEETS = ("b2ba", "b2b-cdnra", "b2b cdnra", "isd", "isda", "impg", "impgsez")


# ─── Header helpers ─────────────────────────────────────────────────────────────────────

_UNIT_SUFFIX = re.compile(r"\s*\((?:₹|rs\.?|inr|in ₹|in rs\.?)\)\s*|\s*(?:₹|\(rs\))\s*$", re.I)


def _clean_header(name: Any) -> str:
    """Normalise a header: lowercase, collapse whitespace, drop currency unit suffixes."""
    if name is None:
        return ""
    text = re.sub(r"\s+", " ", str(name).replace("\n", " ").strip().lower())
    text = _UNIT_SUFFIX.sub("", text).strip()
    text = text.rstrip(":").strip()
    return text


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _is_blank_row(values: Iterable[Any]) -> bool:
    return all(_cell_text(v) == "" for v in values)


@dataclass
class _Table:
    sheet: str
    header_row: int  # 1-based row number of the (lowest) header row
    mapping: dict[int, str]  # column index -> canonical field
    rows: list[tuple[int, list[Any]]]  # (1-based spreadsheet row number, cell values)


def _resolve_columns(row: list[Any], parent: Optional[list[Any]], column_map: dict[str, str]) -> dict[int, str]:
    mapping: dict[int, str] = {}
    seen: set[str] = set()
    total_cols = max(len(row), len(parent) if parent is not None else 0)
    for idx in range(total_cols):
        cell = row[idx] if idx < len(row) else None
        name = _clean_header(cell)
        canonical = column_map.get(name) if name else None
        if canonical is None and parent is not None and idx < len(parent):
            parent_name = _clean_header(parent[idx])
            if not name:
                canonical = column_map.get(parent_name)
            elif parent_name:
                canonical = column_map.get(f"{parent_name} {name}")
        if canonical and canonical not in seen:
            mapping[idx] = canonical
            seen.add(canonical)
    return mapping


def _detect_table(sheet: str, rows: list[list[Any]], column_map: dict[str, str]) -> Optional[_Table]:
    """Find the header row that maps the required fields; prefer the richest mapping."""
    best: Optional[tuple[int, int, dict[int, str]]] = None
    for i in range(min(HEADER_SCAN_ROWS, len(rows))):
        parent = rows[i - 1] if i > 0 else None
        mapping = _resolve_columns(rows[i], parent, column_map)
        if not REQUIRED_FIELDS.issubset(mapping.values()):
            continue
        score = len(mapping)
        if best is None or score > best[1]:
            best = (i, score, mapping)
    if best is None:
        return None
    header_idx, _, mapping = best
    data = [(header_idx + 2 + offset, row) for offset, row in enumerate(rows[header_idx + 1:])]
    return _Table(sheet=sheet, header_row=header_idx + 1, mapping=mapping, rows=data)


# ─── File loading ───────────────────────────────────────────────────────────────────────

def _check_size(file_bytes: bytes) -> None:
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(file_bytes) > max_bytes:
        raise FileTooLargeError(
            f"File size ({len(file_bytes)} bytes) exceeds configured limit of {settings.MAX_UPLOAD_SIZE_MB}MB"
        )
    if not file_bytes or not file_bytes.strip():
        raise EmptyFileError("Uploaded file is empty")


def _decode_text(file_bytes: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return file_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise UnsupportedFileFormatError("Unable to decode CSV file (expected UTF-8 text)")


def _read_csv(file_bytes: bytes) -> dict[str, list[list[Any]]]:
    text = _decode_text(file_bytes)
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows: list[list[Any]] = []
    for row in reader:
        rows.append(list(row))
        if len(rows) > settings.MAX_UPLOAD_ROWS:
            raise FileTooLargeError(f"File exceeds the {settings.MAX_UPLOAD_ROWS:,} row limit")
    return {"CSV": rows}


def _inspect_xlsx_zip(file_bytes: bytes) -> None:
    """Reject ZIP bombs, excessive entries, and DTD entity declarations before loading openpyxl."""
    max_uncompressed = settings.MAX_XLSX_UNCOMPRESSED_MB * 1024 * 1024
    try:
        zf = zipfile.ZipFile(io.BytesIO(file_bytes))
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        raise UnsupportedFileFormatError(f"File is not a valid .xlsx workbook: {exc}") from exc

    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_XLSX_ZIP_ENTRIES:
            raise FileTooLargeError(f"Workbook archive contains too many entries ({len(infos)})")

        total_uncompressed = 0
        total_compressed = 0
        for info in infos:
            if info.file_size < 0 or info.compress_size < 0:
                raise UnsupportedFileFormatError("Workbook archive contains invalid entry sizes")
            if info.file_size > max_uncompressed:
                raise FileTooLargeError(
                    f"Workbook XML entry exceeds {settings.MAX_XLSX_UNCOMPRESSED_MB} MB uncompressed limit"
                )
            total_uncompressed += info.file_size
            total_compressed += info.compress_size
            if total_uncompressed > max_uncompressed:
                raise FileTooLargeError(
                    f"Workbook uncompressed size exceeds {settings.MAX_XLSX_UNCOMPRESSED_MB} MB limit"
                )
            if total_uncompressed > 5 * 1024 * 1024:
                ratio = total_uncompressed / max(total_compressed, 1)
                if ratio > settings.MAX_XLSX_COMPRESSION_RATIO:
                    raise FileTooLargeError("Workbook archive compression ratio exceeds safe limits")

            if info.filename.lower().endswith((".xml", ".rels")) and info.file_size > 0:
                with zf.open(info, "r") as member:
                    head = member.read(_XML_ENTITY_PROBE_BYTES).upper()
                if b"<!ENTITY" in head or b"<!DOCTYPE" in head:
                    raise UnsupportedFileFormatError("Workbook XML contains disallowed DTD/entity declarations")


def _read_xlsx(file_bytes: bytes) -> dict[str, list[list[Any]]]:
    import openpyxl  # local import keeps module import cheap

    _inspect_xlsx_zip(file_bytes)
    try:
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
    except (zipfile.BadZipFile, KeyError, OSError, ValueError) as exc:
        raise UnsupportedFileFormatError(f"File is not a valid .xlsx workbook: {exc}") from exc
    try:
        sheets: dict[str, list[list[Any]]] = {}
        seen_rows = 0
        for ws in wb.worksheets:
            sheet_rows: list[list[Any]] = []
            for r in ws.iter_rows(values_only=True):
                seen_rows += 1
                if seen_rows > settings.MAX_UPLOAD_ROWS:
                    raise FileTooLargeError(f"Workbook exceeds the {settings.MAX_UPLOAD_ROWS:,} row limit")
                row_vals = list(r)
                # Strip formatted trailing blank cells (Excel can emit 16,384 empty columns per row).
                while row_vals and row_vals[-1] is None:
                    row_vals.pop()
                if len(row_vals) > MAX_XLSX_COLUMNS:
                    raise FileTooLargeError(f"Workbook row exceeds the {MAX_XLSX_COLUMNS} column limit")
                sheet_rows.append(row_vals)
            sheets[ws.title] = sheet_rows
        return sheets
    finally:
        wb.close()


def _load_sheets(file_bytes: bytes, filename: str) -> dict[str, list[list[Any]]]:
    _check_size(file_bytes)
    lower = (filename or "").lower()
    if lower.endswith(".csv"):
        return _read_csv(file_bytes)
    if lower.endswith((".xlsx", ".xlsm")):
        return _read_xlsx(file_bytes)
    if lower.endswith(".xls"):
        raise UnsupportedFileFormatError(
            "Legacy .xls workbooks are not supported. Open the file in Excel and save it as .xlsx."
        )
    raise UnsupportedFileFormatError(
        f"Unsupported file format for '{filename}'. Only .xlsx and .csv files are supported."
    )


_RECIPIENT_LABELS = frozenset({
    "gstin", "gstin of the taxpayer", "gstin of taxpayer", "taxpayer gstin", "recipient gstin",
    "gstin of the recipient", "your gstin",
})


def detect_recipient_gstin(sheets: dict[str, list[list[Any]]]) -> Optional[str]:
    """Find the taxpayer's own GSTIN in a GSTR-2B export ("GSTIN" label followed by a value).

    Only label/value pairs are considered, so data rows (which start with a supplier GSTIN)
    and the data header ("GSTIN of supplier") never match. Returns None when not stated.
    """
    for rows in sheets.values():
        for row in rows[:HEADER_SCAN_ROWS]:
            cells = list(row)
            for idx, cell in enumerate(cells):
                if _clean_header(cell) in _RECIPIENT_LABELS:
                    for value in cells[idx + 1:]:
                        text = _cell_text(value).upper().replace(" ", "")
                        if text:
                            if validate_gstin(text):
                                return text
                            break
    return None


def _sheet_key(name: str) -> str:
    return re.sub(r"\s+", " ", name.strip().lower())


def _select_tables(
    sheets: dict[str, list[list[Any]]],
    column_map: dict[str, str],
    source_label: str,
    portal_aware: bool,
) -> tuple[list[_Table], list[str]]:
    notices: list[str] = []
    if not any(rows for rows in sheets.values()):
        raise EmptyFileError("File contains no data rows")

    if portal_aware:
        portal = [name for name in sheets if _sheet_key(name) in GSTR2B_DATA_SHEETS]
        if portal:
            tables = []
            for name in portal:
                table = _detect_table(name, sheets[name], column_map)
                if table is None:
                    notices.append(f"Sheet '{name}' was skipped: required columns not found")
                else:
                    tables.append(table)
            skipped = [n for n in sheets if _sheet_key(n) in GSTR2B_UNSUPPORTED_SHEETS and sheets[n]]
            if skipped:
                notices.append(
                    "Not reconciled (review manually): " + ", ".join(skipped)
                    + " — amendment, ISD and import sheets are outside Level-1 matching"
                )
            if tables:
                return tables, notices

    for name, rows in sheets.items():
        table = _detect_table(name, rows, column_map)
        if table is not None:
            if len(sheets) > 1:
                notices.append(f"Read sheet '{name}'")
            return [table], notices

    first_rows = next((rows for rows in sheets.values() if rows), [])
    found = [h for h in (_cell_text(c) for c in (first_rows[0] if first_rows else [])) if h]
    raise MissingColumnsError(
        f"{source_label} file missing required columns: invoice_number, supplier_gstin, taxable_value "
        f"(GSTIN of supplier, Invoice number, Taxable value). Found headers: {found}"
    )


# ─── Row parsing ────────────────────────────────────────────────────────────────────────

def _raw_snapshot(table: _Table, values: list[Any]) -> dict[str, Optional[str]]:
    snapshot: dict[str, Optional[str]] = {}
    for idx, canonical in table.mapping.items():
        value = values[idx] if idx < len(values) else None
        if isinstance(value, (datetime, date)):
            text: Optional[str] = value.isoformat()
        else:
            text = None if value is None else str(value)[:MAX_STORED_RAW_CELL]
        snapshot[canonical] = text
    return snapshot


def _parse_rows(table: _Table, gstr2b: bool) -> tuple[list[dict[str, Any]], list[ParseError], int, int]:
    records: list[dict[str, Any]] = []
    errors: list[ParseError] = []
    total = 0
    skipped = 0

    for row_number, values in table.rows:
        if _is_blank_row(values):
            continue
        cell = {canonical: (values[idx] if idx < len(values) else None) for idx, canonical in table.mapping.items()}

        raw_gstin = cell.get("supplier_gstin")
        raw_inv = cell.get("invoice_number")
        if _cell_text(raw_gstin) == "" and _cell_text(raw_inv) == "":
            # Sub-total / grand-total / notes row underneath the data.
            skipped += 1
            continue

        total += 1
        row_errors: list[ParseError] = []

        def fail(
            field_name: str, raw: Any, message: str, _errors: list[ParseError] = row_errors, _row: int = row_number
        ) -> None:
            _errors.append(ParseError(_row, field_name, raw, message, table.sheet))

        gstin = _cell_text(raw_gstin).upper().replace(" ", "")
        if not validate_gstin(gstin):
            fail("supplier_gstin", raw_gstin, f"Invalid GSTIN format: '{_cell_text(raw_gstin)}'")

        try:
            inv_normalized = normalize_invoice_number(raw_inv)
        except ValueError as exc:
            fail("invoice_number", raw_inv, str(exc))
            inv_normalized = ""
        if len(_cell_text(raw_inv)) > 100:
            fail("invoice_number", raw_inv, "Invoice number longer than 100 characters")

        raw_taxable = cell.get("taxable_value")
        try:
            taxable = to_decimal(raw_taxable, "taxable_value")
        except ValueError as exc:
            fail("taxable_value", raw_taxable, str(exc))
            taxable = Decimal("0.00")

        amounts: dict[str, Decimal] = {}
        for name in AMOUNT_FIELDS:
            try:
                amounts[name] = to_optional_decimal(cell.get(name), name)
            except ValueError as exc:
                fail(name, cell.get(name), str(exc))
                amounts[name] = Decimal("0.00")

        # Dates are informational for Level-1 matching: an unreadable date is kept as None
        # (and surfaced by the validator) rather than rejecting an otherwise valid row.
        inv_date = parse_date(cell.get("invoice_date"))

        if row_errors:
            errors.extend(row_errors)
            continue

        doc_type = _cell_text(cell.get("document_type")) or None
        record: dict[str, Any] = {
            "row_number": row_number,
            "supplier_gstin": gstin,
            "supplier_name": (_cell_text(cell.get("supplier_name")) or None),
            "invoice_number": _cell_text(raw_inv),
            "invoice_number_normalized": inv_normalized,
            "invoice_date": inv_date,
            "document_type": doc_type[:50] if doc_type else None,
            "taxable_value": taxable,
            **amounts,
            "total_tax": amounts["igst"] + amounts["cgst"] + amounts["sgst"] + amounts["cess"],
            "raw_data": _raw_snapshot(table, values),
        }
        if record["supplier_name"]:
            record["supplier_name"] = record["supplier_name"][:255]

        if gstr2b:
            rc = _cell_text(cell.get("reverse_charge")).upper()
            pos = _cell_text(cell.get("place_of_supply")) or None
            itc = _cell_text(cell.get("itc_availability")) or None
            if record["document_type"] is None:
                invoice_type = _cell_text(cell.get("invoice_type"))
                record["document_type"] = invoice_type[:50] if invoice_type else None
            record.update({
                "source_sheet": table.sheet[:100],
                "reverse_charge": rc in {"Y", "YES", "TRUE", "1"},
                "place_of_supply": pos[:100] if pos else None,
                "itc_availability": itc[:20] if itc else None,
            })
        records.append(record)

    return records, errors, total, skipped


def _parse_file(file_bytes: bytes, filename: str, *, gstr2b: bool) -> ParseResult:
    source_label = "GSTR-2B" if gstr2b else "Purchase Register"
    sheets = _load_sheets(file_bytes, filename)
    recipient_gstin = detect_recipient_gstin(sheets) if gstr2b else None
    column_map = GSTR2B_COLUMN_MAP if gstr2b else PR_COLUMN_MAP
    tables, notices = _select_tables(sheets, column_map, source_label, portal_aware=gstr2b)
    # Release raw sheet arrays before row normalization to keep peak upload memory bounded.
    sheets.clear()

    records: list[dict[str, Any]] = []
    errors: list[ParseError] = []
    total = skipped = 0
    for table in tables:
        t_records, t_errors, t_total, t_skipped = _parse_rows(table, gstr2b)
        table.rows.clear()
        records.extend(t_records)
        errors.extend(t_errors)
        total += t_total
        skipped += t_skipped

    if total == 0:
        raise EmptyFileError(f"File '{filename}' contains no data rows")

    return ParseResult(
        recipient_gstin=recipient_gstin,
        records=records,
        errors=errors,
        total_rows=total,
        source_type="GSTR2B" if gstr2b else "PR",
        sheets_used=[t.sheet for t in tables],
        skipped_rows=skipped,
        notices=notices,
    )


def parse_pr_file(file_bytes: bytes, filename: str) -> ParseResult:
    """Parse a Purchase Register (books) export.

    Required columns: supplier GSTIN, invoice number, taxable value.
    Optional: supplier name, invoice date, document/voucher type, IGST, CGST, SGST/UTGST, CESS.
    """
    return _parse_file(file_bytes, filename, gstr2b=False)


def parse_gstr2b_file(file_bytes: bytes, filename: str) -> ParseResult:
    """Parse a GSTR-2B statement: the GST portal Excel export (``B2B`` + ``B2B-CDNR`` sheets
    with multi-row headers) or a flat .xlsx/.csv with equivalent column names."""
    return _parse_file(file_bytes, filename, gstr2b=True)
