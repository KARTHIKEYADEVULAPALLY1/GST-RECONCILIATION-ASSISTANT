import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { X, Search, Link2, AlertCircle, CheckCircle2, ArrowRight } from 'lucide-react';
import { sessionsApi } from '../../api/client';
import { useManualLink } from '../../hooks/useReconciliation';
import { formatCurrency, formatDate } from '../../utils/format';
import type { MatchResult } from '../../types';

interface ManualLinkModalProps {
  sessionId: string;
  sourceMatch: MatchResult;
  isOpen: boolean;
  onClose: () => void;
  onSuccess?: () => void;
}

export default function ManualLinkModal({
  sessionId,
  sourceMatch,
  isOpen,
  onClose,
  onSuccess,
}: ManualLinkModalProps) {
  const [searchTerm, setSearchTerm] = useState('');
  const [selectedCandidateId, setSelectedCandidateId] = useState<string | null>(null);
  const [reviewerNote, setReviewerNote] = useState('');

  const manualLinkMutation = useManualLink(sessionId);

  // Is source PR-only or GSTR2B-only?
  const isPrSource = Boolean(sourceMatch.pr_record && !sourceMatch.gstr2b_record);
  const sourceRecord = isPrSource ? sourceMatch.pr_record : sourceMatch.gstr2b_record;

  // Query candidates from opposite pool:
  // If source is PR, we search candidate GSTR-2B-only records.
  // If source is GSTR2B, we search candidate PR-only records.
  const targetFilter = isPrSource ? 'gstr2b_only' : 'pr_only';

  const { data: candidatesData, isLoading: isLoadingCandidates } = useQuery({
    queryKey: ['manual-link-candidates', sessionId, targetFilter, searchTerm],
    queryFn: () => sessionsApi.results(sessionId, 1, 50, targetFilter, searchTerm),
    enabled: isOpen,
  });

  if (!isOpen || !sourceRecord) return null;

  const handleConfirmLink = async () => {
    if (!selectedCandidateId) return;

    const prId = isPrSource ? sourceMatch.pr_record!.id : selectedCandidateId;
    const gstr2bId = isPrSource ? selectedCandidateId : sourceMatch.gstr2b_record!.id;

    try {
      await manualLinkMutation.mutateAsync({
        prId,
        gstr2bId,
        note: reviewerNote.trim() || 'Manually linked during review',
      });
      onSuccess?.();
      onClose();
    } catch {
      // Error handled by mutation hook toast
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/60 backdrop-blur-xs">
      <div className="bg-white rounded-xl shadow-2xl border border-gray-200 w-full max-w-3xl overflow-hidden flex flex-col max-h-[90vh]">
        {/* Modal Header */}
        <div className="px-6 py-4 border-b border-gray-200 bg-gray-50 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="p-2 bg-blue-100 text-blue-700 rounded-lg">
              <Link2 className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-base font-bold text-gray-900">
                Manual Record Linkage
              </h3>
              <p className="text-xs text-gray-500">
                Pair unmatched {isPrSource ? 'Purchase Register (Books)' : 'GSTR-2B (Portal)'} entry with corresponding record
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="text-gray-400 hover:text-gray-600 p-1.5 rounded-lg hover:bg-gray-200/60 transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Modal Content */}
        <div className="p-6 overflow-y-auto space-y-5 flex-1">
          {/* Source Record Banner */}
          <div className="p-4 rounded-xl border border-blue-200 bg-blue-50/40">
            <div className="flex items-center justify-between text-xs font-semibold text-blue-900 uppercase tracking-wider mb-2">
              <span>Source Record ({isPrSource ? 'Purchase Register' : 'GSTR-2B'})</span>
              <span className="bg-blue-100 text-blue-800 px-2 py-0.5 rounded font-mono">
                {sourceRecord.supplier_gstin}
              </span>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-sm">
              <div>
                <span className="text-xs text-gray-500 block">Supplier</span>
                <span className="font-medium text-gray-900 truncate block">
                  {sourceRecord.supplier_name || '—'}
                </span>
              </div>
              <div>
                <span className="text-xs text-gray-500 block">Invoice No.</span>
                <span className="font-semibold text-gray-900 font-mono">
                  {sourceRecord.invoice_number}
                </span>
              </div>
              <div>
                <span className="text-xs text-gray-500 block">Date</span>
                <span className="text-gray-800">{formatDate(sourceRecord.invoice_date)}</span>
              </div>
              <div>
                <span className="text-xs text-gray-500 block">Taxable & Tax</span>
                <span className="font-semibold text-gray-900 block">
                  {formatCurrency(sourceRecord.taxable_value)}
                </span>
                <span className="text-xs text-gray-600 block">
                  Tax: {formatCurrency(sourceRecord.total_tax)}
                </span>
              </div>
            </div>
          </div>

          {/* Search candidates */}
          <div>
            <label className="block text-xs font-semibold text-gray-700 uppercase tracking-wider mb-1.5">
              Select Matching Record from {isPrSource ? 'GSTR-2B (Portal)' : 'Purchase Register'}
            </label>
            <div className="relative">
              <Search className="w-4 h-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                placeholder="Search candidates by GSTIN, Invoice Number or Supplier..."
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                className="w-full pl-9 pr-4 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
              />
            </div>
          </div>

          {/* Candidate List */}
          <div className="border border-gray-200 rounded-lg overflow-hidden">
            <div className="max-h-56 overflow-y-auto divide-y divide-gray-100 bg-white">
              {isLoadingCandidates ? (
                <div className="p-6 text-center text-xs text-gray-500 animate-pulse">
                  Searching for available candidates...
                </div>
              ) : !candidatesData?.items || candidatesData.items.length === 0 ? (
                <div className="p-8 text-center text-xs text-gray-500">
                  <AlertCircle className="w-6 h-6 mx-auto mb-1 text-gray-400" />
                  No unlinked candidate records found matching the query.
                </div>
              ) : (
                candidatesData.items.map((item) => {
                  const targetRecord = isPrSource ? item.gstr2b_record : item.pr_record;
                  if (!targetRecord) return null;
                  const isSelected = selectedCandidateId === targetRecord.id;

                  return (
                    <div
                      key={item.id}
                      onClick={() => setSelectedCandidateId(targetRecord.id)}
                      className={`p-3 flex items-center justify-between cursor-pointer transition-colors ${
                        isSelected ? 'bg-blue-50/80 border-l-4 border-blue-600' : 'hover:bg-gray-50'
                      }`}
                    >
                      <div className="flex-1 min-w-0 pr-3">
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-xs font-semibold text-gray-900">
                            {targetRecord.invoice_number}
                          </span>
                          <span className="text-[11px] font-mono text-gray-500">
                            ({targetRecord.supplier_gstin})
                          </span>
                          <span className="text-xs text-gray-500 truncate">
                            {targetRecord.supplier_name}
                          </span>
                        </div>
                        <div className="text-xs text-gray-500 flex items-center gap-3 mt-1">
                          <span>Date: {formatDate(targetRecord.invoice_date)}</span>
                          <span>•</span>
                          <span>Taxable: <strong className="text-gray-800">{formatCurrency(targetRecord.taxable_value)}</strong></span>
                          <span>•</span>
                          <span>Tax: <strong className="text-gray-800">{formatCurrency(targetRecord.total_tax)}</strong></span>
                        </div>
                      </div>

                      <div className="shrink-0">
                        {isSelected ? (
                          <CheckCircle2 className="w-5 h-5 text-blue-600" />
                        ) : (
                          <div className="w-5 h-5 rounded-full border border-gray-300 hover:border-blue-400" />
                        )}
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          </div>

          {/* Reviewer Note */}
          <div>
            <label className="block text-xs font-semibold text-gray-700 uppercase tracking-wider mb-1.5">
              Reviewer Justification / Audit Note <span className="text-gray-400 font-normal">(Optional)</span>
            </label>
            <textarea
              rows={2}
              value={reviewerNote}
              onChange={(e) => setReviewerNote(e.target.value)}
              placeholder="e.g., Typo in invoice number prefix, values and dates confirmed identical."
              className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
            />
          </div>
        </div>

        {/* Modal Footer */}
        <div className="px-6 py-4 bg-gray-50 border-t border-gray-200 flex items-center justify-end gap-3">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 border border-gray-300 rounded-lg text-sm font-medium text-gray-700 bg-white hover:bg-gray-50 transition-colors"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={!selectedCandidateId || manualLinkMutation.isPending}
            onClick={handleConfirmLink}
            className="inline-flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg text-sm font-semibold hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed shadow-sm transition-colors"
          >
            {manualLinkMutation.isPending ? (
              <span>Linking...</span>
            ) : (
              <>
                <span>Confirm Linkage</span>
                <ArrowRight className="w-4 h-4" />
              </>
            )}
          </button>
        </div>
      </div>
    </div>
  );
}
