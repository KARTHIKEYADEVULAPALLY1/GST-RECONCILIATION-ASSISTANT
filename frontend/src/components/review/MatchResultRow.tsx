import { useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  Check,
  X,
  Link2,
  AlertTriangle,
  MessageSquare,
  FileSpreadsheet,
} from 'lucide-react';
import MatchStatusBadge from '../ui/Badge';
import { formatCurrency, formatDate } from '../../utils/format';
import type { MatchResult } from '../../types';
import clsx from 'clsx';

interface MatchResultRowProps {
  item: MatchResult;
  onAccept?: (matchId: string, note?: string) => void;
  onReject?: (matchId: string, note?: string) => void;
  onManualLink?: (match: MatchResult) => void;
  isActionLoading?: boolean;
}

export default function MatchResultRow({
  item,
  onAccept,
  onReject,
  onManualLink,
  isActionLoading = false,
}: MatchResultRowProps) {
  const [isExpanded, setIsExpanded] = useState<boolean>(false);
  const [noteText, setNoteText] = useState<string>(item.reviewer_note || '');
  const [isEditingNote, setIsEditingNote] = useState<boolean>(false);

  const { pr_record, gstr2b_record, match_status, taxable_diff, tax_diff, mismatch_reason } = item;

  const isMatched = match_status === 'matched' || match_status === 'matched_with_tolerance';
  const isReviewed = match_status === 'accepted_by_reviewer' || match_status === 'rejected_by_reviewer' || match_status === 'manually_linked';
  const isPrOnly = match_status === 'pr_only';
  const isGstr2bOnly = match_status === 'gstr2b_only';

  // Compute variance numbers
  const numTaxableDiff = taxable_diff ? parseFloat(taxable_diff) : 0;
  const numTaxDiff = tax_diff ? parseFloat(tax_diff) : 0;

  const handleSaveNote = () => {
    setIsEditingNote(false);
  };

  return (
    <div
      className={clsx(
        'border-b border-gray-200 transition-colors text-sm',
        isMatched && 'bg-green-50/20 hover:bg-green-50/40',
        isPrOnly && 'bg-red-50/10 hover:bg-red-50/30',
        isGstr2bOnly && 'bg-amber-50/10 hover:bg-amber-50/30',
        !isMatched && !isPrOnly && !isGstr2bOnly && 'hover:bg-gray-50/80'
      )}
    >
      {/* Primary Row Grid */}
      <div className="p-4 grid grid-cols-12 gap-3 items-center">
        {/* Col 1: Status & Expand Toggle (cols: 2) */}
        <div className="col-span-2 flex items-center gap-2">
          <button
            type="button"
            onClick={() => setIsExpanded(!isExpanded)}
            className="text-gray-400 hover:text-gray-600 p-1 rounded hover:bg-gray-100 transition-colors"
            title={isExpanded ? 'Collapse row' : 'Expand details'}
          >
            {isExpanded ? <ChevronDown className="w-4 h-4 text-blue-600" /> : <ChevronRight className="w-4 h-4" />}
          </button>
          <div className="flex flex-col items-start gap-1">
            <MatchStatusBadge status={match_status} size="sm" />
            {item.reviewed_at && (
              <span className="text-[10px] text-gray-500 italic">
                Reviewed {formatDate(item.reviewed_at)}
              </span>
            )}
          </div>
        </div>

        {/* Col 2: Purchase Register Data (cols: 3) */}
        <div className="col-span-3 min-w-0 pr-2 border-r border-gray-100">
          {pr_record ? (
            <div className="space-y-0.5">
              <div className="flex items-center gap-1.5">
                <span className="font-mono text-xs font-bold text-gray-900 bg-gray-100 px-1.5 py-0.5 rounded">
                  {pr_record.invoice_number}
                </span>
                <span className="text-xs text-gray-500">{formatDate(pr_record.invoice_date)}</span>
              </div>
              <div className="text-xs font-semibold text-gray-800 truncate" title={pr_record.supplier_name || ''}>
                {pr_record.supplier_name || '—'}
              </div>
              <div className="text-[11px] font-mono text-gray-500">
                GSTIN: {pr_record.supplier_gstin}
              </div>
              <div className="text-xs text-gray-700 pt-1 flex items-center gap-2">
                <span>Taxable: <strong className="font-semibold">{formatCurrency(pr_record.taxable_value)}</strong></span>
                <span>•</span>
                <span>Tax: <strong className="font-semibold text-blue-800">{formatCurrency(pr_record.total_tax)}</strong></span>
              </div>
            </div>
          ) : (
            <div className="py-2">
              <span className="inline-flex items-center gap-1 text-xs font-medium text-red-700 bg-red-100 px-2 py-0.5 rounded">
                <X className="w-3.5 h-3.5" /> Missing in Purchase Register
              </span>
            </div>
          )}
        </div>

        {/* Col 3: GSTR-2B Data (cols: 3) */}
        <div className="col-span-3 min-w-0 pr-2 border-r border-gray-100">
          {gstr2b_record ? (
            <div className="space-y-0.5">
              <div className="flex items-center gap-1.5">
                <span className="font-mono text-xs font-bold text-gray-900 bg-blue-50 text-blue-900 px-1.5 py-0.5 rounded border border-blue-200">
                  {gstr2b_record.invoice_number}
                </span>
                <span className="text-xs text-gray-500">{formatDate(gstr2b_record.invoice_date)}</span>
                {gstr2b_record.reverse_charge && (
                  <span className="text-[10px] bg-purple-100 text-purple-800 font-semibold px-1.5 py-0.2 rounded">
                    RCM
                  </span>
                )}
                {gstr2b_record.document_type && (
                  <span className="text-[10px] bg-gray-100 text-gray-600 px-1 py-0.2 rounded uppercase">
                    {gstr2b_record.document_type}
                  </span>
                )}
              </div>
              <div className="text-xs font-semibold text-gray-800 truncate" title={gstr2b_record.supplier_name || ''}>
                {gstr2b_record.supplier_name || '—'}
              </div>
              <div className="text-[11px] font-mono text-gray-500">
                GSTIN: {gstr2b_record.supplier_gstin}
              </div>
              <div className="text-xs text-gray-700 pt-1 flex items-center gap-2">
                <span>Taxable: <strong className="font-semibold">{formatCurrency(gstr2b_record.taxable_value)}</strong></span>
                <span>•</span>
                <span>Tax: <strong className="font-semibold text-blue-800">{formatCurrency(gstr2b_record.total_tax)}</strong></span>
              </div>
            </div>
          ) : (
            <div className="py-2">
              <span className="inline-flex items-center gap-1 text-xs font-medium text-amber-800 bg-amber-100 px-2 py-0.5 rounded">
                <AlertTriangle className="w-3.5 h-3.5" /> Not Found in GSTR-2B
              </span>
            </div>
          )}
        </div>

        {/* Col 4: Variance / Diff (cols: 2) */}
        <div className="col-span-2 text-xs space-y-1">
          <div>
            <span className="text-gray-400 block text-[10px] uppercase font-bold tracking-wider">
              Taxable Diff
            </span>
            <span
              className={clsx(
                'font-mono font-semibold',
                numTaxableDiff > 0 && 'text-red-600',
                numTaxableDiff < 0 && 'text-green-600',
                numTaxableDiff === 0 && 'text-gray-500'
              )}
            >
              {formatCurrency(taxable_diff)}
            </span>
          </div>

          <div>
            <span className="text-gray-400 block text-[10px] uppercase font-bold tracking-wider">
              Tax Diff
            </span>
            <span
              className={clsx(
                'font-mono font-semibold',
                numTaxDiff > 0 && 'text-red-600',
                numTaxDiff < 0 && 'text-green-600',
                numTaxDiff === 0 && 'text-gray-500'
              )}
            >
              {formatCurrency(tax_diff)}
            </span>
          </div>
        </div>

        {/* Col 5: Actions (cols: 2) */}
        <div className="col-span-2 flex items-center justify-end gap-1.5">
          {/* If PR-only or GSTR-2B-only: Manual Link */}
          {(isPrOnly || isGstr2bOnly) && onManualLink && (
            <button
              type="button"
              disabled={isActionLoading}
              onClick={() => onManualLink(item)}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-semibold text-blue-700 bg-blue-50 border border-blue-200 rounded-lg hover:bg-blue-100 transition-colors shadow-xs"
              title="Manually link with unmatched entry"
            >
              <Link2 className="w-3.5 h-3.5" />
              <span>Manual Link</span>
            </button>
          )}

          {/* Accept / Reject actions for mismatches or unreviewed items */}
          {!isMatched && !isReviewed && (
            <>
              {onAccept && (
                <button
                  type="button"
                  disabled={isActionLoading}
                  onClick={() => onAccept(item.id, noteText)}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-semibold text-green-800 bg-green-50 border border-green-200 rounded-lg hover:bg-green-100 transition-colors shadow-xs"
                  title="Accept reconciliation match"
                >
                  <Check className="w-3.5 h-3.5 text-green-700" />
                  <span>Accept</span>
                </button>
              )}
              {onReject && (
                <button
                  type="button"
                  disabled={isActionLoading}
                  onClick={() => onReject(item.id, noteText)}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-semibold text-gray-700 bg-gray-50 border border-gray-200 rounded-lg hover:bg-red-50 hover:text-red-700 hover:border-red-200 transition-colors shadow-xs"
                  title="Reject or mark disputed"
                >
                  <X className="w-3.5 h-3.5" />
                  <span>Reject</span>
                </button>
              )}
            </>
          )}

          {isMatched && (
            <span className="text-xs text-green-700 font-semibold inline-flex items-center gap-1 bg-green-100/80 px-2 py-1 rounded">
              <Check className="w-3.5 h-3.5" /> Reconciled
            </span>
          )}

          {isReviewed && (
            <span className="text-xs text-blue-700 font-medium inline-flex items-center gap-1 bg-blue-50 px-2 py-1 rounded border border-blue-200">
              Action Recorded
            </span>
          )}
        </div>
      </div>

      {/* Mismatch reason pill if available */}
      {mismatch_reason && (
        <div className="px-10 pb-2 flex items-center gap-2">
          <span className="inline-flex items-center gap-1 text-[11px] font-medium text-amber-900 bg-amber-50 border border-amber-200 px-2.5 py-0.5 rounded-full">
            <AlertTriangle className="w-3 h-3 text-amber-600" />
            <span>Reason: {mismatch_reason}</span>
          </span>
        </div>
      )}

      {/* Expandable Breakdown Drawer */}
      {isExpanded && (
        <div className="px-10 py-4 bg-gray-50/90 border-t border-gray-100 space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {/* PR Detailed Tax Component Breakdown */}
            <div className="bg-white p-3.5 rounded-lg border border-gray-200 text-xs shadow-xs space-y-2">
              <div className="flex items-center justify-between font-bold text-gray-900 border-b pb-1.5">
                <span className="flex items-center gap-1.5">
                  <FileSpreadsheet className="w-3.5 h-3.5 text-blue-600" />
                  <span>Purchase Register (Books) Breakdown</span>
                </span>
                <span className="text-gray-500 font-mono">
                  {pr_record?.invoice_number || 'N/A'}
                </span>
              </div>
              {pr_record ? (
                <div className="grid grid-cols-3 gap-2 pt-1 text-center">
                  <div className="p-2 bg-gray-50 rounded">
                    <span className="text-gray-500 block text-[10px]">IGST</span>
                    <span className="font-semibold text-gray-800">{formatCurrency(pr_record.igst)}</span>
                  </div>
                  <div className="p-2 bg-gray-50 rounded">
                    <span className="text-gray-500 block text-[10px]">CGST</span>
                    <span className="font-semibold text-gray-800">{formatCurrency(pr_record.cgst)}</span>
                  </div>
                  <div className="p-2 bg-gray-50 rounded">
                    <span className="text-gray-500 block text-[10px]">SGST</span>
                    <span className="font-semibold text-gray-800">{formatCurrency(pr_record.sgst)}</span>
                  </div>
                </div>
              ) : (
                <p className="text-gray-400 italic">No corresponding entry recorded in Purchase Books.</p>
              )}
            </div>

            {/* GSTR-2B Detailed Tax Component Breakdown */}
            <div className="bg-white p-3.5 rounded-lg border border-gray-200 text-xs shadow-xs space-y-2">
              <div className="flex items-center justify-between font-bold text-gray-900 border-b pb-1.5">
                <span className="flex items-center gap-1.5">
                  <FileSpreadsheet className="w-3.5 h-3.5 text-green-600" />
                  <span>GSTR-2B (GSTN Portal) Breakdown</span>
                </span>
                <span className="text-gray-500 font-mono">
                  {gstr2b_record?.invoice_number || 'N/A'}
                </span>
              </div>
              {gstr2b_record ? (
                <div className="grid grid-cols-3 gap-2 pt-1 text-center">
                  <div className="p-2 bg-gray-50 rounded">
                    <span className="text-gray-500 block text-[10px]">IGST</span>
                    <span className="font-semibold text-gray-800">{formatCurrency(gstr2b_record.igst)}</span>
                  </div>
                  <div className="p-2 bg-gray-50 rounded">
                    <span className="text-gray-500 block text-[10px]">CGST</span>
                    <span className="font-semibold text-gray-800">{formatCurrency(gstr2b_record.cgst)}</span>
                  </div>
                  <div className="p-2 bg-gray-50 rounded">
                    <span className="text-gray-500 block text-[10px]">SGST</span>
                    <span className="font-semibold text-gray-800">{formatCurrency(gstr2b_record.sgst)}</span>
                  </div>
                </div>
              ) : (
                <p className="text-gray-400 italic">Invoice not appearing on GSTN portal (Supplier GSTR-1 unfiled).</p>
              )}
            </div>
          </div>

          {/* Reviewer Note Input */}
          <div className="bg-white p-3.5 rounded-lg border border-gray-200 text-xs shadow-xs space-y-2">
            <div className="flex items-center justify-between">
              <label className="font-bold text-gray-800 flex items-center gap-1.5">
                <MessageSquare className="w-3.5 h-3.5 text-blue-600" />
                <span>Auditor / Reviewer Comments</span>
              </label>
              {item.reviewer_note && !isEditingNote && (
                <button
                  type="button"
                  onClick={() => setIsEditingNote(true)}
                  className="text-blue-600 hover:underline font-semibold"
                >
                  Edit Note
                </button>
              )}
            </div>

            {isEditingNote || !item.reviewer_note ? (
              <div className="flex gap-2">
                <input
                  type="text"
                  value={noteText}
                  onChange={(e) => setNoteText(e.target.value)}
                  placeholder="Add note for reconciliation audit trail (e.g., Rounded off difference approved under Rule 36)"
                  className="flex-1 px-3 py-1.5 text-xs border border-gray-300 rounded focus:ring-1 focus:ring-blue-500 focus:outline-none"
                />
                <button
                  type="button"
                  onClick={handleSaveNote}
                  className="px-3 py-1.5 bg-gray-800 text-white rounded font-medium hover:bg-gray-900 transition-colors"
                >
                  Save
                </button>
              </div>
            ) : (
              <p className="text-gray-700 bg-gray-50 p-2 rounded border border-gray-100">
                {item.reviewer_note}
              </p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
