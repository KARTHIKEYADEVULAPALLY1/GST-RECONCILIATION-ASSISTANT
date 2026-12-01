"""Reconciliation matching engine for Level-1 automated invoice matching."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from app.models.reconciliation import MatchStatus
from app.services.matching.decimal_utils import (
    amounts_equal,
    amounts_within_tolerance,
    compute_diff,
)


@dataclass
class MatchInput:
    """Normalized record for matching. All monetary amounts are Decimal."""

    id: str  # DB UUID as string
    supplier_gstin: str
    invoice_number_normalized: str
    taxable_value: Decimal
    total_tax: Decimal
    document_type: Optional[str] = None
    reverse_charge: bool = False


@dataclass
class MatchOutput:
    """Result of matching comparison between PR and GSTR-2B records."""

    pr_record_id: Optional[str]
    gstr2b_record_id: Optional[str]
    match_status: MatchStatus
    taxable_diff: Optional[Decimal]
    tax_diff: Optional[Decimal]
    mismatch_reason: Optional[str]


class ReconciliationEngine:
    """Deterministic Level-1 GST reconciliation engine."""

    def __init__(self, tolerance: Decimal = Decimal('0.00')):
        """Initialize engine with rupee tolerance threshold."""
        self.tolerance = tolerance

    def run(
        self,
        pr_records: list[MatchInput],
        gstr2b_records: list[MatchInput],
    ) -> list[MatchOutput]:
        """Execute reconciliation matching between PR and GSTR-2B datasets.

        Steps:
        1. Detect duplicates within each dataset by (supplier_gstin, normalized_invoice_no).
        2. Build GSTR-2B lookup index.
        3. Match PR records against GSTR-2B.
        4. Collect unmatched GSTR-2B records.
        5. Return comprehensive list of MatchOutput.
        """
        results: list[MatchOutput] = []
        matched_gstr2b_ids: set[str] = set()

        # Step 1: Count occurrences to identify duplicates within each dataset
        pr_key_counter = Counter(
            (r.supplier_gstin, r.invoice_number_normalized) for r in pr_records
        )
        gstr2b_key_counter = Counter(
            (r.supplier_gstin, r.invoice_number_normalized) for r in gstr2b_records
        )

        # Step 2: Build GSTR-2B index keyed by (gstin, normalized_invoice_no)
        gstr2b_index: dict[tuple[str, str], list[MatchInput]] = defaultdict(list)
        for record in gstr2b_records:
            key = (record.supplier_gstin, record.invoice_number_normalized)
            gstr2b_index[key].append(record)

        # Step 3: Match PR records
        for pr_rec in pr_records:
            key = (pr_rec.supplier_gstin, pr_rec.invoice_number_normalized)

            # Handle duplicates on PR side
            if pr_key_counter[key] > 1:
                results.append(
                    MatchOutput(
                        pr_record_id=pr_rec.id,
                        gstr2b_record_id=None,
                        match_status=MatchStatus.DUPLICATE_IN_PR,
                        taxable_diff=None,
                        tax_diff=None,
                        mismatch_reason=f"Duplicate invoice in PR: {pr_rec.invoice_number_normalized}",
                    )
                )
                continue

            candidates = gstr2b_index.get(key, [])

            if not candidates:
                results.append(
                    MatchOutput(
                        pr_record_id=pr_rec.id,
                        gstr2b_record_id=None,
                        match_status=MatchStatus.PR_ONLY,
                        taxable_diff=None,
                        tax_diff=None,
                        mismatch_reason="Invoice present in Purchase Register but not found in GSTR-2B",
                    )
                )
                continue

            # Handle duplicates on GSTR-2B side
            if gstr2b_key_counter[key] > 1:
                # Pair the first candidate with this PR record; mark subsequent candidates as duplicates
                gstr2b_rec = candidates[0]
                for dup in candidates[1:]:
                    if dup.id not in matched_gstr2b_ids:
                        results.append(
                            MatchOutput(
                                pr_record_id=None,
                                gstr2b_record_id=dup.id,
                                match_status=MatchStatus.DUPLICATE_IN_GSTR2B,
                                taxable_diff=None,
                                tax_diff=None,
                                mismatch_reason=f"Duplicate invoice in GSTR-2B: {dup.invoice_number_normalized}",
                            )
                        )
                        matched_gstr2b_ids.add(dup.id)
            else:
                gstr2b_rec = candidates[0]

            # Compare monetary amounts with Decimal arithmetic
            taxable_diff = compute_diff(pr_rec.taxable_value, gstr2b_rec.taxable_value)
            tax_diff = compute_diff(pr_rec.total_tax, gstr2b_rec.total_tax)

            if amounts_equal(pr_rec.taxable_value, gstr2b_rec.taxable_value) and amounts_equal(pr_rec.total_tax, gstr2b_rec.total_tax):
                status = MatchStatus.MATCHED
                reason = None
            elif (
                self.tolerance > Decimal('0.00')
                and amounts_within_tolerance(pr_rec.taxable_value, gstr2b_rec.taxable_value, self.tolerance)
                and amounts_within_tolerance(pr_rec.total_tax, gstr2b_rec.total_tax, self.tolerance)
            ):
                status = MatchStatus.MATCHED_WITH_TOLERANCE
                reason = (
                    f"Matched within tolerance of \u20b9{self.tolerance}. "
                    f"Taxable diff: \u20b9{taxable_diff}, Tax diff: \u20b9{tax_diff}"
                )
            else:
                status = MatchStatus.AMOUNT_MISMATCH
                parts = []
                if taxable_diff != Decimal('0.00'):
                    parts.append(
                        f"Taxable value difference: \u20b9{taxable_diff} "
                        f"(PR: \u20b9{pr_rec.taxable_value}, GSTR-2B: \u20b9{gstr2b_rec.taxable_value})"
                    )
                if tax_diff != Decimal('0.00'):
                    parts.append(
                        f"Tax difference: \u20b9{tax_diff} "
                        f"(PR: \u20b9{pr_rec.total_tax}, GSTR-2B: \u20b9{gstr2b_rec.total_tax})"
                    )
                reason = "; ".join(parts) if parts else "Amount mismatch"

            matched_gstr2b_ids.add(gstr2b_rec.id)
            results.append(
                MatchOutput(
                    pr_record_id=pr_rec.id,
                    gstr2b_record_id=gstr2b_rec.id,
                    match_status=status,
                    taxable_diff=taxable_diff if status != MatchStatus.MATCHED else None,
                    tax_diff=tax_diff if status != MatchStatus.MATCHED else None,
                    mismatch_reason=reason,
                )
            )

        # Step 4: Unmatched GSTR-2B records
        seen_unmatched_gstr2b_keys: set[tuple[str, str]] = set()
        for gstr2b_rec in gstr2b_records:
            if gstr2b_rec.id not in matched_gstr2b_ids:
                key = (gstr2b_rec.supplier_gstin, gstr2b_rec.invoice_number_normalized)
                if gstr2b_key_counter[key] > 1 and key in seen_unmatched_gstr2b_keys:
                    results.append(
                        MatchOutput(
                            pr_record_id=None,
                            gstr2b_record_id=gstr2b_rec.id,
                            match_status=MatchStatus.DUPLICATE_IN_GSTR2B,
                            taxable_diff=None,
                            tax_diff=None,
                            mismatch_reason=f"Duplicate invoice in GSTR-2B: {gstr2b_rec.invoice_number_normalized}",
                        )
                    )
                else:
                    seen_unmatched_gstr2b_keys.add(key)
                    results.append(
                        MatchOutput(
                            pr_record_id=None,
                            gstr2b_record_id=gstr2b_rec.id,
                            match_status=MatchStatus.GSTR2B_ONLY,
                            taxable_diff=None,
                            tax_diff=None,
                            mismatch_reason="Invoice present in GSTR-2B but not found in Purchase Register",
                        )
                    )
                matched_gstr2b_ids.add(gstr2b_rec.id)

        return results
