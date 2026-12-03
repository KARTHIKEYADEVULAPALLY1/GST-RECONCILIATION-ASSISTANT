import React, { useMemo, useState } from 'react';
import { Navigate } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Archive, Clock, Info, Lock, Trash2, Unlock, AlertTriangle, UserX, X } from 'lucide-react';
import clsx from 'clsx';
import { extractErrorMessage, retentionApi } from '../api/client';
import { useAuthStore } from '../store/authStore';
import { useToast } from '../components/ui/Toast';
import { clientKeys, reconciliationKeys } from '../hooks/useReconciliation';
import { formatDate, formatMonthName, formatNumber } from '../utils/format';
import type { DueDateItem, FormerUserItem, RetentionClient, RetentionSessionItem } from '../types';

function message(err: unknown) {
  return extractErrorMessage(err).message.replace(/^\[HTTP \d+\]\s*/, '');
}

const period = (i: RetentionSessionItem) => `${formatMonthName(i.period_month)} ${i.period_year}`;
const records = (i: RetentionSessionItem) => i.pr_records + i.gstr2b_records + i.match_results;
const years = (months: number) =>
  months === 12 ? '1 year' : months % 12 === 0 ? `${months / 12} years` : months === 1 ? '1 month' : `${months} months`;

const btn = 'px-2.5 py-1 text-xs font-semibold rounded-md border disabled:opacity-50';

function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/60" role="dialog" aria-modal="true" aria-label={title}>
      <div className="bg-white rounded-xl shadow-2xl border border-gray-200 w-full max-w-md overflow-hidden">
        <div className="px-5 py-3 border-b border-gray-200 bg-gray-50 flex items-center justify-between">
          <h3 className="text-sm font-bold text-gray-900">{title}</h3>
          <button type="button" onClick={onClose} aria-label="Close" className="text-gray-400 hover:text-gray-600 p-1 rounded">
            <X className="w-4 h-4" />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

function SessionTable({
  items,
  selectable,
  selected,
  onToggle,
  onToggleAll,
  onHold,
  onRelease,
  busy,
}: {
  items: RetentionSessionItem[];
  selectable: boolean;
  selected: Set<string>;
  onToggle: (id: string) => void;
  onToggleAll: () => void;
  onHold: (item: RetentionSessionItem) => void;
  onRelease: (item: RetentionSessionItem) => void;
  busy: boolean;
}) {
  const deletable = items.filter((i) => i.deletable);
  const allSelected = deletable.length > 0 && deletable.every((i) => selected.has(i.session_id));
  return (
    <div className="overflow-x-auto">
      <table className="min-w-full text-sm">
        <thead className="text-left text-[11px] uppercase tracking-wider text-gray-500 bg-gray-50">
          <tr>
            {selectable && (
              <th className="pl-4 py-2 w-8">
                <input type="checkbox" aria-label="Select all deletable sessions" checked={allSelected}
                  disabled={deletable.length === 0} onChange={onToggleAll} />
              </th>
            )}
            <th className="px-4 py-2">Client</th>
            <th className="px-4 py-2">Tax period</th>
            <th className="px-4 py-2">{selectable ? 'Expired on' : 'Expires on'}</th>
            <th className="px-4 py-2 text-right">Books rows</th>
            <th className="px-4 py-2 text-right">GSTR-2B rows</th>
            <th className="px-4 py-2 text-right">Match results</th>
            <th className="px-4 py-2">Legal hold</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-gray-100">
          {items.map((i) => (
            <tr key={i.session_id} className={clsx(i.legal_hold && 'bg-amber-50/50')}>
              {selectable && (
                <td className="pl-4 py-2.5">
                  <input type="checkbox" aria-label={`Select ${i.client_name} ${period(i)}`}
                    checked={selected.has(i.session_id)} disabled={!i.deletable} onChange={() => onToggle(i.session_id)}
                    title={i.deletable ? '' : 'On legal hold: release the hold before deleting'} />
                </td>
              )}
              <td className="px-4 py-2.5">
                <div className="font-medium text-gray-900">{i.client_name}</div>
                {i.client_gstin && <div className="text-[11px] font-mono text-gray-500">{i.client_gstin}</div>}
              </td>
              <td className="px-4 py-2.5 text-gray-700">{period(i)}</td>
              <td className="px-4 py-2.5 text-gray-700">
                {formatDate(i.expiry_date)}
                <div className="text-[11px] text-gray-500 max-w-[18rem]">{i.expiry_basis}</div>
                {i.hold_disposal_date && (
                  <div className="text-[11px] text-amber-800">Hold released; proceeding disposed of {formatDate(i.hold_disposal_date)}</div>
                )}
              </td>
              <td className="px-4 py-2.5 text-right tabular-nums">{formatNumber(i.pr_records)}</td>
              <td className="px-4 py-2.5 text-right tabular-nums">{formatNumber(i.gstr2b_records)}</td>
              <td className="px-4 py-2.5 text-right tabular-nums">{formatNumber(i.match_results)}</td>
              <td className="px-4 py-2.5">
                {i.legal_hold ? (
                  <div className="flex items-center gap-2">
                    <span className="inline-flex items-center gap-1 text-xs font-semibold text-amber-800" title={i.legal_hold_reason ?? ''}>
                      <Lock className="w-3.5 h-3.5" /> On hold
                    </span>
                    <button type="button" disabled={busy} onClick={() => onRelease(i)}
                      className={clsx(btn, 'text-gray-700 border-gray-300 bg-white hover:bg-gray-50')}>
                      <Unlock className="w-3 h-3 inline -mt-0.5" /> Release
                    </button>
                  </div>
                ) : (
                  <button type="button" disabled={busy} onClick={() => onHold(i)}
                    className={clsx(btn, 'text-amber-800 border-amber-300 bg-white hover:bg-amber-50')}>
                    <Lock className="w-3 h-3 inline -mt-0.5" /> Place hold
                  </button>
                )}
                {i.legal_hold && i.legal_hold_reason && (
                  <div className="text-[11px] text-amber-900 mt-1 max-w-[16rem] truncate" title={i.legal_hold_reason}>
                    {i.legal_hold_reason}
                  </div>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function DueDateRow({ item, onSave, busy }: { item: DueDateItem; onSave: (dueDate: string) => void; busy: boolean }) {
  const [value, setValue] = useState(item.due_date);
  const valid = /^\d{4}-\d{2}-\d{2}$/.test(value) && value >= item.due_date;
  const changed = valid && value !== item.due_date;
  return (
    <tr>
      <td className="px-4 py-2.5 font-medium text-gray-900 whitespace-nowrap">FY {item.financial_year}</td>
      <td className="px-4 py-2.5 text-gray-600 whitespace-nowrap">{formatDate(item.statutory_due_date)}</td>
      <td className="px-4 py-2.5">
        <div className="flex items-center gap-2">
          <input type="date" min={item.due_date} value={value} aria-label={`Annual return due date for FY ${item.financial_year}`}
            onChange={(e) => setValue(e.target.value)}
            className="px-2 py-1 text-sm border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500" />
          <button type="button" disabled={!changed || busy}
            onClick={() => {
              if (window.confirm(`Set the FY ${item.financial_year} annual return due date to ${formatDate(value)}? It can only be moved later afterwards, not back.`)) onSave(value);
            }}
            className={clsx(btn, 'text-white bg-blue-600 border-blue-600 hover:bg-blue-700')}>
            Save
          </button>
          {item.extended && <span className="text-[11px] font-semibold text-blue-700">Extended</span>}
        </div>
        {value && !valid && <p className="text-[11px] text-red-700 mt-1">Can only be moved later than {formatDate(item.due_date)}.</p>}
      </td>
      <td className="px-4 py-2.5 text-right tabular-nums text-gray-600">{formatNumber(item.session_count)}</td>
    </tr>
  );
}

function UserRetentionSetting({ months, onSave, busy }: { months: number; onSave: (months: number) => void; busy: boolean }) {
  const [value, setValue] = useState(String(months));
  const n = Number(value);
  const valid = Number.isInteger(n) && n >= 1 && n <= 120;
  return (
    <div className="flex items-center gap-2">
      <label htmlFor="user-retention" className="text-xs font-semibold text-gray-700">Keep former users' details for</label>
      <input id="user-retention" type="number" min={1} max={120} step={1} value={value} onChange={(e) => setValue(e.target.value)}
        className="w-20 px-2 py-1 text-sm border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500" />
      <span className="text-xs text-gray-500">months after deactivation{valid ? ` (${years(n)})` : ''}</span>
      <button type="button" disabled={!valid || n === months || busy} onClick={() => onSave(n)}
        className={clsx(btn, 'text-white bg-blue-600 border-blue-600 hover:bg-blue-700')}>
        Save
      </button>
    </div>
  );
}

function ClientRetentionRow({ client, onSave, busy }: { client: RetentionClient; onSave: (months: number) => void; busy: boolean }) {
  const [value, setValue] = useState(String(client.retention_months));
  const months = Number(value);
  const valid = Number.isInteger(months) && months >= 1 && months <= 600;
  const changed = valid && months !== client.retention_months;
  return (
    <tr className={clsx(!client.is_active && 'opacity-60')}>
      <td className="px-4 py-2.5">
        <div className="font-medium text-gray-900">{client.name}{!client.is_active && <span className="ml-2 text-[10px] text-gray-500">(archived)</span>}</div>
        {client.gstin && <div className="text-[11px] font-mono text-gray-500">{client.gstin}</div>}
      </td>
      <td className="px-4 py-2.5">
        <div className="flex items-center gap-2">
          <input type="number" min={1} max={600} step={1} value={value} aria-label={`Retention months for ${client.name}`}
            onChange={(e) => setValue(e.target.value)}
            className="w-24 px-2 py-1 text-sm border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500" />
          <span className="text-xs text-gray-500">months{valid ? ` (${years(months)})` : ''}</span>
          <button type="button" disabled={!changed || busy} onClick={() => onSave(months)}
            className={clsx(btn, 'text-white bg-blue-600 border-blue-600 hover:bg-blue-700')}>
            Save
          </button>
        </div>
        {valid && months < 72 && (
          <p className="text-[11px] text-amber-700 mt-1">Shorter than the 72-month GST record-keeping period.</p>
        )}
      </td>
    </tr>
  );
}

export default function RetentionPage() {
  const me = useAuthStore((s) => s.user);
  const isAdmin = me?.role === 'admin';
  const queryClient = useQueryClient();
  const { success, error } = useToast();
  const { data, isLoading } = useQuery({ queryKey: ['retention'], queryFn: retentionApi.overview, enabled: isAdmin });

  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [holdFor, setHoldFor] = useState<RetentionSessionItem | null>(null);
  const [holdReason, setHoldReason] = useState('');
  const [releaseFor, setReleaseFor] = useState<RetentionSessionItem | null>(null);
  const [removeUser, setRemoveUser] = useState<FormerUserItem | null>(null);
  const [removeReason, setRemoveReason] = useState('');
  const [disposalDate, setDisposalDate] = useState('');
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleteReason, setDeleteReason] = useState('Retention period ended');

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ['retention'] });
    queryClient.invalidateQueries({ queryKey: reconciliationKeys.all });
    queryClient.invalidateQueries({ queryKey: clientKeys.all });
  };
  const onError = (title: string) => (err: unknown) => error(message(err), title);

  const autoDelete = useMutation({
    mutationFn: (enabled: boolean) => retentionApi.setAutoDelete(enabled),
    onSuccess: (o) => {
      success(o.auto_delete_expired ? 'Expired sessions not on hold will be deleted by the daily job.' : 'Automatic deletion is off.', 'Saved');
      refresh();
    },
    onError: onError('Could not save'),
  });
  const clientRetention = useMutation({
    mutationFn: (args: { id: string; months: number }) => retentionApi.setClientRetention(args.id, args.months),
    onSuccess: (c) => {
      success(`${c.name}: data kept for ${years(c.retention_months)} after each annual return's due date.`, 'Retention updated');
      refresh();
    },
    onError: onError('Could not save'),
  });
  const hold = useMutation({
    mutationFn: (args: { id: string; reason: string }) => retentionApi.hold(args.id, args.reason),
    onSuccess: (i) => {
      success(`${i.client_name} ${period(i)} won't be deleted until the hold is released.`, 'Legal hold placed');
      setSelected((s) => { const n = new Set(s); n.delete(i.session_id); return n; });
      setHoldFor(null);
      setHoldReason('');
      refresh();
    },
    onError: onError('Could not place hold'),
  });
  const release = useMutation({
    mutationFn: (args: { id: string; disposalDate: string }) => retentionApi.release(args.id, args.disposalDate),
    onSuccess: (i) => {
      success(`${i.client_name} ${period(i)}: kept until ${formatDate(i.expiry_date)}.`, 'Legal hold released');
      setReleaseFor(null);
      setDisposalDate('');
      refresh();
    },
    onError: onError('Could not release hold'),
  });
  const dueDate = useMutation({
    mutationFn: (args: { fy: number; date: string }) => retentionApi.setDueDate(args.fy, args.date),
    onSuccess: (d) => {
      success(`FY ${d.financial_year}: annual return due ${formatDate(d.due_date)}. Expiry dates have been recalculated.`, 'Due date saved');
      refresh();
    },
    onError: onError('Could not save'),
  });
  const userRetention = useMutation({
    mutationFn: (months: number) => retentionApi.setUserRetention(months),
    onSuccess: (o) => {
      success(`Former users' details are kept for ${years(o.user_retention_months)} after deactivation.`, 'Saved');
      refresh();
    },
    onError: onError('Could not save'),
  });
  const anonymise = useMutation({
    mutationFn: (args: { id: string; reason: string }) => retentionApi.anonymiseUser(args.id, args.reason),
    onSuccess: () => {
      success("The former user's name and email have been removed. The audit log keeps a record.", 'Details removed');
      setRemoveUser(null);
      refresh();
      queryClient.invalidateQueries({ queryKey: ['team'] });
    },
    onError: onError('Nothing was removed'),
  });
  const remove = useMutation({
    mutationFn: (args: { ids: string[]; reason: string }) => retentionApi.remove(args.ids, args.reason),
    onSuccess: (r) => {
      success(`${r.sessions} session(s) and ${formatNumber(r.records)} records deleted. The audit log keeps a record of each.`, 'Deleted');
      setSelected(new Set());
      setConfirmDelete(false);
      refresh();
    },
    onError: onError('Nothing was deleted'),
  });

  const expired = useMemo(() => data?.expired ?? [], [data]);
  const chosen = expired.filter((i) => selected.has(i.session_id) && i.deletable);
  const chosenRecords = chosen.reduce((sum, i) => sum + records(i), 0);
  const busy = hold.isPending || release.isPending || remove.isPending || dueDate.isPending || anonymise.isPending;
  const openRelease = (i: RetentionSessionItem) => { setReleaseFor(i); setDisposalDate(''); };

  if (!isAdmin) return <Navigate to="/dashboard" replace />;

  const toggle = (id: string) =>
    setSelected((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const toggleAll = () => {
    const ids = expired.filter((i) => i.deletable).map((i) => i.session_id);
    setSelected((s) => (ids.every((id) => s.has(id)) ? new Set() : new Set(ids)));
  };

  return (
    <div className="max-w-6xl mx-auto space-y-6">
      <div className="pb-4 border-b border-gray-200">
        <h2 className="text-xl font-bold text-gray-900 flex items-center gap-2">
          <Archive className="w-5 h-5 text-blue-600" /> Data retention
        </h2>
        <p className="text-xs text-gray-500 mt-0.5">
          Following Section 36 of the CGST Act, a session is kept for the client's retention period (default 72 months)
          from the due date of the annual return for its financial year (31 December after the year ends, unless extended),
          and at least 12 months after any proceeding about it is disposed of.
          {data && <> Today: {formatDate(data.today)}.</>}
        </p>
      </div>

      {isLoading || !data ? (
        <div className="p-6 text-xs text-gray-500">Loading…</div>
      ) : (
        <>
          {/* Automatic deletion */}
          <div className="bg-white rounded-xl border border-gray-200 p-5 shadow-xs flex flex-col md:flex-row md:items-center justify-between gap-4">
            <div>
              <h3 className="text-sm font-bold text-gray-900">Automatic deletion</h3>
              <p className="text-xs text-gray-500 mt-0.5 max-w-2xl">
                When on, a daily job deletes sessions that are past retention and not on legal hold, removes the details of
                former users past their retention period, and records each one in the audit log. Your server administrator must schedule the job (see the deployment guide).
              </p>
            </div>
            <label className="inline-flex items-center gap-2 text-sm font-semibold text-gray-800 cursor-pointer whitespace-nowrap">
              <input type="checkbox" checked={data.auto_delete_expired} disabled={autoDelete.isPending}
                onChange={(e) => {
                  const on = e.target.checked;
                  if (on && !window.confirm('Turn on automatic deletion? Sessions past retention that are not on legal hold will be permanently deleted every day.')) return;
                  autoDelete.mutate(on);
                }} />
              {data.auto_delete_expired ? 'On' : 'Off'}
            </label>
          </div>

          {/* Past retention */}
          <div className="bg-white rounded-xl border border-gray-200 shadow-xs overflow-hidden">
            <div className="px-5 py-3 border-b border-gray-200 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <h3 className="text-sm font-bold text-gray-900 flex items-center gap-2">
                <AlertTriangle className="w-4 h-4 text-red-600" /> Past retention ({expired.length})
              </h3>
              <button type="button" disabled={chosen.length === 0 || busy} onClick={() => setConfirmDelete(true)}
                className="px-3 py-1.5 text-xs font-semibold text-white bg-red-600 rounded-lg hover:bg-red-700 disabled:opacity-40 inline-flex items-center gap-1.5">
                <Trash2 className="w-3.5 h-3.5" /> Delete selected ({chosen.length})
              </button>
            </div>
            {expired.length === 0 ? (
              <p className="p-5 text-xs text-gray-500">No sessions are past their retention period.</p>
            ) : (
              <SessionTable items={expired} selectable selected={selected} onToggle={toggle} onToggleAll={toggleAll}
                onHold={(i) => setHoldFor(i)} onRelease={openRelease} busy={busy} />
            )}
          </div>

          {/* Expiring soon */}
          <div className="bg-white rounded-xl border border-gray-200 shadow-xs overflow-hidden">
            <div className="px-5 py-3 border-b border-gray-200">
              <h3 className="text-sm font-bold text-gray-900 flex items-center gap-2">
                <Clock className="w-4 h-4 text-amber-600" /> Expiring in the next {data.warning_days} days ({data.expiring.length})
              </h3>
            </div>
            {data.expiring.length === 0 ? (
              <p className="p-5 text-xs text-gray-500">Nothing expires in the next {data.warning_days} days.</p>
            ) : (
              <SessionTable items={data.expiring} selectable={false} selected={selected} onToggle={toggle} onToggleAll={toggleAll}
                onHold={(i) => setHoldFor(i)} onRelease={openRelease} busy={busy} />
            )}
          </div>

          {/* Held, or kept after a proceeding */}
          {data.held.length > 0 && (
            <div className="bg-white rounded-xl border border-gray-200 shadow-xs overflow-hidden">
              <div className="px-5 py-3 border-b border-gray-200">
                <h3 className="text-sm font-bold text-gray-900 flex items-center gap-2">
                  <Lock className="w-4 h-4 text-amber-600" /> Legal holds and released holds ({data.held.length})
                </h3>
                <p className="text-[11px] text-gray-500 mt-0.5">Sessions not due to expire in the next {data.warning_days} days that are on legal hold, or were kept after a proceeding was disposed of.</p>
              </div>
              <SessionTable items={data.held} selectable={false} selected={selected} onToggle={toggle} onToggleAll={toggleAll}
                onHold={(i) => setHoldFor(i)} onRelease={openRelease} busy={busy} />
            </div>
          )}

          {/* Annual return due dates */}
          <div className="bg-white rounded-xl border border-gray-200 shadow-xs overflow-hidden">
            <div className="px-5 py-3 border-b border-gray-200">
              <h3 className="text-sm font-bold text-gray-900">Annual return due dates</h3>
              <p className="text-[11px] text-gray-500 mt-0.5 flex items-start gap-1.5">
                <Info className="w-3.5 h-3.5 shrink-0 mt-px" />
                Retention is counted from these dates. The statutory date is 31 December after the financial year. When the
                government extended it, enter the extended date from the CBIC notification. A date can only be moved later,
                and every change is recorded in the audit log.
              </p>
            </div>
            {data.due_dates.length === 0 ? (
              <p className="p-5 text-xs text-gray-500">No sessions yet.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="min-w-full text-sm">
                  <thead className="text-left text-[11px] uppercase tracking-wider text-gray-500 bg-gray-50">
                    <tr>
                      <th className="px-4 py-2">Financial year</th>
                      <th className="px-4 py-2">Statutory due date</th>
                      <th className="px-4 py-2">Due date used</th>
                      <th className="px-4 py-2 text-right">Sessions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {data.due_dates.map((d) => (
                      <DueDateRow key={`${d.financial_year_start}-${d.due_date}`} item={d} busy={busy}
                        onSave={(date) => dueDate.mutate({ fy: d.financial_year_start, date })} />
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Per-client retention */}
          <div className="bg-white rounded-xl border border-gray-200 shadow-xs overflow-hidden">
            <div className="px-5 py-3 border-b border-gray-200">
              <h3 className="text-sm font-bold text-gray-900">Retention period per client</h3>
              <p className="text-[11px] text-gray-500 mt-0.5 flex items-start gap-1.5">
                <Info className="w-3.5 h-3.5 shrink-0 mt-px" />
                Default {data.default_retention_months} months, counted from the due date of the annual return for each
                financial year, as Section 36 of the CGST Act requires. Check any shorter period with your legal adviser.
              </p>
            </div>
            <table className="min-w-full text-sm">
              <tbody className="divide-y divide-gray-100">
                {data.clients.map((c) => (
                  <ClientRetentionRow key={`${c.id}-${c.retention_months}`} client={c} busy={clientRetention.isPending}
                    onSave={(months) => clientRetention.mutate({ id: c.id, months })} />
                ))}
              </tbody>
            </table>
          </div>

          {/* Former users */}
          <div className="bg-white rounded-xl border border-gray-200 shadow-xs overflow-hidden">
            <div className="px-5 py-3 border-b border-gray-200 space-y-2">
              <h3 className="text-sm font-bold text-gray-900 flex items-center gap-2">
                <UserX className="w-4 h-4 text-gray-600" /> Former users ({data.former_users.length})
              </h3>
              <p className="text-[11px] text-gray-500 flex items-start gap-1.5">
                <Info className="w-3.5 h-3.5 shrink-0 mt-px" />
                Deactivated accounts are kept so their reviews and sign-offs stay traceable. When the period ends, the name and
                email are replaced and the account can no longer be used; the audit log keeps its record of what they did.
                You can remove a person's details earlier, for example on an erasure request. Spent password-reset and
                confirmation links are deleted automatically {data.auth_link_keep_days} days after use or expiry.
              </p>
              <UserRetentionSetting key={data.user_retention_months} months={data.user_retention_months}
                busy={userRetention.isPending} onSave={(m) => userRetention.mutate(m)} />
            </div>
            {data.former_users.length === 0 ? (
              <p className="p-5 text-xs text-gray-500">No deactivated accounts with details still held.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="min-w-full text-sm">
                  <thead className="text-left text-[11px] uppercase tracking-wider text-gray-500 bg-gray-50">
                    <tr>
                      <th className="px-4 py-2">Name</th>
                      <th className="px-4 py-2">Role</th>
                      <th className="px-4 py-2">Deactivated</th>
                      <th className="px-4 py-2">Details kept until</th>
                      <th className="px-4 py-2"></th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {data.former_users.map((u) => (
                      <tr key={u.user_id}>
                        <td className="px-4 py-2.5">
                          <div className="font-medium text-gray-900">{u.full_name}</div>
                          <div className="text-[11px] text-gray-500">{u.email}</div>
                        </td>
                        <td className="px-4 py-2.5 text-gray-700 capitalize">{u.role}</td>
                        <td className="px-4 py-2.5 text-gray-700">{formatDate(u.deactivated_on)}</td>
                        <td className="px-4 py-2.5 text-gray-700">
                          {formatDate(u.remove_after)}
                          {u.due && <span className="ml-2 text-[10px] font-semibold text-red-700 bg-red-50 px-1.5 py-0.5 rounded">Due</span>}
                        </td>
                        <td className="px-4 py-2.5 text-right">
                          <button type="button" disabled={busy}
                            onClick={() => { setRemoveUser(u); setRemoveReason(u.due ? 'User retention period ended' : ''); }}
                            className={clsx(btn, 'text-red-700 border-red-300 bg-white hover:bg-red-50')}>
                            Remove details
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}

      {holdFor && (
        <Modal title="Place legal hold" onClose={() => setHoldFor(null)}>
          <form onSubmit={(e) => { e.preventDefault(); hold.mutate({ id: holdFor.session_id, reason: holdReason }); }}>
            <div className="p-5 space-y-3 text-sm">
              <p className="text-gray-700">
                <span className="font-semibold">{holdFor.client_name}, {period(holdFor)}</span> won't be deleted, by hand or
                automatically, until the hold is released.
              </p>
              <div>
                <label htmlFor="hold-reason" className="text-xs font-semibold text-gray-700 block mb-1">Reason</label>
                <input id="hold-reason" required minLength={3} maxLength={500} autoFocus value={holdReason}
                  onChange={(e) => setHoldReason(e.target.value)} placeholder="e.g. Assessment pending for FY 2019-20"
                  className="w-full px-3 py-2 text-sm border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500" />
              </div>
            </div>
            <div className="px-5 py-3 bg-gray-50 border-t border-gray-200 flex justify-end gap-2">
              <button type="button" onClick={() => setHoldFor(null)} className={clsx(btn, 'text-gray-700 border-gray-300 bg-white')}>Cancel</button>
              <button type="submit" disabled={hold.isPending || holdReason.trim().length < 3}
                className={clsx(btn, 'text-white bg-amber-600 border-amber-600 hover:bg-amber-700')}>
                {hold.isPending ? 'Saving…' : 'Place hold'}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {releaseFor && (
        <Modal title="Release legal hold" onClose={() => setReleaseFor(null)}>
          <form onSubmit={(e) => { e.preventDefault(); release.mutate({ id: releaseFor.session_id, disposalDate }); }}>
            <div className="p-5 space-y-3 text-sm">
              <p className="text-gray-700">
                <span className="font-semibold">{releaseFor.client_name}, {period(releaseFor)}</span>. Section 36 requires the
                records to be kept for at least 12 months after the appeal, revision or other proceeding is finally disposed of.
              </p>
              <div>
                <label htmlFor="disposal-date" className="text-xs font-semibold text-gray-700 block mb-1">Date the proceeding was disposed of</label>
                <input id="disposal-date" type="date" required max={data?.today} autoFocus value={disposalDate}
                  onChange={(e) => setDisposalDate(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500" />
                <p className="text-[11px] text-gray-500 mt-1">
                  The session won't be deleted before its normal expiry ({formatDate(releaseFor.normal_expiry_date)}) or 12 months
                  after this date, whichever is later.
                </p>
              </div>
            </div>
            <div className="px-5 py-3 bg-gray-50 border-t border-gray-200 flex justify-end gap-2">
              <button type="button" onClick={() => setReleaseFor(null)} className={clsx(btn, 'text-gray-700 border-gray-300 bg-white')}>Cancel</button>
              <button type="submit" disabled={release.isPending || !disposalDate || (!!data && disposalDate > data.today)}
                className={clsx(btn, 'text-white bg-blue-600 border-blue-600 hover:bg-blue-700')}>
                {release.isPending ? 'Saving…' : 'Release hold'}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {removeUser && (
        <Modal title="Remove a former user's details" onClose={() => setRemoveUser(null)}>
          <form onSubmit={(e) => { e.preventDefault(); anonymise.mutate({ id: removeUser.user_id, reason: removeReason }); }}>
            <div className="p-5 space-y-3 text-sm">
              <p className="p-3 rounded-lg bg-red-50 border border-red-200 text-red-800 text-xs">
                Replace the name and email of <strong>{removeUser.full_name}</strong> ({removeUser.email}) with
                "Former user", and make the account permanently unusable? It can't be reactivated or undone, except by
                restoring a database backup. Their reviews and sign-offs stay, and the audit log keeps its record.
              </p>
              <div>
                <label htmlFor="remove-reason" className="text-xs font-semibold text-gray-700 block mb-1">Reason (recorded in the audit log)</label>
                <input id="remove-reason" required minLength={3} maxLength={500} autoFocus value={removeReason}
                  onChange={(e) => setRemoveReason(e.target.value)} placeholder="e.g. Erasure request received on 3 Dec 2026"
                  className="w-full px-3 py-2 text-sm border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500" />
              </div>
            </div>
            <div className="px-5 py-3 bg-gray-50 border-t border-gray-200 flex justify-end gap-2">
              <button type="button" onClick={() => setRemoveUser(null)} className={clsx(btn, 'text-gray-700 border-gray-300 bg-white')}>Cancel</button>
              <button type="submit" disabled={anonymise.isPending || removeReason.trim().length < 3}
                className={clsx(btn, 'text-white bg-red-600 border-red-600 hover:bg-red-700')}>
                {anonymise.isPending ? 'Removing…' : 'Remove details'}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {confirmDelete && (
        <Modal title="Delete expired sessions" onClose={() => setConfirmDelete(false)}>
          <form onSubmit={(e) => { e.preventDefault(); remove.mutate({ ids: chosen.map((i) => i.session_id), reason: deleteReason }); }}>
            <div className="p-5 space-y-3 text-sm">
              <p className="p-3 rounded-lg bg-red-50 border border-red-200 text-red-800 text-xs">
                Permanently delete <strong>{chosen.length} session{chosen.length === 1 ? '' : 's'}</strong> and{' '}
                <strong>{formatNumber(chosenRecords)} records</strong> (books rows, GSTR-2B rows and match results)?
                This can't be undone, except by restoring a database backup. The audit log keeps a record of each deletion.
              </p>
              <ul className="text-xs text-gray-700 max-h-32 overflow-y-auto list-disc pl-5">
                {chosen.map((i) => (
                  <li key={i.session_id}>{i.client_name}, {period(i)} ({formatNumber(records(i))} records)</li>
                ))}
              </ul>
              <div>
                <label htmlFor="delete-reason" className="text-xs font-semibold text-gray-700 block mb-1">Reason (recorded in the audit log)</label>
                <input id="delete-reason" required minLength={3} maxLength={500} value={deleteReason}
                  onChange={(e) => setDeleteReason(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500" />
              </div>
            </div>
            <div className="px-5 py-3 bg-gray-50 border-t border-gray-200 flex justify-end gap-2">
              <button type="button" onClick={() => setConfirmDelete(false)} className={clsx(btn, 'text-gray-700 border-gray-300 bg-white')}>Cancel</button>
              <button type="submit" disabled={remove.isPending || deleteReason.trim().length < 3}
                className={clsx(btn, 'text-white bg-red-600 border-red-600 hover:bg-red-700')}>
                {remove.isPending ? 'Deleting…' : `Delete ${chosen.length} session${chosen.length === 1 ? '' : 's'}`}
              </button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}
