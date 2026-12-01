"""Cross-record validation and sanity checks for parsed PR and GSTR-2B records."""

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

from app.services.ingestion.normalizer import validate_gstin

ROUNDING_TOLERANCE = Decimal('0.02')


@dataclass
class ValidationWarning:
    """Warning or non-fatal validation discrepancy identified across records."""

    row_number: int
    field: str
    message: str
    severity: Literal["warning", "error"]


def validate_pr_records(records: list[dict[str, Any]]) -> list[ValidationWarning]:
    """Cross-record and financial sanity validation for Purchase Register dataset."""
    warnings: list[ValidationWarning] = []

    # 1. Flag duplicate invoice numbers within the same GSTIN
    keys = [(r["supplier_gstin"], r["invoice_number_normalized"]) for r in records]
    counts = Counter(keys)

    for r in records:
        row_num = r.get("row_number", 0)
        key = (r["supplier_gstin"], r["invoice_number_normalized"])

        if counts[key] > 1:
            warnings.append(
                ValidationWarning(
                    row_number=row_num,
                    field="invoice_number",
                    message=(
                        f"Duplicate invoice '{r['invoice_number']}' for supplier GSTIN {r['supplier_gstin']} "
                        f"(occurs {counts[key]} times)"
                    ),
                    severity="warning",
                )
            )

        # 2. Warn if CGST != SGST when intrastate supply is present
        cgst = r.get("cgst", Decimal("0.00"))
        sgst = r.get("sgst", Decimal("0.00"))
        if cgst != Decimal("0.00") or sgst != Decimal("0.00"):
            if cgst != sgst:
                warnings.append(
                    ValidationWarning(
                        row_number=row_num,
                        field="tax_breakup",
                        message=f"CGST (\u20b9{cgst}) differs from SGST (\u20b9{sgst})",
                        severity="warning",
                    )
                )

        # 3. Check total_tax calculation
        igst = r.get("igst", Decimal("0.00"))
        total_tax = r.get("total_tax", Decimal("0.00"))
        expected_total = igst + cgst + sgst
        if abs(total_tax - expected_total) > ROUNDING_TOLERANCE:
            warnings.append(
                ValidationWarning(
                    row_number=row_num,
                    field="total_tax",
                    message=f"Total tax \u20b9{total_tax} does not match sum of taxes \u20b9{expected_total}",
                    severity="error",
                )
            )

        # 4. GSTIN format check
        gstin = r.get("supplier_gstin", "")
        if not validate_gstin(gstin):
            warnings.append(
                ValidationWarning(
                    row_number=row_num,
                    field="supplier_gstin",
                    message=f"Supplier GSTIN '{gstin}' is invalid",
                    severity="error",
                )
            )

    return warnings


def validate_gstr2b_records(records: list[dict[str, Any]]) -> list[ValidationWarning]:
    """Cross-record and financial sanity validation for GSTR-2B dataset."""
    warnings: list[ValidationWarning] = []

    keys = [(r["supplier_gstin"], r["invoice_number_normalized"]) for r in records]
    counts = Counter(keys)

    for idx, r in enumerate(records, start=1):
        row_num = r.get("row_number", idx)
        key = (r["supplier_gstin"], r["invoice_number_normalized"])

        if counts[key] > 1:
            warnings.append(
                ValidationWarning(
                    row_number=row_num,
                    field="invoice_number",
                    message=(
                        f"Duplicate invoice '{r['invoice_number']}' in GSTR-2B for supplier GSTIN "
                        f"{r['supplier_gstin']} (occurs {counts[key]} times)"
                    ),
                    severity="warning",
                )
            )

        cgst = r.get("cgst", Decimal("0.00"))
        sgst = r.get("sgst", Decimal("0.00"))
        if cgst != Decimal("0.00") or sgst != Decimal("0.00"):
            if cgst != sgst:
                warnings.append(
                    ValidationWarning(
                        row_number=row_num,
                        field="tax_breakup",
                        message=f"CGST (\u20b9{cgst}) differs from SGST (\u20b9{sgst})",
                        severity="warning",
                    )
                )

        igst = r.get("igst", Decimal("0.00"))
        total_tax = r.get("total_tax", Decimal("0.00"))
        expected_total = igst + cgst + sgst
        if abs(total_tax - expected_total) > ROUNDING_TOLERANCE:
            warnings.append(
                ValidationWarning(
                    row_number=row_num,
                    field="total_tax",
                    message=f"Total tax \u20b9{total_tax} does not match sum of taxes \u20b9{expected_total}",
                    severity="error",
                )
            )

        gstin = r.get("supplier_gstin", "")
        if not validate_gstin(gstin):
            warnings.append(
                ValidationWarning(
                    row_number=row_num,
                    field="supplier_gstin",
                    message=f"Supplier GSTIN '{gstin}' is invalid",
                    severity="error",
                )
            )

    return warnings
