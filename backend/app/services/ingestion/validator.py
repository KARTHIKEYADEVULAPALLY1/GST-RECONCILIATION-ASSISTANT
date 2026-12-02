"""Cross-record validation and sanity checks for parsed PR and GSTR-2B records.

These checks are non-blocking: they produce warnings/errors for the reviewer to look at
before running the matching engine; they never drop or modify records.
"""

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

from app.services.ingestion.normalizer import gstin_checksum_valid, validate_gstin
from app.services.matching.classifier import classify_document_type

ROUNDING_TOLERANCE = Decimal("0.02")
ZERO = Decimal("0.00")


@dataclass
class ValidationWarning:
    """Warning or non-fatal validation discrepancy identified across records."""

    row_number: int
    field: str
    message: str
    severity: Literal["warning", "error"]

    def as_dict(self) -> dict[str, Any]:
        return {
            "row_number": self.row_number,
            "field": self.field,
            "message": self.message,
            "severity": self.severity,
        }


def _validate(records: list[dict[str, Any]], source_label: str) -> list[ValidationWarning]:
    warnings: list[ValidationWarning] = []

    def key_of(r: dict[str, Any]) -> tuple[str, str, str]:
        doc_class = classify_document_type(
            r["invoice_number_normalized"], r.get("document_type"), r.get("taxable_value")
        )
        return (r["supplier_gstin"], doc_class, r["invoice_number_normalized"])

    counts = Counter(key_of(r) for r in records)

    for idx, r in enumerate(records, start=1):
        row_num = r.get("row_number") or idx

        def add(
            field: str, message: str, severity: Literal["warning", "error"] = "warning", _row: int = row_num
        ) -> None:
            warnings.append(ValidationWarning(_row, field, message, severity))

        occurrences = counts[key_of(r)]
        if occurrences > 1:
            add(
                "invoice_number",
                f"Duplicate document '{r['invoice_number']}' in {source_label} for supplier GSTIN "
                f"{r['supplier_gstin']} (occurs {occurrences} times)",
            )

        igst = r.get("igst") or ZERO
        cgst = r.get("cgst") or ZERO
        sgst = r.get("sgst") or ZERO
        cess = r.get("cess") or ZERO
        total_tax = r.get("total_tax") or ZERO

        if (cgst != ZERO or sgst != ZERO) and cgst != sgst:
            add("tax_breakup", f"CGST (₹{cgst}) differs from SGST/UTGST (₹{sgst})")

        if igst != ZERO and (cgst != ZERO or sgst != ZERO):
            add("tax_breakup", "Both IGST and CGST/SGST charged on the same document")

        expected_total = igst + cgst + sgst + cess
        if abs(total_tax - expected_total) > ROUNDING_TOLERANCE:
            add(
                "total_tax",
                f"Total tax ₹{total_tax} does not match sum of tax heads ₹{expected_total}",
                "error",
            )

        gstin = r.get("supplier_gstin", "")
        if not validate_gstin(gstin):
            add("supplier_gstin", f"Supplier GSTIN '{gstin}' is invalid", "error")
        elif not gstin_checksum_valid(gstin):
            add(
                "supplier_gstin",
                f"Supplier GSTIN '{gstin}' fails the GSTIN check digit — possible typo; verify with the supplier",
            )

        if "invoice_date" in r and r.get("invoice_date") is None:
            add("invoice_date", "Invoice date missing or not recognised")

        itc = (r.get("itc_availability") or "").strip().lower()
        if itc in {"no", "n"}:
            add("itc_availability", "GSTR-2B marks ITC as not available for this document")

    return warnings


def validate_pr_records(records: list[dict[str, Any]]) -> list[ValidationWarning]:
    """Cross-record and financial sanity validation for the Purchase Register dataset."""
    return _validate(records, "Purchase Register")


def validate_gstr2b_records(records: list[dict[str, Any]]) -> list[ValidationWarning]:
    """Cross-record and financial sanity validation for the GSTR-2B dataset."""
    return _validate(records, "GSTR-2B")
