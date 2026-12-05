"""Reconciliation matching engine for deterministic Level-1 invoice matching.

Matching key: ``(supplier GSTIN, document class, normalised document number)`` where the
document class separates invoices from credit and debit notes (a supplier's credit note
"45" must not collide with its invoice "45").

For every key the engine compares, using ``decimal.Decimal`` only:

* taxable value and total tax (IGST + CGST + SGST + CESS) — exact, or within the
  reviewer-chosen rupee tolerance;
* the tax-head split — the same total charged as IGST in one source and CGST+SGST in the
  other is reported as a mismatch (usually a place-of-supply error);
* invoice dates — differences are noted in the reason but do not change the status.

Credit notes are compared on absolute amounts because books often record them as negative
values while GSTR-2B reports them as positive amounts.

A second pass pairs left-over records whose GSTIN and document number agree but whose
document class differs (e.g. the PR has no document-type column), noting the difference.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Optional

from app.models.reconciliation import MatchStatus
from app.services.matching.classifier import DocumentClass, classify_document_type
from app.services.matching.decimal_utils import (
    amounts_equal,
    amounts_within_tolerance,
    compute_diff,
)

ZERO = Decimal("0.00")
RUPEE = "₹"


@dataclass
class MatchInput:
    """Normalised record for matching. All monetary amounts are Decimal."""

    id: str  # DB UUID as string
    supplier_gstin: str
    invoice_number_normalized: str
    taxable_value: Decimal
    total_tax: Decimal
    document_type: Optional[str] = None
    reverse_charge: bool = False
    igst: Optional[Decimal] = None
    cgst: Optional[Decimal] = None
    sgst: Optional[Decimal] = None
    cess: Optional[Decimal] = None
    invoice_date: Optional[date] = None
    doc_class: DocumentClass = field(init=False)

    def __post_init__(self) -> None:
        self.doc_class = classify_document_type(
            self.invoice_number_normalized, self.document_type, self.taxable_value
        )

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.supplier_gstin, self.doc_class, self.invoice_number_normalized)

    @property
    def loose_key(self) -> tuple[str, str]:
        return (self.supplier_gstin, self.invoice_number_normalized)

    @property
    def has_tax_heads(self) -> bool:
        return self.igst is not None and self.cgst is not None and self.sgst is not None


@dataclass
class MatchOutput:
    """Result of matching comparison between PR and GSTR-2B records."""

    pr_record_id: Optional[str]
    gstr2b_record_id: Optional[str]
    match_status: MatchStatus
    taxable_diff: Optional[Decimal]
    tax_diff: Optional[Decimal]
    mismatch_reason: Optional[str]


def _label(doc_class: str) -> str:
    return doc_class.replace("_", " ")


class ReconciliationEngine:
    """Deterministic Level-1 GST reconciliation engine."""

    def __init__(self, tolerance: Decimal = Decimal("0.00")):
        """Initialise the engine with a rupee tolerance threshold (>= 0)."""
        if tolerance < 0:
            raise ValueError("tolerance must not be negative")
        self.tolerance = tolerance

    # ── comparison ────────────────────────────────────────────────────────────────

    def _within(self, a: Decimal, b: Decimal) -> bool:
        return amounts_equal(a, b) or (
            self.tolerance > ZERO and amounts_within_tolerance(a, b, self.tolerance)
        )

    def _compare(self, pr: MatchInput, g: MatchInput, note: Optional[str] = None) -> MatchOutput:
        credit_note = "credit_note" in (pr.doc_class, g.doc_class)

        def norm(value: Optional[Decimal]) -> Decimal:
            value = value if value is not None else ZERO
            return abs(value) if credit_note else value

        pr_taxable, g_taxable = norm(pr.taxable_value), norm(g.taxable_value)
        pr_tax, g_tax = norm(pr.total_tax), norm(g.total_tax)
        taxable_diff = compute_diff(pr_taxable, g_taxable)
        tax_diff = compute_diff(pr_tax, g_tax)

        notes: list[str] = []
        if amounts_equal(pr_taxable, g_taxable) and amounts_equal(pr_tax, g_tax):
            status = MatchStatus.MATCHED
        elif self._within(pr_taxable, g_taxable) and self._within(pr_tax, g_tax):
            status = MatchStatus.MATCHED_WITH_TOLERANCE
            notes.append(
                f"Matched within tolerance of {RUPEE}{self.tolerance}. "
                f"Taxable diff: {RUPEE}{taxable_diff}, Tax diff: {RUPEE}{tax_diff}"
            )
        else:
            status = MatchStatus.AMOUNT_MISMATCH
            if taxable_diff != ZERO:
                notes.append(
                    f"Taxable value difference: {RUPEE}{taxable_diff} "
                    f"(PR: {RUPEE}{pr_taxable}, GSTR-2B: {RUPEE}{g_taxable})"
                )
            if tax_diff != ZERO:
                notes.append(
                    f"Tax difference: {RUPEE}{tax_diff} (PR: {RUPEE}{pr_tax}, GSTR-2B: {RUPEE}{g_tax})"
                )

        # Tax-head check: catch IGST vs CGST+SGST or CGST vs SGST swaps and cess discrepancies.
        if pr.has_tax_heads and g.has_tax_heads:
            pr_igst, g_igst = norm(pr.igst), norm(g.igst)
            pr_cgst, g_cgst = norm(pr.cgst), norm(g.cgst)
            pr_sgst, g_sgst = norm(pr.sgst), norm(g.sgst)
            pr_local = pr_cgst + pr_sgst
            g_local = g_cgst + g_sgst
            if not (self._within(pr_igst, g_igst) and self._within(pr_local, g_local)):
                status = MatchStatus.AMOUNT_MISMATCH
                notes.append(
                    f"Tax head mismatch: PR IGST {RUPEE}{pr_igst} / CGST+SGST {RUPEE}{pr_local} vs "
                    f"GSTR-2B IGST {RUPEE}{g_igst} / CGST+SGST {RUPEE}{g_local} (check place of supply)"
                )
            elif not (self._within(pr_cgst, g_cgst) and self._within(pr_sgst, g_sgst)):
                status = MatchStatus.AMOUNT_MISMATCH
                notes.append(
                    f"CGST/SGST split mismatch: PR CGST {RUPEE}{pr_cgst} / SGST {RUPEE}{pr_sgst} vs "
                    f"GSTR-2B CGST {RUPEE}{g_cgst} / SGST {RUPEE}{g_sgst}"
                )
            if not self._within(norm(pr.cess), norm(g.cess)):
                status = MatchStatus.AMOUNT_MISMATCH
                notes.append(f"Cess difference: PR {RUPEE}{norm(pr.cess)} vs GSTR-2B {RUPEE}{norm(g.cess)}")

        if pr.invoice_date and g.invoice_date and pr.invoice_date != g.invoice_date:
            notes.append(
                f"Invoice date differs (PR: {pr.invoice_date:%d/%m/%Y}, GSTR-2B: {g.invoice_date:%d/%m/%Y})"
            )
        if note:
            notes.append(note)

        if status == MatchStatus.AMOUNT_MISMATCH and not notes:
            notes.append("Amount mismatch")

        exact = status == MatchStatus.MATCHED
        return MatchOutput(
            pr_record_id=pr.id,
            gstr2b_record_id=g.id,
            match_status=status,
            taxable_diff=None if exact else taxable_diff,
            tax_diff=None if exact else tax_diff,
            mismatch_reason="; ".join(notes) if notes else None,
        )

    # ── main entry point ──────────────────────────────────────────────────────────

    def run(self, pr_records: list[MatchInput], gstr2b_records: list[MatchInput]) -> list[MatchOutput]:
        """Execute reconciliation matching between PR and GSTR-2B datasets.

        Every input record appears in exactly one output row.
        """
        results: list[MatchOutput] = []
        consumed_gstr2b: set[str] = set()

        pr_key_counter = Counter(r.key for r in pr_records)
        gstr2b_key_counter = Counter(r.key for r in gstr2b_records)

        gstr2b_index: dict[tuple[str, str, str], list[MatchInput]] = defaultdict(list)
        for record in gstr2b_records:
            gstr2b_index[record.key].append(record)

        unmatched_pr: list[MatchInput] = []

        # Pass 1: exact key matching.
        for pr_rec in pr_records:
            if pr_key_counter[pr_rec.key] > 1:
                results.append(MatchOutput(
                    pr_rec.id, None, MatchStatus.DUPLICATE_IN_PR, None, None,
                    f"Duplicate {_label(pr_rec.doc_class)} in PR: {pr_rec.invoice_number_normalized}",
                ))
                continue

            candidates = [c for c in gstr2b_index.get(pr_rec.key, []) if c.id not in consumed_gstr2b]
            if not candidates:
                unmatched_pr.append(pr_rec)
                continue

            gstr2b_rec = candidates[0]
            if gstr2b_key_counter[pr_rec.key] > 1:
                for dup in candidates[1:]:
                    results.append(MatchOutput(
                        None, dup.id, MatchStatus.DUPLICATE_IN_GSTR2B, None, None,
                        f"Duplicate {_label(dup.doc_class)} in GSTR-2B: {dup.invoice_number_normalized}",
                    ))
                    consumed_gstr2b.add(dup.id)

            consumed_gstr2b.add(gstr2b_rec.id)
            results.append(self._compare(pr_rec, gstr2b_rec))

        # Pass 2: same GSTIN + number, different document class (unique on both sides only).
        leftover_gstr2b = [g for g in gstr2b_records if g.id not in consumed_gstr2b]
        loose_gstr2b: dict[tuple[str, str], list[MatchInput]] = defaultdict(list)
        for g in leftover_gstr2b:
            if gstr2b_key_counter[g.key] == 1:
                loose_gstr2b[g.loose_key].append(g)
        loose_pr_counts = Counter(p.loose_key for p in unmatched_pr)

        for pr_rec in unmatched_pr:
            candidates = loose_gstr2b.get(pr_rec.loose_key, [])
            if len(candidates) == 1 and loose_pr_counts[pr_rec.loose_key] == 1:
                g = candidates[0]
                consumed_gstr2b.add(g.id)
                results.append(self._compare(
                    pr_rec, g,
                    note=(
                        f"Document type differs (PR: {_label(pr_rec.doc_class)}, "
                        f"GSTR-2B: {_label(g.doc_class)})"
                    ),
                ))
            else:
                results.append(MatchOutput(
                    pr_rec.id, None, MatchStatus.PR_ONLY, None, None,
                    "Invoice present in Purchase Register but not found in GSTR-2B",
                ))

        # Pass 3: remaining GSTR-2B records.
        seen_keys: set[tuple[str, str, str]] = set()
        for g in gstr2b_records:
            if g.id in consumed_gstr2b:
                continue
            if gstr2b_key_counter[g.key] > 1 and g.key in seen_keys:
                results.append(MatchOutput(
                    None, g.id, MatchStatus.DUPLICATE_IN_GSTR2B, None, None,
                    f"Duplicate {_label(g.doc_class)} in GSTR-2B: {g.invoice_number_normalized}",
                ))
            else:
                seen_keys.add(g.key)
                results.append(MatchOutput(
                    None, g.id, MatchStatus.GSTR2B_ONLY, None, None,
                    "Invoice present in GSTR-2B but not found in Purchase Register",
                ))
            consumed_gstr2b.add(g.id)

        return results
