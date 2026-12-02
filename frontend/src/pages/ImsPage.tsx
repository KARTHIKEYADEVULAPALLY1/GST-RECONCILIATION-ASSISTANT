import { useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Inbox, Download, Info, AlertTriangle, History, CheckCircle2, Clock } from 'lucide-react';
import clsx from 'clsx';
import { extractErrorMessage, imsApi } from '../api/client';
import { useSession } from '../hooks/useReconciliation';
import { usePermissions } from '../hooks/usePermissions';
import { useToast } from '../components/ui/Toast';
import { formatCurrency, formatDate } from '../utils/format';
import type { ImsAction, ImsItem } from '../types';

type Filter = 'all' | 'reject' | 'pending' | 'accept' | 'not_in_ims';

const ACTION_STYLE: Record<string, string> = {
  accept: 'bg-green-50 text-green-800 border-green-200',
  reject: 'bg-red-50 text-red-800 border-red-200',
  pending: 'bg-amber-50 text-amber-800 border-amber-200',
  not_in_ims: 'bg-gray-100 text-gray-700 border-gray-200',
};
const ACTION_LABEL: Record<string, string> = {
  accept: 'Accept',
  reject: 'Reject',
  pending: 'Keep pending',
  not_in_ims: 'Not in IMS',
};
const SOURCE_LABEL: Record<string, string> = {
  override: 'Your choice',
  reviewer: 'Review decision',
  engine: 'Matching result',
  carry_forward: 'Earlier month',
  reverse_charge: 'Reverse charge',
};

function message(err: unknown) {
  return extractErrorMessage(err).message.replace(/^\[HTTP \d+\]\s*/, '');
}

export default function ImsPage() {
  const { sessionId = '' } = useParams<{ sessionId: string }>();
  const queryClient = useQueryClient();
  const { success, error } = useToast();
  const { data: session } = useSession(sessionId);
  const { canModifySession } = usePermissions(session);
  const [filter, setFilter] = useState<Filter>('all');
  const [busy, setBusy] = useState<string | null>(null);

  const queryKey = ['reconciliation', 'ims', sessionId];
  const { data, isLoading } = useQuery({ queryKey, queryFn: () => imsApi.get(sessionId), enabled: Boolean(sessionId) });
  const items = useMemo(
    () => (data?.items ?? []).filter((i) => filter === 'all' || i.action === filter),
    [data, filter]
  );

  const setAction = async (item: ImsItem, value: string) => {
    const action = value === '' ? null : (value as ImsAction);
    let note: string | undefined;
    if (action && action !== item.recommended_action) {
      const entered = window.prompt('Optional note for the audit trail (why this action?)', item.override_note || '');
      if (entered === null) return; // cancelled
      note = entered;
    }
    setBusy(item.gstr2b_record_id);
    try {
      await imsApi.setAction(item.gstr2b_record_id, action, note);
      success(
        action ? `${item.invoice_number}: ${ACTION_LABEL[action]}` : `${item.invoice_number}: back to the recommendation`,
        'IMS action saved'
      );
      queryClient.invalidateQueries({ queryKey });
    } catch (err) {
      error(message(err), 'Could not save');
    } finally {
      setBusy(null);
    }
  };

  const download = async () => {
    setBusy('download');
    try {
      success(`${await imsApi.download(sessionId)} downloaded.`, 'IMS action list');
    } catch (err) {
      error(message(err), 'Download failed');
    } finally {
      setBusy(null);
    }
  };

  const summary = data?.summary;
  const tabs: { id: Filter; label: string; count?: number }[] = [
    { id: 'all', label: 'All', count: data?.items.length },
    { id: 'reject', label: 'Reject', count: summary?.reject },
    { id: 'pending', label: 'Keep pending', count: summary?.pending },
    { id: 'accept', label: 'Accept', count: summary?.accept },
    { id: 'not_in_ims', label: 'Not in IMS', count: summary?.not_in_ims },
  ];

  return (
    <div className="max-w-7xl mx-auto space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pb-4 border-b border-gray-200">
        <div>
          <nav className="flex items-center gap-1.5 text-xs text-gray-500 mb-1">
            <Link to="/dashboard" className="hover:text-blue-600">Dashboard</Link>
            <span>/</span>
            <Link to={`/sessions/${sessionId}/review`} className="hover:text-blue-600">{session?.name || 'Session'}</Link>
            <span>/</span>
            <span className="text-gray-900 font-bold">IMS actions</span>
          </nav>
          <h2 className="text-xl font-bold text-gray-900 flex items-center gap-2">
            <Inbox className="w-5 h-5 text-blue-600" /> IMS action list
          </h2>
          <p className="text-xs text-gray-600 mt-0.5">
            {data?.client_name && <>Client: <strong>{data.client_name}</strong>{data.client_gstin && <span className="font-mono"> ({data.client_gstin})</span>} · </>}
            Period: <strong>{data?.period_label ?? '—'}</strong>
          </p>
        </div>
        <button
          type="button"
          onClick={download}
          disabled={busy !== null || !data}
          className="inline-flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg text-xs font-semibold hover:bg-blue-700 disabled:opacity-50"
        >
          <Download className="w-4 h-4" /> {busy === 'download' ? 'Preparing…' : 'Download for the portal (.xlsx)'}
        </button>
      </div>

      <div className="p-4 bg-blue-50/70 border border-blue-200 rounded-xl text-xs text-blue-950 flex gap-3">
        <Info className="w-5 h-5 text-blue-600 shrink-0" />
        <ul className="space-y-1 list-disc pl-4">
          <li><strong>Recommendations only.</strong> Nothing is sent to the GST portal; take each action in IMS yourself.</li>
          <li>Records left with <strong>no action</strong> in IMS are treated as <strong>deemed accepted</strong> when GSTR-2B is generated.</li>
          <li>Accepting a record in IMS does not by itself make the ITC eligible; sections 16 and 17 still apply.</li>
          <li>“Pending” may not be available for some credit notes. Check current GSTN advisories for IMS timelines.</li>
        </ul>
      </div>

      {/* Carry-forward */}
      {data && data.carry_forward.length > 0 && (
        <section className="bg-white rounded-xl border border-gray-200 shadow-xs overflow-hidden" aria-label="Carried forward">
          <div className="px-4 py-3 border-b border-gray-200 bg-gray-50 flex items-center gap-2">
            <History className="w-4 h-4 text-indigo-600" />
            <h3 className="text-sm font-bold text-gray-900">Open items from earlier months ({data.carry_forward.length})</h3>
            <span className="text-xs text-gray-500">In the books but not yet in GSTR-2B</span>
          </div>
          <div className="overflow-x-auto">
            <table className="min-w-full text-xs">
              <thead className="text-left text-[10px] uppercase tracking-wider text-gray-500">
                <tr>
                  <th className="px-4 py-2">From</th>
                  <th className="px-4 py-2">Supplier</th>
                  <th className="px-4 py-2">Invoice</th>
                  <th className="px-4 py-2 text-right">Tax</th>
                  <th className="px-4 py-2">Status</th>
                  <th className="px-4 py-2">ITC deadline (s.16(4))</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {data.carry_forward.map((c) => (
                  <tr key={`${c.origin_session_id}-${c.invoice_number}`}>
                    <td className="px-4 py-2 whitespace-nowrap">{c.origin_period}</td>
                    <td className="px-4 py-2">
                      <span className="font-medium text-gray-900">{c.supplier_name || '—'}</span>
                      <span className="block font-mono text-[10px] text-gray-500">{c.supplier_gstin}</span>
                    </td>
                    <td className="px-4 py-2 font-mono">{c.invoice_number} <span className="text-gray-400 font-sans">{formatDate(c.invoice_date)}</span></td>
                    <td className="px-4 py-2 text-right">{formatCurrency(c.total_tax)}</td>
                    <td className="px-4 py-2">
                      {c.status === 'found_this_month' ? (
                        <span className="inline-flex items-center gap-1 text-green-800 bg-green-50 border border-green-200 px-1.5 py-0.5 rounded">
                          <CheckCircle2 className="w-3.5 h-3.5" /> Now in this month’s GSTR-2B
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-amber-800 bg-amber-50 border border-amber-200 px-1.5 py-0.5 rounded">
                          <Clock className="w-3.5 h-3.5" /> Missing for {c.months_outstanding} month{c.months_outstanding === 1 ? '' : 's'}
                        </span>
                      )}
                    </td>
                    <td className={clsx('px-4 py-2 whitespace-nowrap', c.deadline_status === 'passed' ? 'text-red-700 font-semibold' : c.deadline_status === 'due_soon' ? 'text-amber-700 font-semibold' : 'text-gray-700')}>
                      {formatDate(c.itc_deadline)}{' '}
                      <span className="font-normal">
                        ({c.deadline_status === 'passed' ? `passed ${Math.abs(c.days_to_deadline)} days ago` : `${c.days_to_deadline} days left`})
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="px-4 py-2 text-[11px] text-gray-500 border-t border-gray-100">
            Deadline: 30 November after the end of the invoice’s financial year, or the annual return date if earlier.
          </p>
        </section>
      )}

      {/* Action list */}
      <section className="bg-white rounded-xl border border-gray-200 shadow-xs overflow-hidden" aria-label="IMS actions">
        <div className="p-3 border-b border-gray-200 flex flex-wrap gap-1 bg-gray-50">
          {tabs.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setFilter(t.id)}
              className={clsx(
                'px-3 py-1.5 text-xs font-semibold rounded-md flex items-center gap-1.5',
                filter === t.id ? 'bg-white text-blue-700 shadow-xs border border-gray-200' : 'text-gray-600 hover:text-gray-900'
              )}
            >
              {t.label}
              {t.count !== undefined && <span className="text-[10px] bg-gray-200 text-gray-700 px-1.5 rounded-full">{t.count}</span>}
            </button>
          ))}
        </div>

        {isLoading ? (
          <p className="p-6 text-xs text-gray-500">Loading…</p>
        ) : !data || data.items.length === 0 ? (
          <p className="p-6 text-sm text-gray-600">No GSTR-2B records yet. Upload the GSTR-2B and run matching first.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full text-xs">
              <thead className="text-left text-[10px] uppercase tracking-wider text-gray-500">
                <tr>
                  <th className="px-4 py-2">Supplier</th>
                  <th className="px-4 py-2">Document</th>
                  <th className="px-4 py-2 text-right">Taxable / Tax</th>
                  <th className="px-4 py-2">IMS action</th>
                  <th className="px-4 py-2">Why</th>
                  {canModifySession && <th className="px-4 py-2">Change</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {items.map((i) => (
                  <tr key={i.gstr2b_record_id} className="align-top">
                    <td className="px-4 py-2.5">
                      <span className="font-medium text-gray-900">{i.supplier_name || '—'}</span>
                      <span className="block font-mono text-[10px] text-gray-500">{i.supplier_gstin}</span>
                    </td>
                    <td className="px-4 py-2.5">
                      <span className="font-mono font-semibold">{i.invoice_number}</span>
                      <span className="block text-gray-500">{formatDate(i.invoice_date)}{i.document_type ? ` · ${i.document_type}` : ''}</span>
                    </td>
                    <td className="px-4 py-2.5 text-right whitespace-nowrap">
                      {formatCurrency(i.taxable_value)}
                      <span className="block text-gray-500">{formatCurrency(i.total_tax)}</span>
                    </td>
                    <td className="px-4 py-2.5 whitespace-nowrap">
                      <span className={clsx('inline-block font-bold px-2 py-0.5 rounded border', ACTION_STYLE[i.action])}>
                        {ACTION_LABEL[i.action]}
                      </span>
                      <span className="block text-[10px] text-gray-500 mt-0.5">{SOURCE_LABEL[i.source]}</span>
                    </td>
                    <td className="px-4 py-2.5 text-gray-700 max-w-md">
                      {i.reason}
                      {i.warnings.filter((w) => !w.startsWith('Accepting in IMS')).map((w) => (
                        <span key={w} className="flex items-start gap-1 text-amber-800 mt-0.5">
                          <AlertTriangle className="w-3 h-3 mt-0.5 shrink-0" /> {w}
                        </span>
                      ))}
                    </td>
                    {canModifySession && (
                      <td className="px-4 py-2.5">
                        {i.reverse_charge ? (
                          <span className="text-gray-400">—</span>
                        ) : (
                          <select
                            aria-label={`IMS action for ${i.invoice_number}`}
                            value={i.override_action ?? ''}
                            disabled={busy !== null}
                            onChange={(e) => setAction(i, e.target.value)}
                            className="text-xs border border-gray-300 rounded-md px-2 py-1"
                          >
                            <option value="">Recommended ({ACTION_LABEL[i.recommended_action]})</option>
                            <option value="accept">Accept</option>
                            <option value="reject">Reject</option>
                            <option value="pending">Keep pending</option>
                          </select>
                        )}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
