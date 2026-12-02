import { Fragment, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Send, Download, Copy, ChevronDown, ChevronRight, CheckCircle2 } from 'lucide-react';
import { extractErrorMessage, reportsApi } from '../../api/client';
import { useToast } from '../ui/Toast';
import { formatCurrency, formatDate } from '../../utils/format';
import type { SupplierFollowUp } from '../../types';

const KIND_LABEL: Record<string, string> = {
  missing_in_2b: 'Not in GSTR-2B',
  value_mismatch: 'Different values',
  not_in_books: 'Not in our books',
};

async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // Fallback for browsers without clipboard permission (e.g. plain http on a LAN IP).
    const area = document.createElement('textarea');
    area.value = text;
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand('copy');
    area.remove();
    return ok;
  }
}

export default function SupplierFollowUpSection({ sessionId }: { sessionId: string }) {
  const { success, error } = useToast();
  const [expanded, setExpanded] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const { data, isLoading } = useQuery({
    queryKey: ['reconciliation', 'supplier-followups', sessionId],
    queryFn: () => reportsApi.supplierFollowUps(sessionId),
    enabled: Boolean(sessionId),
  });
  const suppliers = data?.suppliers ?? [];

  const download = async (gstin?: string) => {
    setBusy(gstin ?? 'all');
    try {
      const name = await reportsApi.downloadSupplierFollowUps(sessionId, gstin);
      success(`${name} downloaded.`, 'Follow-up ready');
    } catch (err) {
      error(extractErrorMessage(err).message.replace(/^\[HTTP \d+\]\s*/, ''), 'Download failed');
    } finally {
      setBusy(null);
    }
  };

  const copyEmail = async (s: SupplierFollowUp) => {
    const ok = await copyText(`Subject: ${s.email_subject}\n\n${s.email_body}`);
    if (ok) success(`Email text for ${s.supplier_name || s.supplier_gstin} copied. Paste it into your email.`, 'Copied');
    else error('Your browser blocked copying. Open the row and copy the text manually.', 'Could not copy');
  };

  return (
    <div className="bg-white rounded-xl border border-gray-200 p-6 shadow-xs space-y-4" aria-label="Supplier follow-up">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-gray-100">
        <div>
          <h3 className="text-base font-bold text-gray-900 flex items-center gap-2">
            <Send className="w-4 h-4 text-blue-600" /> Supplier follow-up
          </h3>
          <p className="text-xs text-gray-500 mt-0.5">
            What to ask each supplier: invoices missing from GSTR-2B, reported with different values, or not in the
            books. Items a reviewer accepted are left out.
          </p>
        </div>
        {suppliers.length > 0 && (
          <button
            type="button"
            disabled={busy !== null}
            onClick={() => download()}
            className="inline-flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg text-xs font-semibold hover:bg-blue-700 disabled:opacity-50 whitespace-nowrap"
          >
            <Download className="w-4 h-4" />
            {busy === 'all' ? 'Preparing…' : `Download all (${suppliers.length} supplier${suppliers.length > 1 ? 's' : ''})`}
          </button>
        )}
      </div>

      {isLoading ? (
        <p className="text-xs text-gray-500">Loading…</p>
      ) : suppliers.length === 0 ? (
        <p className="text-sm text-gray-600 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 text-green-600" />
          Nothing to follow up: every document is matched or has been accepted by a reviewer.
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="min-w-full text-sm">
            <thead className="text-left text-[11px] uppercase tracking-wider text-gray-500">
              <tr>
                <th className="px-3 py-2">Supplier</th>
                <th className="px-3 py-2 text-center">Not in GSTR-2B</th>
                <th className="px-3 py-2 text-center">Different values</th>
                <th className="px-3 py-2 text-center">Not in our books</th>
                <th className="px-3 py-2 text-right">Tax at stake</th>
                <th className="px-3 py-2 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {suppliers.map((s) => {
                const open = expanded === s.supplier_gstin;
                return (
                  <Fragment key={s.supplier_gstin}>
                    <tr>
                      <td className="px-3 py-2.5">
                        <button
                          type="button"
                          onClick={() => setExpanded(open ? null : s.supplier_gstin)}
                          className="flex items-start gap-1.5 text-left"
                          aria-expanded={open}
                        >
                          {open ? <ChevronDown className="w-4 h-4 mt-0.5 text-blue-600" /> : <ChevronRight className="w-4 h-4 mt-0.5 text-gray-400" />}
                          <span>
                            <span className="font-semibold text-gray-900 block">{s.supplier_name || 'Unnamed supplier'}</span>
                            <span className="font-mono text-[11px] text-gray-500">{s.supplier_gstin}</span>
                          </span>
                        </button>
                      </td>
                      <td className="px-3 py-2.5 text-center font-semibold text-red-700">{s.missing_in_2b || '—'}</td>
                      <td className="px-3 py-2.5 text-center font-semibold text-amber-700">{s.value_mismatch || '—'}</td>
                      <td className="px-3 py-2.5 text-center font-semibold text-purple-700">{s.not_in_books || '—'}</td>
                      <td className="px-3 py-2.5 text-right font-mono text-xs">{formatCurrency(s.tax_at_stake)}</td>
                      <td className="px-3 py-2.5">
                        <div className="flex justify-end gap-1.5 text-xs">
                          <button
                            type="button"
                            onClick={() => copyEmail(s)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-gray-300 bg-white text-gray-700 hover:bg-gray-50"
                            title="Copy a ready-to-send email to this supplier"
                          >
                            <Copy className="w-3.5 h-3.5" /> Copy email
                          </button>
                          <button
                            type="button"
                            disabled={busy !== null}
                            onClick={() => download(s.supplier_gstin)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-blue-200 bg-blue-50 text-blue-700 hover:bg-blue-100 disabled:opacity-50"
                            title="Download this supplier's statement (.xlsx)"
                          >
                            <Download className="w-3.5 h-3.5" /> {busy === s.supplier_gstin ? '…' : 'Sheet'}
                          </button>
                        </div>
                      </td>
                    </tr>
                    {open && (
                      <tr>
                        <td colSpan={6} className="px-3 pb-4 bg-gray-50/70">
                          <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 pt-3">
                            <div className="overflow-x-auto">
                              <table className="min-w-full text-xs bg-white border border-gray-200 rounded">
                                <thead className="text-left text-[10px] uppercase tracking-wider text-gray-500 bg-gray-50">
                                  <tr>
                                    <th className="px-2 py-1.5">Issue</th>
                                    <th className="px-2 py-1.5">Invoice</th>
                                    <th className="px-2 py-1.5">Date</th>
                                    <th className="px-2 py-1.5 text-right">Our tax</th>
                                    <th className="px-2 py-1.5 text-right">2B tax</th>
                                    <th className="px-2 py-1.5">Review</th>
                                  </tr>
                                </thead>
                                <tbody className="divide-y divide-gray-100">
                                  {s.items.map((i, idx) => (
                                    <tr key={`${i.kind}-${i.invoice_number}-${idx}`}>
                                      <td className="px-2 py-1.5">{KIND_LABEL[i.kind]}</td>
                                      <td className="px-2 py-1.5 font-mono">
                                        {i.invoice_number}
                                        {i.reported_invoice_number && <span className="text-gray-400"> (2B: {i.reported_invoice_number})</span>}
                                      </td>
                                      <td className="px-2 py-1.5">{formatDate(i.invoice_date)}</td>
                                      <td className="px-2 py-1.5 text-right">{i.our_tax !== null ? formatCurrency(i.our_tax) : '—'}</td>
                                      <td className="px-2 py-1.5 text-right">{i.reported_tax !== null ? formatCurrency(i.reported_tax) : '—'}</td>
                                      <td className="px-2 py-1.5 capitalize">{i.review_status}</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                            <div>
                              <label className="text-[11px] font-semibold text-gray-600 block mb-1" htmlFor={`email-${s.supplier_gstin}`}>
                                Email text (edit before sending if needed)
                              </label>
                              <textarea
                                id={`email-${s.supplier_gstin}`}
                                readOnly
                                value={`Subject: ${s.email_subject}\n\n${s.email_body}`}
                                rows={12}
                                className="w-full text-xs font-mono border border-gray-300 rounded-lg p-2 bg-white"
                                onFocus={(e) => e.currentTarget.select()}
                              />
                            </div>
                          </div>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
