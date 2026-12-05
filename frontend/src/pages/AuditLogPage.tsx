import { useEffect, useState } from 'react';
import { useParams, Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  History,
  Lock,
  ChevronDown,
  ChevronRight,
  User,
  Calendar,
  Filter,
  Terminal,
  Activity,
} from 'lucide-react';
import { auditApi } from '../api/client';
import { AUDIT_ACTION_GROUPS } from '../api/config';
import { formatDateTime, formatId } from '../utils/format';
import type { AuditLog } from '../types';

export default function AuditLogPage() {
  const { sessionId = '' } = useParams<{ sessionId: string }>();
  const [currentPage, setCurrentPage] = useState(1);
  const [actionFilter, setActionFilter] = useState<string>('all');
  const [expandedLogIds, setExpandedLogIds] = useState<Set<string>>(new Set());

  useEffect(() => {
    setCurrentPage(1);
  }, [sessionId]);

  const { data: logsData, isLoading, isFetching } = useQuery({
    queryKey: ['audit-logs', sessionId, currentPage, actionFilter],
    queryFn: () => auditApi.sessionLogs(sessionId, currentPage, actionFilter),
    enabled: Boolean(sessionId),
  });

  const handleActionFilterChange = (nextAction: string) => {
    setActionFilter(nextAction);
    setCurrentPage(1);
  };

  const toggleExpand = (id: string) => {
    setExpandedLogIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const logs = logsData?.items || [];
  const totalPages = Math.max(logsData?.total_pages ?? 0, 1);

  const formatActionVerb = (action: string) => {
    const formatted = action.replace(/_/g, ' ').toUpperCase();
    return formatted;
  };

  const getActionBadgeColor = (action: string) => {
    const act = action.toLowerCase();
    if (act.includes('accept') || act.includes('completed')) return 'bg-green-100 text-green-800 border-green-200';
    if (act.includes('reject') || act.includes('delete') || act.includes('hold_set')) return 'bg-red-100 text-red-800 border-red-200';
    if (act.includes('link') || act.includes('report') || act.includes('ims')) return 'bg-blue-100 text-blue-800 border-blue-200';
    if (act.includes('upload') || act.includes('created')) return 'bg-purple-100 text-purple-800 border-purple-200';
    if (act.includes('match') || act.includes('reopened')) return 'bg-indigo-100 text-indigo-800 border-indigo-200';
    return 'bg-gray-100 text-gray-800 border-gray-200';
  };

  return (
    <div className="max-w-5xl mx-auto space-y-6">
      {/* 1. Immutable Audit Badge Banner */}
      <div className="p-4 bg-slate-900 text-white rounded-xl shadow-md flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="p-2.5 bg-slate-800 rounded-lg text-blue-400 border border-slate-700">
            <Lock className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="font-bold text-sm tracking-wide">Append-only Audit Trail</span>
            </div>
            <p className="text-xs text-slate-300 mt-0.5">
              Uploads, matching runs, review decisions, manual links, sign-offs and report downloads are recorded with user, time and IP. The database rejects edits and deletes of audit rows.
            </p>
          </div>
        </div>
      </div>

      {/* 2. Page Header & Filter */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 pb-4 border-b border-gray-200">
        <div>
          <nav className="flex items-center gap-1.5 text-xs text-gray-500 mb-1">
            <Link to="/dashboard" className="hover:text-blue-600 transition-colors">
              Dashboard
            </Link>
            <span>/</span>
            <Link to={`/sessions/${sessionId}/review`} className="hover:text-blue-600 transition-colors">
              Session
            </Link>
            <span>/</span>
            <span className="text-gray-900 font-bold">Audit Trail</span>
          </nav>
          <h2 className="text-xl font-bold text-gray-900">Session Audit Trail</h2>
          <p className="text-xs text-gray-500 mt-0.5">
            Chronological history of user and system actions on this session
          </p>
        </div>

        {/* Action Type Filter */}
        <div className="flex items-center gap-2">
          <Filter className="w-4 h-4 text-gray-400" />
          <select
            aria-label="Filter audit events by action"
            value={actionFilter}
            onChange={(e) => handleActionFilterChange(e.target.value)}
            className="px-3 py-1.5 text-xs bg-white border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 text-gray-700"
          >
            <option value="all">All Actions</option>
            {AUDIT_ACTION_GROUPS.map((group) => (
              <optgroup key={group.label} label={group.label}>
                {group.options.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
        </div>
      </div>

      {/* 3. Timeline-Style Audit Log View */}
      <div className="bg-white rounded-xl border border-gray-200 p-6 shadow-xs">
        {isLoading ? (
          <div className="space-y-6 animate-pulse">
            {Array.from({ length: 4 }).map((_, i) => (
              <div key={i} className="flex gap-4">
                <div className="w-8 h-8 rounded-full bg-gray-200 shrink-0" />
                <div className="flex-1 space-y-2">
                  <div className="h-4 bg-gray-200 rounded w-1/3" />
                  <div className="h-3 bg-gray-100 rounded w-1/2" />
                </div>
              </div>
            ))}
          </div>
        ) : logs.length === 0 ? (
          <div className="py-16 text-center text-gray-500">
            <History className="w-10 h-10 mx-auto text-gray-300 stroke-1 mb-2" />
            <h4 className="text-sm font-semibold text-gray-700">No audit events recorded</h4>
            <p className="text-xs text-gray-400 mt-1 max-w-sm mx-auto">
              Actions such as file uploads, match engine executions, approvals, and manual links will automatically appear here.
            </p>
          </div>
        ) : (
          <div className="relative pl-6 space-y-8 before:absolute before:left-3 before:top-2 before:bottom-2 before:w-0.5 before:bg-gray-200">
            {logs.map((log: AuditLog) => {
              const isExpanded = expandedLogIds.has(log.id);
              const hasDiff = Boolean(log.old_value || log.new_value);

              return (
                <div key={log.id} className="relative group">
                  {/* Timeline Node dot */}
                  <div className="absolute -left-6 top-1.5 w-6 h-6 rounded-full bg-white border-2 border-blue-600 flex items-center justify-center shadow-xs">
                    <Activity className="w-3 h-3 text-blue-600" />
                  </div>

                  {/* Log Content Card */}
                  <div className="bg-gray-50/70 border border-gray-200 rounded-xl p-4 transition-all hover:bg-gray-50 hover:border-gray-300">
                    <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 pb-2 border-b border-gray-200/60">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className={`text-xs font-bold uppercase px-2.5 py-0.5 rounded-full border ${getActionBadgeColor(log.action)}`}>
                          {formatActionVerb(log.action)}
                        </span>
                        <span className="text-xs font-semibold text-gray-900 flex items-center gap-1">
                          <User className="w-3.5 h-3.5 text-gray-400" />
                          <span>{log.user_email}</span>
                        </span>
                      </div>

                      <div className="text-xs text-gray-500 flex items-center gap-3">
                        <span className="flex items-center gap-1">
                          <Calendar className="w-3.5 h-3.5 text-gray-400" />
                          <span>{formatDateTime(log.created_at)}</span>
                        </span>
                        {log.ip_address && (
                          <span className="font-mono text-[11px] text-gray-400">
                            IP: {log.ip_address}
                          </span>
                        )}
                      </div>
                    </div>

                    <div className="mt-2.5 flex items-center justify-between text-xs text-gray-600">
                      <div className="flex items-center gap-2">
                        <span className="text-gray-400 font-medium">Entity:</span>
                        <span className="font-semibold text-gray-800 uppercase tracking-wide">
                          {log.entity_type}
                        </span>
                        {log.entity_id && (
                          <span className="font-mono text-xs bg-white px-1.5 py-0.5 rounded border text-gray-600">
                            {formatId(log.entity_id, 'LOG')}
                          </span>
                        )}
                      </div>

                      {hasDiff && (
                        <button
                          type="button"
                          onClick={() => toggleExpand(log.id)}
                          className="inline-flex items-center gap-1 text-blue-600 hover:text-blue-800 font-medium"
                        >
                          <span>{isExpanded ? 'Hide Changes' : 'View Changes (Diff)'}</span>
                          {isExpanded ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
                        </button>
                      )}
                    </div>

                    {/* Expandable JSON Diff / Value Inspector */}
                    {isExpanded && hasDiff && (
                      <div className="mt-3 pt-3 border-t border-gray-200 grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                        {/* Old Value */}
                        <div className="bg-white rounded-lg border border-gray-200 p-3 space-y-1">
                          <div className="font-bold text-gray-700 flex items-center gap-1">
                            <Terminal className="w-3.5 h-3.5 text-gray-400" />
                            <span>Previous State (Old)</span>
                          </div>
                          <pre className="font-mono text-[11px] text-gray-600 bg-gray-50 p-2 rounded overflow-x-auto max-h-40">
                            {log.old_value ? JSON.stringify(log.old_value, null, 2) : 'null'}
                          </pre>
                        </div>

                        {/* New Value */}
                        <div className="bg-white rounded-lg border border-blue-200 p-3 space-y-1">
                          <div className="font-bold text-blue-900 flex items-center gap-1">
                            <Terminal className="w-3.5 h-3.5 text-blue-600" />
                            <span>Updated State (New)</span>
                          </div>
                          <pre className="font-mono text-[11px] text-blue-900 bg-blue-50/40 p-2 rounded overflow-x-auto max-h-40">
                            {log.new_value ? JSON.stringify(log.new_value, null, 2) : 'null'}
                          </pre>
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {/* Pagination */}
        {logsData && logsData.total > 0 && (
          <div className="pt-6 mt-6 border-t border-gray-200 flex items-center justify-between text-xs text-gray-600">
            <div>Total recorded events: <strong>{logsData.total}</strong></div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={currentPage <= 1 || isFetching}
                onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
                className="px-3 py-1.5 border rounded hover:bg-gray-50 disabled:opacity-50"
              >
                Previous
              </button>
              <span className="font-mono">
                Page {currentPage} of {totalPages}
              </span>
              <button
                type="button"
                disabled={currentPage >= totalPages || isFetching}
                onClick={() => setCurrentPage((p) => p + 1)}
                className="px-3 py-1.5 border rounded hover:bg-gray-50 disabled:opacity-50"
              >
                Next
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
