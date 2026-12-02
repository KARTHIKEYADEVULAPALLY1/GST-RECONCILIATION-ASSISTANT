"""Suggested matches for records the exact (Level-1) engine left unpaired.

The engine only pairs documents whose normalised numbers are identical. In practice the
same invoice is often written differently in the books and in GSTR-2B:

* ``INV/001/24-25`` in the books vs ``1`` on the portal (prefix, financial-year tag,
  leading zeros);
* ``A-1023`` vs ``A-1032`` (a typing error);
* a number missing altogether but the same supplier, amount and date.

This module proposes pairs between PR-only and GSTR-2B-only records of the *same supplier
GSTIN and document type*, scores the evidence (0–100) and explains it. Nothing is linked
automatically: a reviewer confirms each suggestion through the audited manual-link flow.
Each record appears in at most one suggestion (highest score wins).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
import re
from typing import Optional

from app.services.matching.classifier import classify_document_type
from app.services.matching.decimal_utils import compute_diff

RUPEE = "₹"
HIGH_CONFIDENCE = 85
MIN_SCORE = 60
# Upper bound on candidate pairs compared per supplier (keeps very large sessions fast).
MAX_PAIRS_PER_SUPPLIER = 250_000

_TOKEN_SPLIT = re.compile(r"[^A-Z0-9]+")
_ALPHA = re.compile(r"^[A-Z]+$")
_DIGITS = re.compile(r"^\d+$")
_FY_COMPACT = re.compile(r"^(?:20)?(\d{2})(?:20)?(\d{2})$")  # 2425, 202425, 20242025


@dataclass
class Candidate:
    """A single-sided record that could be paired."""

    match_id: str  # MatchResult id holding the record
    record_id: str  # PRRecord / GSTR2BRecord id
    supplier_gstin: str
    invoice_number: str
    document_type: Optional[str]
    invoice_date: Optional[date]
    taxable_value: Decimal
    total_tax: Decimal

    doc_class: str = field(init=False)
    core: str = field(init=False)
    digits: str = field(init=False)
    compact: str = field(init=False)

    def __post_init__(self) -> None:
        self.compact = re.sub(r"[^A-Z0-9]", "", self.invoice_number.upper())
        self.doc_class = classify_document_type(self.compact, self.document_type, self.taxable_value)
        self.core = core_invoice_number(self.invoice_number)
        digits = re.sub(r"\D", "", self.compact).lstrip("0")
        self.digits = digits


@dataclass
class Suggestion:
    pr: Candidate
    gstr2b: Candidate
    score: int
    reasons: list[str]

    @property
    def confidence(self) -> str:
        return "high" if self.score >= HIGH_CONFIDENCE else "medium"


def _is_fy_pair(first: str, second: str) -> bool:
    """True for consecutive-year tokens such as 24/25, 2024/25, 2024/2025."""
    if not (_DIGITS.match(first) and _DIGITS.match(second)):
        return False
    if len(first) not in (2, 4) or len(second) not in (2, 4):
        return False
    a, b = int(first[-2:]), int(second[-2:])
    if len(first) == 4 and not first.startswith("20"):
        return False
    if len(second) == 4 and not second.startswith("20"):
        return False
    return b == (a + 1) % 100


def _is_fy_token(token: str) -> bool:
    match = _FY_COMPACT.match(token)
    if not match or len(token) not in (4, 6, 8):
        return False
    a, b = int(match.group(1)), int(match.group(2))
    return b == (a + 1) % 100 and 15 <= a <= 60  # GST era years only


def core_invoice_number(raw: str) -> str:
    """Reduce an invoice number to its distinguishing part.

    Drops word prefixes/suffixes of two or more letters (``INV``, ``BILL``, ``TAX``, ``NO``),
    financial-year tags (``24-25``, ``2024-25``, ``2425``, ``FY``) and leading zeros, and joins
    what remains without separators. Single letters are kept: they usually denote an invoice
    *series* (``A-45`` and ``B-45`` are different documents).

    ``INV/001/24-25`` -> ``1``; ``GST/A-0045`` -> ``A45``; ``2024/1234`` -> ``20241234``.
    """
    text = re.sub(r"\bFY\s*", " ", (raw or "").upper())
    tokens = [t for t in _TOKEN_SPLIT.split(text) if t]

    def reduce(drop_years: bool) -> str:
        kept: list[str] = []
        i = 0
        while i < len(tokens):
            token = tokens[i]
            if drop_years and len(tokens) > 2 and i + 1 < len(tokens) and _is_fy_pair(token, tokens[i + 1]):
                i += 2
                continue
            if len(token) >= 2 and _ALPHA.match(token) and len(tokens) > 1:
                i += 1
                continue
            if drop_years and len(tokens) > 1 and _is_fy_token(token):
                i += 1
                continue
            kept.append((token.lstrip("0") or "0") if _DIGITS.match(token) else _strip_inner_zeros(token))
            i += 1
        return "".join(kept)

    core = reduce(drop_years=True) or reduce(drop_years=False)
    return core or re.sub(r"[^A-Z0-9]", "", text)


def _strip_inner_zeros(token: str) -> str:
    """``A0045`` -> ``A45`` (leading zeros of the numeric run)."""
    return re.sub(r"(?<=[A-Z])0+(?=\d)", "", token)


def _one_edit_apart(a: str, b: str) -> bool:
    """True when a and b differ by one substitution, insertion, deletion or adjacent swap."""
    if a == b:
        return False
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        diffs = [k for k in range(la) if a[k] != b[k]]
        if len(diffs) == 1:
            return True
        return len(diffs) == 2 and diffs[1] == diffs[0] + 1 and a[diffs[0]] == b[diffs[1]] and a[diffs[1]] == b[diffs[0]]
    if la > lb:
        a, b = b, a
    for k in range(len(b)):
        if a == b[:k] + b[k + 1:]:
            return True
    return False


def _different_series(a: str, b: str) -> bool:
    """Both numbers carry series letters and the letters differ (``A45`` vs ``B45``)."""
    la, lb = re.sub(r"[^A-Z]", "", a), re.sub(r"[^A-Z]", "", b)
    return bool(la and lb and la != lb)


def _amount_signal(pr: Candidate, g: Candidate) -> tuple[int, Optional[str], bool]:
    """Returns (points, reason, amounts_equal). Credit notes compare absolute values."""
    pt, gt = abs(pr.taxable_value), abs(g.taxable_value)
    px, gx = abs(pr.total_tax), abs(g.total_tax)
    if pt == gt and px == gx:
        return 40, f"Same taxable value {RUPEE}{pt} and tax {RUPEE}{px}", True
    close_taxable = abs(pt - gt) <= max(Decimal("10"), gt * Decimal("0.01"))
    close_tax = abs(px - gx) <= max(Decimal("10"), gx * Decimal("0.01"))
    if close_taxable and close_tax:
        return 20, f"Amounts within 1% / {RUPEE}10 (taxable {RUPEE}{pt} vs {RUPEE}{gt})", False
    return 0, None, False


def _date_signal(pr: Candidate, g: Candidate) -> tuple[int, Optional[str]]:
    if pr.invoice_date is None or g.invoice_date is None:
        return 0, None
    gap = abs((pr.invoice_date - g.invoice_date).days)
    if gap == 0:
        return 10, "Same invoice date"
    if gap <= 7:
        return 5, f"Invoice dates {gap} day(s) apart"
    return 0, None


def score_pair(pr: Candidate, g: Candidate) -> Optional[Suggestion]:
    """Score one PR-only / GSTR-2B-only pair, or None when it is not worth suggesting."""
    if pr.supplier_gstin != g.supplier_gstin or pr.doc_class != g.doc_class:
        return None

    reasons: list[str] = []
    number_points = 0
    if pr.core and pr.core == g.core:
        number_points = 50
        reasons.append(
            f"Same invoice number once prefixes, year and leading zeros are ignored "
            f"('{pr.invoice_number}' vs '{g.invoice_number}')"
        )
    elif pr.digits and pr.digits == g.digits and len(pr.digits) >= 2 and not _different_series(pr.core, g.core):
        number_points = 40
        reasons.append(f"Same digits in the invoice number ('{pr.invoice_number}' vs '{g.invoice_number}')")
    elif len(pr.compact) >= 4 and _one_edit_apart(pr.compact, g.compact):
        number_points = 30
        reasons.append(f"Invoice numbers differ by one character ('{pr.invoice_number}' vs '{g.invoice_number}')")

    amount_points, amount_reason, amounts_equal = _amount_signal(pr, g)
    date_points, date_reason = _date_signal(pr, g)

    if number_points == 0:
        # Without any number evidence, only identical amounts on the same day qualify.
        if not (amounts_equal and date_points == 10):
            return None
        number_points = 10
        reasons.append("Different invoice numbers, but same supplier, amounts and date")

    if amount_reason:
        reasons.append(amount_reason)
    elif number_points:
        reasons.append(
            f"Amounts differ (taxable {RUPEE}{abs(pr.taxable_value)} vs {RUPEE}{abs(g.taxable_value)}) — review carefully"
        )
    if date_reason:
        reasons.append(date_reason)

    score = min(100, number_points + amount_points + date_points)
    if score < MIN_SCORE:
        return None
    return Suggestion(pr=pr, gstr2b=g, score=score, reasons=reasons)


def suggest_matches(pr_only: list[Candidate], gstr2b_only: list[Candidate]) -> list[Suggestion]:
    """Best one-to-one suggestions, highest score first."""
    by_gstin: dict[str, list[Candidate]] = defaultdict(list)
    for g in gstr2b_only:
        by_gstin[g.supplier_gstin].append(g)

    scored: list[Suggestion] = []
    pr_by_gstin: dict[str, list[Candidate]] = defaultdict(list)
    for p in pr_only:
        pr_by_gstin[p.supplier_gstin].append(p)

    for gstin, prs in pr_by_gstin.items():
        gs = by_gstin.get(gstin, [])
        if not gs or len(prs) * len(gs) > MAX_PAIRS_PER_SUPPLIER:
            continue
        for p in prs:
            for g in gs:
                s = score_pair(p, g)
                if s is not None:
                    scored.append(s)

    # Greedy one-to-one assignment; ties broken deterministically by record ids.
    scored.sort(key=lambda s: (-s.score, s.pr.record_id, s.gstr2b.record_id))
    used_pr: set[str] = set()
    used_g: set[str] = set()
    chosen: list[Suggestion] = []
    for s in scored:
        if s.pr.record_id in used_pr or s.gstr2b.record_id in used_g:
            continue
        used_pr.add(s.pr.record_id)
        used_g.add(s.gstr2b.record_id)
        chosen.append(s)
    return chosen


def pair_differences(
    pr_number: str, pr_doc_type: Optional[str], pr_taxable: Decimal, pr_tax: Decimal,
    g_number: str, g_doc_type: Optional[str], g_taxable: Decimal, g_tax: Decimal,
) -> tuple[Decimal, Decimal]:
    """(taxable_diff, tax_diff) as PR - GSTR-2B, on absolute amounts for credit notes
    (books often record them as negatives; GSTR-2B shows positives)."""
    compact = lambda n: re.sub(r"[^A-Z0-9]", "", (n or "").upper())  # noqa: E731
    credit = "credit_note" in (
        classify_document_type(compact(pr_number), pr_doc_type, pr_taxable),
        classify_document_type(compact(g_number), g_doc_type, g_taxable),
    )
    if credit:
        pr_taxable, pr_tax, g_taxable, g_tax = abs(pr_taxable), abs(pr_tax), abs(g_taxable), abs(g_tax)
    return compute_diff(pr_taxable, g_taxable), compute_diff(pr_tax, g_tax)
