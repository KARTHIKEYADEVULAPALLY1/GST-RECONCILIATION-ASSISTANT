import React, { useState, useEffect } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import {
  PlusCircle,
  Search,
  UploadCloud,
  CheckSquare,
  FileSpreadsheet,
  Clock,
  History,
  CheckCircle2,
  AlertTriangle,
  FolderOpen,
  Calendar,
  X,
  Briefcase,
} from 'lucide-react';
import { useSessionsList, useSessionDashboardStats, useCreateSession, useClients } from '../hooks/useReconciliation';
import { usePermissions } from '../hooks/usePermissions';
import { SessionStatusBadge } from '../components/ui/Badge';
import { formatNumber, formatMonthName, formatDate } from '../utils/format';
import type { ReconciliationSession } from '../types';

export default function DashboardPage() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const [isModalOpen, setIsModalOpen] = useState(searchParams.get('action') === 'new');
  const PAGE_SIZE = 20;
  const [searchTerm, setSearchTerm] = useState('');
  const [currentPage, setCurrentPage] = useState(1);
  const clientFilter = searchParams.get('client') || '';

  // Form states for new session modal
  const currentDate = new Date();
  // GST began in July 2017; offer every year from then to next year.
  const yearOptions = Array.from({ length: currentDate.getFullYear() + 1 - 2017 + 1 }, (_, i) => 2017 + i).reverse();
  const [sessionName, setSessionName] = useState('');
  const [clientId, setClientId] = useState<string>(clientFilter);
  const [periodMonth, setPeriodMonth] = useState<number>(currentDate.getMonth() + 1);
  const [periodYear, setPeriodYear] = useState<number>(currentDate.getFullYear());

  // 1. Ensure the `sessions` state variable is always initialized as an empty array
  const [sessions, setSessions] = useState<ReconciliationSession[]>([]);

  const { data: rawSessionsData, isLoading, isFetching } = useSessionsList(
    currentPage,
    PAGE_SIZE,
    clientFilter || undefined,
    searchTerm.trim() || undefined
  );
  const { data: statsData } = useSessionDashboardStats(clientFilter || undefined);
  const { data: clients = [] } = useClients();
  const selectedClient = clients.find((c) => c.id === clientId);
  const filterClientName = clients.find((c) => c.id === clientFilter)?.name;

  // With a single client there is nothing to choose.
  useEffect(() => {
    if (!clientId && clients.length === 1) setClientId(clients[0].id);
  }, [clientId, clients]);

  useEffect(() => {
    setCurrentPage(1);
  }, [clientFilter, searchTerm]);

  const setClientFilter = (id: string) => {
    setCurrentPage(1);
    if (id) searchParams.set('client', id);
    else searchParams.delete('client');
    setSearchParams(searchParams);
  };
  const createSessionMutation = useCreateSession();
  const { canEdit } = usePermissions();

  // 3. Handle API response fallback safely (array, paginated object with items, null, or undefined)
  useEffect(() => {
    if (Array.isArray(rawSessionsData)) {
      setSessions(rawSessionsData);
    } else if (
      rawSessionsData &&
      typeof rawSessionsData === 'object' &&
      'items' in (rawSessionsData as unknown as Record<string, unknown>) &&
      Array.isArray((rawSessionsData as { items: unknown }).items)
    ) {
      setSessions((rawSessionsData as { items: ReconciliationSession[] }).items);
    } else {
      setSessions([]);
    }
  }, [rawSessionsData]);

  const handleOpenModal = () => {
    setIsModalOpen(true);
    if (clientFilter) setClientId(clientFilter);
    searchParams.set('action', 'new');
    setSearchParams(searchParams);
  };

  const handleCloseModal = () => {
    setIsModalOpen(false);
    searchParams.delete('action');
    setSearchParams(searchParams);
  };

  const handleCreateSession = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!clientId) return;
    const name =
      sessionName.trim() ||
      `${selectedClient?.name ?? 'Client'} – ${formatMonthName(periodMonth)} ${periodYear}`;

    try {
      const newSession = await createSessionMutation.mutateAsync({
        client_id: clientId,
        name,
        period_month: periodMonth,
        period_year: periodYear,
      });
      handleCloseModal();
      setSessionName('');
      // Navigate to the newly created session's upload page
      navigate(`/sessions/${newSession.id}/upload`);
    } catch {
      // Handled in mutation toast
    }
  };

  // Aggregate KPIs come from the backend SQL GROUP BY query across all pages, not the current slice.
  const stats = statsData ?? rawSessionsData?.stats ?? null;
  const totalSessions = stats ? stats.total : 0;
  const pendingReview = stats ? stats.review_pending : 0;
  const completedSessions = stats ? stats.completed : 0;
  const inProgressSessions = stats ? stats.ready_to_match : 0;

  const totalMatching = rawSessionsData?.total ?? sessions.length;
  const totalPages = Math.max(rawSessionsData?.total_pages ?? 1, 1);
  const filteredSessions = Array.isArray(sessions) ? sessions : [];

  return (
    <div className="space-y-6 max-w-7xl mx-auto">
      {/* Top Banner / Stat Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {/* Stat 1: Total */}
        <div className="bg-white p-5 rounded-xl border border-gray-200 shadow-xs flex items-center gap-4">
          <div className="w-12 h-12 rounded-xl bg-blue-50 text-blue-600 flex items-center justify-center shrink-0">
            <FolderOpen className="w-6 h-6" />
          </div>
          <div>
            <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider">Total Sessions</p>
            <h3 className="text-2xl font-bold text-gray-900 mt-0.5">{formatNumber(totalSessions)}</h3>
          </div>
        </div>

        {/* Stat 2: Pending Review */}
        <div className="bg-white p-5 rounded-xl border border-gray-200 shadow-xs flex items-center gap-4">
          <div className="w-12 h-12 rounded-xl bg-amber-50 text-amber-600 flex items-center justify-center shrink-0">
            <Clock className="w-6 h-6" />
          </div>
          <div>
            <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider">Pending Review</p>
            <h3 className="text-2xl font-bold text-amber-700 mt-0.5">{formatNumber(pendingReview)}</h3>
          </div>
        </div>

        {/* Stat 3: In Progress / Uploaded */}
        <div className="bg-white p-5 rounded-xl border border-gray-200 shadow-xs flex items-center gap-4">
          <div className="w-12 h-12 rounded-xl bg-indigo-50 text-indigo-600 flex items-center justify-center shrink-0">
            <AlertTriangle className="w-6 h-6" />
          </div>
          <div>
            <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider">Ready to Match</p>
            <h3 className="text-2xl font-bold text-indigo-700 mt-0.5">{formatNumber(inProgressSessions)}</h3>
          </div>
        </div>

        {/* Stat 4: Completed */}
        <div className="bg-white p-5 rounded-xl border border-gray-200 shadow-xs flex items-center gap-4">
          <div className="w-12 h-12 rounded-xl bg-green-50 text-green-600 flex items-center justify-center shrink-0">
            <CheckCircle2 className="w-6 h-6" />
          </div>
          <div>
            <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider">Reconciled</p>
            <h3 className="text-2xl font-bold text-green-700 mt-0.5">{formatNumber(completedSessions)}</h3>
          </div>
        </div>
      </div>

      {/* Main Sessions Section */}
      <div className="bg-white rounded-xl border border-gray-200 shadow-xs overflow-hidden">
        {/* Section Header */}
        <div className="p-5 border-b border-gray-200 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 bg-gray-50/50">
          <div>
            <h2 className="text-base font-bold text-gray-900">Reconciliation Sessions</h2>
            <p className="text-xs text-gray-500 mt-0.5">
              Monthly Input Tax Credit matching cycles between Purchase Books and GSTR-2B
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <select
              aria-label="Filter by client"
              value={clientFilter}
              onChange={(e) => setClientFilter(e.target.value)}
              className="px-3 py-1.5 text-xs bg-white border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 max-w-[14rem]"
            >
              <option value="">All clients</option>
              {clients.map((c) => (
                <option key={c.id} value={c.id}>{c.name}</option>
              ))}
            </select>
            <div className="relative">
              <Search className="w-4 h-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                placeholder="Search sessions..."
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                className="pl-9 pr-3 py-1.5 text-xs bg-white border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 w-52"
              />
            </div>

            {canEdit && (
              <button
                type="button"
                onClick={handleOpenModal}
                className="inline-flex items-center gap-2 px-3.5 py-1.5 bg-blue-600 text-white rounded-lg text-xs font-semibold hover:bg-blue-700 transition-colors shadow-xs"
              >
                <PlusCircle className="w-4 h-4" />
                <span>New Session</span>
              </button>
            )}
          </div>
        </div>

        {/* Sessions Table */}
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-gray-200 text-left text-sm">
            <thead className="bg-gray-50 text-xs font-semibold uppercase tracking-wider text-gray-500 select-none">
              <tr>
                <th className="px-5 py-3">Client / Session</th>
                <th className="px-5 py-3">Period</th>
                <th className="px-5 py-3">Status</th>
                <th className="px-5 py-3 text-center">PR Records</th>
                <th className="px-5 py-3 text-center">GSTR-2B Records</th>
                <th className="px-5 py-3">Created</th>
                <th className="px-5 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-200 bg-white">
              {isLoading ? (
                Array.from({ length: 4 }).map((_, idx) => (
                  <tr key={idx} className="animate-pulse">
                    <td className="px-5 py-4"><div className="h-4 bg-gray-200 rounded w-44" /></td>
                    <td className="px-5 py-4"><div className="h-4 bg-gray-200 rounded w-24" /></td>
                    <td className="px-5 py-4"><div className="h-5 bg-gray-200 rounded-full w-28" /></td>
                    <td className="px-5 py-4 text-center"><div className="h-4 bg-gray-200 rounded w-16 mx-auto" /></td>
                    <td className="px-5 py-4 text-center"><div className="h-4 bg-gray-200 rounded w-16 mx-auto" /></td>
                    <td className="px-5 py-4"><div className="h-4 bg-gray-200 rounded w-24" /></td>
                    <td className="px-5 py-4 text-right"><div className="h-7 bg-gray-200 rounded-lg w-28 ml-auto" /></td>
                  </tr>
                ))
              ) : filteredSessions.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-5 py-12 text-center text-gray-500">
                    <FolderOpen className="w-8 h-8 mx-auto text-gray-300 stroke-1 mb-2" />
                    <p className="text-sm font-medium text-gray-700">
                      {filterClientName ? `No sessions for ${filterClientName} yet` : 'No reconciliation sessions found'}
                    </p>
                    <p className="text-xs text-gray-400 mt-1">
                      {clients.length === 0 ? (
                        <>Start by adding a client on the <Link to="/clients" className="text-blue-600 hover:underline">Clients</Link> page.</>
                      ) : (
                        'Click "New Session" above to start a GST reconciliation.'
                      )}
                    </p>
                  </td>
                </tr>
              ) : (
                filteredSessions.map((session: ReconciliationSession) => (
                  <tr key={session.id} className="hover:bg-gray-50 transition-colors">
                    <td className="px-5 py-4 min-w-[14rem]">
                      <button
                        type="button"
                        onClick={() => setClientFilter(session.client_id)}
                        className="text-left font-semibold text-gray-900 hover:text-blue-700"
                        title="Show only this client's sessions"
                      >
                        {session.client_name}
                      </button>
                      <div className="text-[11px] font-mono text-gray-400">{session.client_gstin || 'GSTIN not set'}</div>
                      <div className="text-xs text-gray-600 mt-0.5" title={`REC-${session.id.slice(0, 8).toUpperCase()}`}>
                        {session.name}
                      </div>
                    </td>

                    <td className="px-5 py-4 whitespace-nowrap">
                      <div className="flex items-center gap-1.5 text-xs text-gray-700 font-medium">
                        <Calendar className="w-3.5 h-3.5 text-blue-600" />
                        <span>{formatMonthName(session.period_month)} {session.period_year}</span>
                      </div>
                    </td>

                    <td className="px-5 py-4 whitespace-nowrap">
                      <SessionStatusBadge status={session.status} />
                    </td>

                    <td className="px-5 py-4 text-center whitespace-nowrap">
                      <span className="font-mono text-xs font-semibold text-gray-800">
                        {session.pr_record_count !== null ? formatNumber(session.pr_record_count) : '—'}
                      </span>
                    </td>

                    <td className="px-5 py-4 text-center whitespace-nowrap">
                      <span className="font-mono text-xs font-semibold text-gray-800">
                        {session.gstr2b_record_count !== null ? formatNumber(session.gstr2b_record_count) : '—'}
                      </span>
                    </td>

                    <td className="px-5 py-4 whitespace-nowrap text-xs text-gray-500">
                      {formatDate(session.created_at)}
                    </td>

                    <td className="px-5 py-4 whitespace-nowrap text-right text-xs">
                      <div className="flex items-center justify-end gap-1.5">
                        {/* Action 1: Upload */}
                        <button
                          type="button"
                          onClick={() => navigate(`/sessions/${session.id}/upload`)}
                          title="Upload Data"
                          className="inline-flex items-center gap-1 px-2.5 py-1 text-gray-700 bg-white border border-gray-300 rounded hover:bg-gray-50 transition-colors"
                        >
                          <UploadCloud className="w-3.5 h-3.5 text-blue-600" />
                          <span>Upload</span>
                        </button>

                        {/* Action 2: Review */}
                        <button
                          type="button"
                          onClick={() => navigate(`/sessions/${session.id}/review`)}
                          title="Reconciliation Review"
                          className="inline-flex items-center gap-1 px-2.5 py-1 text-blue-700 bg-blue-50 border border-blue-200 rounded hover:bg-blue-100 transition-colors font-medium"
                        >
                          <CheckSquare className="w-3.5 h-3.5" />
                          <span>Review</span>
                        </button>

                        {/* Action 3: Reports */}
                        <button
                          type="button"
                          onClick={() => navigate(`/sessions/${session.id}/reports`)}
                          title="Reports"
                          className="p-1 text-gray-500 hover:text-green-700 hover:bg-green-50 rounded transition-colors"
                        >
                          <FileSpreadsheet className="w-4 h-4" />
                        </button>

                        {/* Action 4: Audit */}
                        <button
                          type="button"
                          onClick={() => navigate(`/sessions/${session.id}/audit`)}
                          title="Audit Trail"
                          className="p-1 text-gray-500 hover:text-indigo-700 hover:bg-indigo-50 rounded transition-colors"
                        >
                          <History className="w-4 h-4" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Sessions Pagination */}
        {rawSessionsData && totalMatching > 0 && (
          <div className="px-5 py-3.5 border-t border-gray-200 bg-gray-50/40 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 text-xs text-gray-600">
            <div>
              Showing <strong>{filteredSessions.length}</strong> of <strong>{formatNumber(totalMatching)}</strong> sessions
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={currentPage <= 1 || isFetching}
                onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
                className="px-3 py-1.5 bg-white border border-gray-300 rounded-lg hover:bg-gray-50 disabled:opacity-50"
              >
                Previous
              </button>
              <span className="font-mono px-2">
                Page {currentPage} of {totalPages}
              </span>
              <button
                type="button"
                disabled={currentPage >= totalPages || isFetching}
                onClick={() => setCurrentPage((p) => p + 1)}
                className="px-3 py-1.5 bg-white border border-gray-300 rounded-lg hover:bg-gray-50 disabled:opacity-50"
              >
                Next
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Modal: New Reconciliation Session */}
      {isModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/60 backdrop-blur-xs">
          <div className="bg-white rounded-xl shadow-2xl border border-gray-200 w-full max-w-md overflow-hidden">
            <div className="px-6 py-4 border-b border-gray-200 bg-gray-50 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <PlusCircle className="w-5 h-5 text-blue-600" />
                <h3 className="text-base font-bold text-gray-900">New Reconciliation Session</h3>
              </div>
              <button
                type="button"
                onClick={handleCloseModal}
                className="text-gray-400 hover:text-gray-600 p-1 rounded hover:bg-gray-200/60 transition-colors"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleCreateSession} className="p-6 space-y-4">
              <div>
                <label htmlFor="ns-client" className="block text-xs font-semibold text-gray-700 uppercase tracking-wider mb-1.5">
                  Client
                </label>
                {clients.length === 0 ? (
                  <p className="text-xs text-gray-600 bg-gray-50 border border-gray-200 rounded-lg p-3 flex items-center gap-2">
                    <Briefcase className="w-4 h-4 text-blue-600 shrink-0" />
                    <span>
                      No clients yet.{' '}
                      <Link to="/clients" className="text-blue-600 font-semibold hover:underline">Add a client</Link> first.
                    </span>
                  </p>
                ) : (
                  <select
                    id="ns-client"
                    required
                    value={clientId}
                    onChange={(e) => setClientId(e.target.value)}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm bg-white focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                  >
                    <option value="" disabled>Select a client…</option>
                    {clients.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}{c.gstin ? ` — ${c.gstin}` : ''}
                      </option>
                    ))}
                  </select>
                )}
              </div>

              <div>
                <label htmlFor="ns-name" className="block text-xs font-semibold text-gray-700 uppercase tracking-wider mb-1.5">
                  Session Title <span className="normal-case font-normal text-gray-400">(optional)</span>
                </label>
                <input
                  id="ns-name"
                  type="text"
                  placeholder={`${selectedClient?.name ?? 'Client'} – ${formatMonthName(periodMonth)} ${periodYear}`}
                  value={sessionName}
                  onChange={(e) => setSessionName(e.target.value)}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-gray-700 uppercase tracking-wider mb-1.5">
                    Period Month
                  </label>
                  <select
                    value={periodMonth}
                    onChange={(e) => setPeriodMonth(Number(e.target.value))}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm bg-white focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                  >
                    {Array.from({ length: 12 }, (_, i) => i + 1).map((m) => (
                      <option key={m} value={m}>
                        {formatMonthName(m)}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-gray-700 uppercase tracking-wider mb-1.5">
                    Period Year
                  </label>
                  <select
                    value={periodYear}
                    onChange={(e) => setPeriodYear(Number(e.target.value))}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm bg-white focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                  >
                    {yearOptions.map((yr) => (
                      <option key={yr} value={yr}>
                        {yr}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="pt-3 border-t border-gray-100 flex items-center justify-end gap-3">
                <button
                  type="button"
                  onClick={handleCloseModal}
                  className="px-4 py-2 border border-gray-300 rounded-lg text-xs font-semibold text-gray-700 bg-white hover:bg-gray-50 transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={createSessionMutation.isPending || !clientId}
                  className="px-4 py-2 bg-blue-600 text-white rounded-lg text-xs font-semibold hover:bg-blue-700 disabled:opacity-50 transition-colors shadow-xs"
                >
                  {createSessionMutation.isPending ? 'Creating...' : 'Create Session'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
