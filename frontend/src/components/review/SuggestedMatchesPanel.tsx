import { useEffect, useMemo, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Sparkles, ChevronDown, ChevronRight, Link2, X, ArrowLeftRight } from 'lucide-react';
import clsx from 'clsx';
import { extractErrorMessage, reviewApi } from '../../api/client';
import { reconciliationKeys, useSuggestions } from '../../hooks/useReconciliation';
import { useToast } from '../ui/Toast';
import { formatCurrency, formatDate } from '../../utils/format';
import type { GSTR2BRecordSummary, PRRecordSummary, SuggestedMatch } from '../../types';

interface SuggestedMatchesPanelProps {
  sessionId: string;
  /** Reviewer/Admin on an unlocked session. Viewers only see the suggestions. */
  canAct: boolean;
}

const storageKey = (sessionId: string) => `gst-dismissed-suggestions:${sessionId}`;

function loadDismissed(sessionId: string): Set<string> {
  try {
    return new Set(JSON.parse(sessionStorage.getItem(storageKey(sessionId)) || '[]'));
  } catch {
    return new Set();
  }
}

const pairKey = (s: SuggestedMatch) => `${s.pr_record.id}:${s.gstr2b_record.id}`;

function noteFor(s: SuggestedMatch) {
  return `Linked from suggested match (score ${s.score}): ${s.reasons[0] ?? ''}`.slice(0, 1000);
}

function RecordCell({ label, record }: { label: string; record: PRRecordSummary | GSTR2BRecordSummary }) {
  return (
    <div className="min-w-0">
      <span className="text-[10px] font-bold uppercase tracking-wider text-gray-400">{label}</span>
      <div className="flex items-center gap-1.5">
        <span className="font-mono text-xs font-bold text-gray-900 bg-gray-100 px-1.5 py-0.5 rounded truncate">
          {record.invoice_number}
        </span>
        <span className="text-[11px] text-gray-500">{formatDate(record.invoice_date)}</span>
      </div>
      <div className="text-[11px] text-gray-600 mt-0.5">
        Taxable {formatCurrency(record.taxable_value)} · Tax {formatCurrency(record.total_tax)}
      </div>
    </div>
  );
}

export default function SuggestedMatchesPanel({ sessionId, canAct }: SuggestedMatchesPanelProps) {
  const queryClient = useQueryClient();
  const { success, error } = useToast();
  const { data } = useSuggestions(sessionId);
  const [open, setOpen] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [dismissed, setDismissed] = useState<Set<string>>(() => loadDismissed(sessionId));

  useEffect(() => setDismissed(loadDismissed(sessionId)), [sessionId]);

  const items = useMemo(() => (data?.items ?? []).filter((s) => !dismissed.has(pairKey(s))), [data, dismissed]);
  const high = items.filter((s) => s.confidence === 'high');

  if (items.length === 0) return null;

  const refresh = () => queryClient.invalidateQueries({ queryKey: reconciliationKeys.all });

  const dismiss = (s: SuggestedMatch) => {
    const next = new Set(dismissed).add(pairKey(s));
    setDismissed(next);
    try {
      sessionStorage.setItem(storageKey(sessionId), JSON.stringify([...next]));
    } catch {
      // storage unavailable: dismissal lasts until reload
    }
  };

  const link = async (s: SuggestedMatch) => {
    setBusy(pairKey(s));
    try {
      await reviewApi.manualLink(s.pr_record.id, s.gstr2b_record.id, noteFor(s));
      success(`${s.pr_record.invoice_number} linked with ${s.gstr2b_record.invoice_number}`, 'Records linked');
      refresh();
    } catch (err) {
      error(extractErrorMessage(err).message.replace(/^\[HTTP \d+\]\s*/, ''), 'Could not link');
    } finally {
      setBusy(null);
    }
  };

  const linkAllHigh = async () => {
    if (!window.confirm(`Link all ${high.length} high-confidence suggestions? Each link is recorded in the audit trail and can be reviewed later.`)) return;
    setBusy('all');
    let linked = 0;
    const failures: string[] = [];
    for (const s of high) {
      try {
        await reviewApi.manualLink(s.pr_record.id, s.gstr2b_record.id, noteFor(s));
        linked += 1;
      } catch (err) {
        failures.push(`${s.pr_record.invoice_number}: ${extractErrorMessage(err).message.replace(/^\[HTTP \d+\]\s*/, '')}`);
      }
    }
    setBusy(null);
    refresh();
    if (linked) success(`${linked} suggested match(es) linked.`, 'Records linked');
    if (failures.length) error(failures.slice(0, 3).join('; '), `${failures.length} could not be linked`);
  };

  return (
    <section className="bg-white rounded-xl border border-violet-200 shadow-xs overflow-hidden" aria-label="Suggested matches">
      <div className="px-4 py-3 bg-violet-50/70 border-b border-violet-200 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <button type="button" onClick={() => setOpen((o) => !o)} className="flex items-center gap-2 text-left">
          {open ? <ChevronDown className="w-4 h-4 text-violet-700" /> : <ChevronRight className="w-4 h-4 text-violet-700" />}
          <Sparkles className="w-4 h-4 text-violet-600" />
          <span className="text-sm font-bold text-violet-950">Suggested matches ({items.length})</span>
          <span className="text-xs text-violet-800">
            {high.length} high confidence · unmatched records that look like the same document
          </span>
        </button>
        {canAct && high.length > 0 && (
          <button
            type="button"
            disabled={busy !== null}
            onClick={linkAllHigh}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold text-white bg-violet-600 rounded-lg hover:bg-violet-700 disabled:opacity-50"
          >
            <Link2 className="w-3.5 h-3.5" />
            {busy === 'all' ? 'Linking…' : `Link all high-confidence (${high.length})`}
          </button>
        )}
      </div>

      {open && (
        <ul className="divide-y divide-gray-100">
          {items.map((s) => {
            const key = pairKey(s);
            const hasDiff = Number(s.taxable_diff) !== 0 || Number(s.tax_diff) !== 0;
            return (
              <li key={key} className="px-4 py-3 grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)_minmax(0,1.4fr)_auto] gap-3 items-center">
                <RecordCell label="Purchase Register" record={s.pr_record} />
                <ArrowLeftRight className="w-4 h-4 text-gray-300 hidden lg:block" />
                <RecordCell label="GSTR-2B" record={s.gstr2b_record} />
                <div className="text-[11px] text-gray-600 space-y-0.5">
                  <span
                    className={clsx(
                      'inline-block text-[10px] font-bold uppercase tracking-wider px-1.5 py-0.5 rounded border',
                      s.confidence === 'high'
                        ? 'bg-green-50 text-green-800 border-green-200'
                        : 'bg-amber-50 text-amber-800 border-amber-200'
                    )}
                  >
                    {s.confidence} · {s.score}
                  </span>
                  <ul className="list-disc pl-4">
                    {s.reasons.map((r) => (
                      <li key={r}>{r}</li>
                    ))}
                  </ul>
                  {hasDiff && (
                    <p className="text-amber-800">
                      Difference: taxable {formatCurrency(s.taxable_diff)}, tax {formatCurrency(s.tax_diff)}
                    </p>
                  )}
                </div>
                {canAct ? (
                  <div className="flex lg:flex-col gap-1.5">
                    <button
                      type="button"
                      disabled={busy !== null}
                      onClick={() => link(s)}
                      className="inline-flex items-center justify-center gap-1 px-2.5 py-1.5 text-xs font-semibold text-blue-700 bg-blue-50 border border-blue-200 rounded-lg hover:bg-blue-100 disabled:opacity-50"
                    >
                      <Link2 className="w-3.5 h-3.5" /> {busy === key ? 'Linking…' : 'Link'}
                    </button>
                    <button
                      type="button"
                      disabled={busy !== null}
                      onClick={() => dismiss(s)}
                      className="inline-flex items-center justify-center gap-1 px-2.5 py-1.5 text-xs font-medium text-gray-600 border border-gray-200 rounded-lg hover:bg-gray-50"
                      title="Hide this suggestion (until you close the browser tab)"
                    >
                      <X className="w-3.5 h-3.5" /> Dismiss
                    </button>
                  </div>
                ) : (
                  <span />
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
