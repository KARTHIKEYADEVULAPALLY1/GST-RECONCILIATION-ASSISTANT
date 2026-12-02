import { useState } from 'react';
import { useParams, Link } from 'react-router-dom';
import {
  AlertTriangle,
  Search,
  FileSpreadsheet,
  History,
  ChevronLeft,
  ChevronRight,
  TrendingUp,
  Lock,
  CheckCircle2,
  Unlock,
  Inbox,
} from 'lucide-react';
import ReconciliationTable from '../components/review/ReconciliationTable';
import ManualLinkModal from '../components/review/ManualLinkModal';
import SuggestedMatchesPanel from '../components/review/SuggestedMatchesPanel';
import {
  useSession,
  useSessionSummary,
  useMatchResults,
  useAcceptMatch,
  useRejectMatch,
  useResetReview,
  useCompleteSession,
  useReopenSession,
} from '../hooks/useReconciliation';
import { usePermissions } from '../hooks/usePermissions';
import { formatCurrency, formatDateTime, formatNumber, formatPercent, formatMonthName } from '../utils/format';
import type { MatchResult } from '../types';
import clsx from 'clsx';

type FilterTab = 'all' | 'pending' | 'matched' | 'mismatch' | 'pr_only' | 'gstr2b_only' | 'duplicates' | 'reviewed';

export default function ReviewPage() {
  const { sessionId = '' } = useParams<{ sessionId: string }>();

  // Filter & Pagination state
  const [activeTab, setActiveTab] = useState<FilterTab>('all');
  const [searchTerm, setSearchTerm] = useState('');
  const [currentPage, setCurrentPage] = useState(1);
  const pageSize = 50;

  // Manual Link modal state
  const [manualLinkTarget, setManualLinkTarget] = useState<MatchResult | null>(null);

  // Queries
  const { data: session } = useSession(sessionId);
  const { data: summary } = useSessionSummary(sessionId);

  const statusParam = activeTab === 'all' ? undefined : activeTab;
  const { canModifySession, isAdmin, isLocked, canEdit } = usePermissions(session);

  const {
    data: matchResultsData,
    isLoading: isLoadingResults,
    refetch: refetchResults,
  } = useMatchResults(sessionId, currentPage, pageSize, statusParam, searchTerm);

  // Mutations
  const acceptMatchMutation = useAcceptMatch(sessionId);
  const rejectMatchMutation = useRejectMatch(sessionId);
  const resetMutation = useResetReview(sessionId);
  const completeMutation = useCompleteSession(sessionId);
  const reopenMutation = useReopenSession(sessionId);
  const pendingReview = summary?.pending_review ?? 0;

  const handleComplete = () => {
    const force = pendingReview > 0;
    const prompt = force
      ? `${pendingReview} exception(s) are still unreviewed. Complete anyway? This override is recorded in the audit trail.`
      : 'Sign off this reconciliation? The session will be locked against further changes.';
    if (window.confirm(prompt)) {
      completeMutation.mutate({ force });
    }
  };

  const handleAccept = (matchId: string, note?: string) => {
    acceptMatchMutation.mutate({ matchId, note });
  };

  const handleReject = (matchId: string, note?: string) => {
    rejectMatchMutation.mutate({ matchId, note });
  };

  const handleOpenManualLink = (match: MatchResult) => {
    setManualLinkTarget(match);
  };

  const totalPages = matchResultsData?.total_pages || 1;
  const totalCount = matchResultsData?.total || 0;

  return (
    <div className="max-w-7xl mx-auto space-y-5">
      {/* 1. Legal Disclaimer Banner (Prominent compliance banner) */}
      <div className="p-4 bg-amber-50 border-l-4 border-amber-500 rounded-r-xl shadow-xs flex items-start gap-3">
        <AlertTriangle className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
        <div className="text-xs text-amber-900 leading-relaxed">
          <span className="font-bold uppercase tracking-wider block text-[11px] text-amber-800 mb-0.5">
            Professional Judgement Required
          </span>
          This tool assists with data reconciliation only. Whether Input Tax Credit is available depends on conditions beyond data matching and requires professional judgement.
        </div>
      </div>

      {/* 2. Session Header & Summary KPI Bar */}
      <div className="bg-white rounded-xl border border-gray-200 p-5 shadow-xs space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 border-b border-gray-100 pb-4">
          <div>
            <div className="flex items-center gap-2 text-xs text-gray-500">
              <Link to="/dashboard" className="hover:text-blue-600">
                Dashboard
              </Link>
              <span>/</span>
              <span className="text-gray-900 font-medium">{session?.name}</span>
            </div>
            <h2 className="text-xl font-bold text-gray-900 mt-0.5 flex items-center gap-2">
              <span>{session?.name || 'Reconciliation Review'}</span>
              <span className="text-xs bg-gray-100 text-gray-700 font-medium px-2.5 py-0.5 rounded-full border">
                {session ? `${formatMonthName(session.period_month)} ${session.period_year}` : ''}
              </span>
            </h2>
            {session?.client_name && (
              <p className="text-xs text-gray-600 mt-0.5">
                Client: <strong>{session.client_name}</strong>
                {session.client_gstin && <span className="font-mono text-gray-500"> ({session.client_gstin})</span>}
              </p>
            )}
          </div>

          <div className="flex items-center gap-2">
            <Link
              to={`/sessions/${sessionId}/reports`}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold text-gray-700 bg-white border border-gray-300 rounded-lg hover:bg-gray-50 shadow-xs transition-colors"
            >
              <FileSpreadsheet className="w-4 h-4 text-green-600" />
              <span>Generate Report</span>
            </Link>
            <Link
              to={`/sessions/${sessionId}/ims`}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold text-gray-700 bg-white border border-gray-300 rounded-lg hover:bg-gray-50 shadow-xs transition-colors"
            >
              <Inbox className="w-4 h-4 text-blue-600" />
              <span>IMS Actions</span>
            </Link>
            <Link
              to={`/sessions/${sessionId}/audit`}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold text-gray-700 bg-white border border-gray-300 rounded-lg hover:bg-gray-50 shadow-xs transition-colors"
            >
              <History className="w-4 h-4 text-indigo-600" />
              <span>Audit Trail</span>
            </Link>
          </div>
        </div>

        {/* Sign-off bar */}
        {session && (session.status === 'review_pending' || isLocked) && (
          <div
            className={clsx(
              'flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 p-3 rounded-lg border text-xs',
              isLocked ? 'bg-slate-50 border-slate-200 text-slate-700' : 'bg-blue-50/60 border-blue-200 text-blue-900'
            )}
          >
            <div className="flex items-center gap-2">
              {isLocked ? <Lock className="w-4 h-4" /> : <CheckCircle2 className="w-4 h-4" />}
              {isLocked ? (
                <span>
                  Signed off{session.completed_at ? ` on ${formatDateTime(session.completed_at)}` : ''}. The session is locked.
                </span>
              ) : (
                <span>
                  <strong>{formatNumber(pendingReview)}</strong> exception(s) awaiting review
                  {session.match_tolerance ? ` · tolerance ₹${session.match_tolerance}` : ''}
                </span>
              )}
            </div>
            {!isLocked && canEdit && (
              <button
                type="button"
                disabled={completeMutation.isPending || (pendingReview > 0 && !isAdmin)}
                onClick={handleComplete}
                title={pendingReview > 0 && !isAdmin ? 'Review all exceptions first (or ask an Administrator to force sign-off)' : ''}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 font-semibold text-white bg-blue-600 rounded-lg hover:bg-blue-700 disabled:opacity-50"
              >
                <CheckCircle2 className="w-4 h-4" />
                <span>{pendingReview > 0 && isAdmin ? 'Force sign-off' : 'Sign off & lock'}</span>
              </button>
            )}
            {isLocked && isAdmin && (
              <button
                type="button"
                disabled={reopenMutation.isPending}
                onClick={() => reopenMutation.mutate()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 font-semibold text-slate-700 bg-white border border-slate-300 rounded-lg hover:bg-slate-100"
              >
                <Unlock className="w-4 h-4" />
                <span>Re-open</span>
              </button>
            )}
          </div>
        )}

        {/* Metric Cards Grid */}
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-3 text-center">
          {/* Rate */}
          <div className="p-3 bg-blue-50/70 border border-blue-200 rounded-lg">
            <span className="text-[10px] font-bold text-blue-900 uppercase tracking-wider block">
              Match Rate
            </span>
            <div className="flex items-center justify-center gap-1 mt-0.5">
              <TrendingUp className="w-3.5 h-3.5 text-blue-700" />
              <span className="text-lg font-bold text-blue-700">
                {formatPercent(summary?.reconciliation_rate)}
              </span>
            </div>
          </div>

          {/* Matched */}
          <div className="p-3 bg-green-50 border border-green-200 rounded-lg">
            <span className="text-[10px] font-bold text-green-900 uppercase tracking-wider block">
              Matched
            </span>
            <span className="text-lg font-bold text-green-700 block mt-0.5">
              {formatNumber(summary?.matched)}
            </span>
          </div>

          {/* Mismatches */}
          <div className="p-3 bg-orange-50 border border-orange-200 rounded-lg">
            <span className="text-[10px] font-bold text-orange-900 uppercase tracking-wider block">
              Mismatches
            </span>
            <span className="text-lg font-bold text-orange-700 block mt-0.5">
              {formatNumber(summary?.amount_mismatch)}
            </span>
          </div>

          {/* PR Only */}
          <div className="p-3 bg-red-50 border border-red-200 rounded-lg">
            <span className="text-[10px] font-bold text-red-900 uppercase tracking-wider block">
              Only in PR
            </span>
            <span className="text-lg font-bold text-red-700 block mt-0.5">
              {formatNumber(summary?.pr_only)}
            </span>
            {summary?.pr_only_tax && Number(summary.pr_only_tax) !== 0 && (
              <span className="text-[10px] text-red-700 block">Tax {formatCurrency(summary.pr_only_tax)}</span>
            )}
          </div>

          {/* GSTR-2B Only */}
          <div className="p-3 bg-amber-50 border border-amber-200 rounded-lg">
            <span className="text-[10px] font-bold text-amber-900 uppercase tracking-wider block">
              Only in GSTR-2B
            </span>
            <span className="text-lg font-bold text-amber-700 block mt-0.5">
              {formatNumber(summary?.gstr2b_only)}
            </span>
            {summary?.gstr2b_only_tax && Number(summary.gstr2b_only_tax) !== 0 && (
              <span className="text-[10px] text-amber-700 block">Tax {formatCurrency(summary.gstr2b_only_tax)}</span>
            )}
          </div>

          {/* Reviewed */}
          <div className="p-3 bg-indigo-50 border border-indigo-200 rounded-lg">
            <span className="text-[10px] font-bold text-indigo-900 uppercase tracking-wider block">
              Reviewed
            </span>
            <span className="text-lg font-bold text-indigo-700 block mt-0.5">
              {formatNumber(summary?.reviewed)}
            </span>
          </div>

          {/* Total Invoices */}
          <div className="p-3 bg-gray-50 border border-gray-200 rounded-lg">
            <span className="text-[10px] font-bold text-gray-600 uppercase tracking-wider block">
              Total PR / 2B
            </span>
            <span className="text-sm font-bold text-gray-800 block mt-1">
              {formatNumber(summary?.total_pr)} / {formatNumber(summary?.total_gstr2b)}
            </span>
          </div>
        </div>
      </div>

      {/* 3. Filter Tabs & Search Controls */}
      <div className="bg-white rounded-xl border border-gray-200 p-4 shadow-xs flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        {/* Filter Tabs */}
        <div className="flex flex-wrap items-center gap-1 bg-gray-100 p-1 rounded-lg">
          {(
            [
              { id: 'all', label: 'All Records', count: summary?.total_records ?? totalCount },
              { id: 'pending', label: 'Pending Review', count: summary?.pending_review },
              { id: 'matched', label: 'Matched', count: summary?.matched },
              { id: 'mismatch', label: 'Mismatches', count: summary?.amount_mismatch },
              { id: 'pr_only', label: 'Only in PR', count: summary?.pr_only },
              { id: 'gstr2b_only', label: 'Only in GSTR-2B', count: summary?.gstr2b_only },
              { id: 'duplicates', label: 'Duplicates', count: summary?.duplicates },
              { id: 'reviewed', label: 'Reviewed', count: summary?.reviewed },
            ] as const
          ).map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => {
                setActiveTab(tab.id);
                setCurrentPage(1);
              }}
              className={clsx(
                'px-3 py-1.5 text-xs font-semibold rounded-md transition-colors flex items-center gap-1.5',
                activeTab === tab.id
                  ? 'bg-white text-blue-600 shadow-xs'
                  : 'text-gray-600 hover:text-gray-900'
              )}
            >
              <span>{tab.label}</span>
              {tab.count !== undefined && (
                <span
                  className={clsx(
                    'text-[10px] px-1.5 py-0.2 rounded-full font-bold',
                    activeTab === tab.id ? 'bg-blue-100 text-blue-700' : 'bg-gray-200 text-gray-600'
                  )}
                >
                  {formatNumber(tab.count)}
                </span>
              )}
            </button>
          ))}
        </div>

        {/* Search Bar */}
        <div className="relative w-full md:w-72">
          <Search className="w-4 h-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            placeholder="Search by GSTIN, Invoice, Supplier..."
            value={searchTerm}
            onChange={(e) => {
              setSearchTerm(e.target.value);
              setCurrentPage(1);
            }}
            className="w-full pl-9 pr-3 py-1.5 text-xs bg-white border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
          />
        </div>
      </div>

      {/* Suggested pairs for records the exact engine could not match */}
      <SuggestedMatchesPanel sessionId={sessionId} canAct={canModifySession} />

      {/* 4. Main Side-by-Side Reconciliation Table */}
      <ReconciliationTable
        items={matchResultsData?.items || []}
        isLoading={isLoadingResults}
        onAccept={handleAccept}
        onReject={handleReject}
        onManualLink={handleOpenManualLink}
        onReset={(matchId) => resetMutation.mutate(matchId)}
        readOnly={!canModifySession}
      />

      {/* 5. Pagination Controls */}
      <div className="bg-white rounded-xl border border-gray-200 p-4 shadow-xs flex items-center justify-between text-xs text-gray-600">
        <div>
          Showing page <strong>{currentPage}</strong> of <strong>{totalPages}</strong> ({formatNumber(totalCount)} total items)
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={currentPage <= 1 || isLoadingResults}
            onClick={() => setCurrentPage((p) => Math.max(p - 1, 1))}
            className="inline-flex items-center gap-1 px-3 py-1.5 border border-gray-300 rounded-lg text-gray-700 font-medium hover:bg-gray-50 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
          >
            <ChevronLeft className="w-3.5 h-3.5" />
            <span>Previous</span>
          </button>

          <span className="px-2 font-mono font-medium text-gray-900">
            {currentPage} / {totalPages}
          </span>

          <button
            type="button"
            disabled={currentPage >= totalPages || isLoadingResults}
            onClick={() => setCurrentPage((p) => p + 1)}
            className="inline-flex items-center gap-1 px-3 py-1.5 border border-gray-300 rounded-lg text-gray-700 font-medium hover:bg-gray-50 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
          >
            <span>Next</span>
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* 6. Manual Link Modal */}
      {manualLinkTarget && (
        <ManualLinkModal
          sessionId={sessionId}
          sourceMatch={manualLinkTarget}
          isOpen={Boolean(manualLinkTarget)}
          onClose={() => setManualLinkTarget(null)}
          onSuccess={() => {
            refetchResults();
          }}
        />
      )}
    </div>
  );
}
