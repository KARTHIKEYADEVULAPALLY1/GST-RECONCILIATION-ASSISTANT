import { useState } from 'react';
import { useParams, Link } from 'react-router-dom';
import {
  Download,
  AlertTriangle,
  Calendar,
  Sparkles,
  Layers,
  ShieldCheck,
} from 'lucide-react';
import { useSession, useSessionSummary } from '../hooks/useReconciliation';
import { reportsApi } from '../api/client';
import SupplierFollowUpSection from '../components/reports/SupplierFollowUpSection';
import { useToast } from '../components/ui/Toast';
import { formatCurrency, formatMonthName, formatNumber } from '../utils/format';
import type { ReportSection as ReportSectionId } from '../types';

interface ReportSection {
  id: ReportSectionId;
  label: string;
  description: string;
  sheetColor: string;
}

const REPORT_SECTIONS: ReportSection[] = [
  {
    id: 'matched',
    label: 'Matched Documents',
    description: 'GSTIN, document type, number and amounts agree exactly or within the chosen round-off tolerance.',
    sheetColor: 'bg-green-100 text-green-800 border-green-200',
  },
  {
    id: 'mismatches',
    label: 'Amount / Tax Mismatches',
    description: 'Same document in both sources but taxable value, tax head (IGST vs CGST+SGST) or cess differs.',
    sheetColor: 'bg-amber-100 text-amber-800 border-amber-200',
  },
  {
    id: 'pr_only',
    label: 'In Purchase Register, not in GSTR-2B',
    description: 'Recorded in the books but not reported by the supplier for this period — follow up with the supplier before claiming credit.',
    sheetColor: 'bg-red-100 text-red-800 border-red-200',
  },
  {
    id: 'gstr2b_only',
    label: 'In GSTR-2B, not in Purchase Register',
    description: 'Reported by suppliers but not found in the books — check for unrecorded purchases or other-period entries.',
    sheetColor: 'bg-purple-100 text-purple-800 border-purple-200',
  },
  {
    id: 'duplicates',
    label: 'Duplicate Documents',
    description: 'The same supplier GSTIN, document type and number appears more than once in one source.',
    sheetColor: 'bg-gray-100 text-gray-800 border-gray-200',
  },
  {
    id: 'audit_log',
    label: 'Reviewer Actions',
    description: 'Every accepted, rejected or manually linked record with reviewer notes and timestamps.',
    sheetColor: 'bg-blue-100 text-blue-800 border-blue-200',
  },
];

export default function ReportsPage() {
  const { sessionId = '' } = useParams<{ sessionId: string }>();
  const { toast, error } = useToast();

  const { data: session } = useSession(sessionId);
  const { data: summary } = useSessionSummary(sessionId);

  const [selectedSections, setSelectedSections] = useState<ReportSectionId[]>(
    REPORT_SECTIONS.map((s) => s.id)
  );
  const [isGenerating, setIsGenerating] = useState(false);

  const toggleSection = (id: ReportSectionId) => {
    setSelectedSections((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const selectAll = () => setSelectedSections(REPORT_SECTIONS.map((s) => s.id));
  const deselectAll = () => setSelectedSections([]);

  const handleGenerate = async () => {
    setIsGenerating(true);
    try {
      const filename = await reportsApi.download(sessionId, selectedSections);
      toast(`${filename} downloaded (reflects all review decisions so far).`, 'success', 'Report Ready');
    } catch (err: any) {
      error(err.message || 'Failed to generate report workbook', 'Generation Error');
    } finally {
      setIsGenerating(false);
    }
  };

  return (
    <div className="max-w-5xl mx-auto space-y-6">
      {/* Legal Disclaimer */}
      <div className="p-4 bg-amber-50 border-l-4 border-amber-500 rounded-r-xl shadow-xs flex items-start gap-3">
        <AlertTriangle className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
        <div className="text-xs text-amber-900 leading-relaxed">
          <span className="font-bold uppercase tracking-wider block text-[11px] text-amber-800 mb-0.5">
            Professional Judgement Required
          </span>
          This report supports reconciliation work only. It is not a determination of Input Tax Credit eligibility, which depends on conditions beyond data matching.
        </div>
      </div>

      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 pb-4 border-b border-gray-200">
        <div>
          <nav className="flex items-center gap-1.5 text-xs text-gray-500 mb-1">
            <Link to="/dashboard" className="hover:text-blue-600 transition-colors">
              Dashboard
            </Link>
            <span>/</span>
            <Link to={`/sessions/${sessionId}/review`} className="hover:text-blue-600 transition-colors">
              {session?.name || 'Session'}
            </Link>
            <span>/</span>
            <span className="text-gray-900 font-bold">Reports</span>
          </nav>
          <h2 className="text-xl font-bold text-gray-900">
            Export Reconciliation Report (.xlsx)
          </h2>
          <p className="text-xs text-gray-500 mt-0.5">
            Multi-tab Excel workbook for working papers and client follow-up
          </p>
        </div>

        <div className="flex items-center gap-2 text-xs text-gray-600 bg-white px-3 py-2 rounded-lg border border-gray-200 shadow-xs">
          <Calendar className="w-4 h-4 text-blue-600" />
          <span>
            {session?.client_name && (
              <>
                Client: <strong>{session.client_name}</strong>
                {session.client_gstin && <span className="font-mono text-gray-500"> ({session.client_gstin})</span>}
                <span className="text-gray-300 mx-1">|</span>
              </>
            )}
            Period: <strong>{session ? `${formatMonthName(session.period_month)} ${session.period_year}` : '—'}</strong>
          </span>
        </div>
      </div>

      {/* Color-code Callout Note */}
      <div className="p-4 bg-blue-50/70 border border-blue-200 rounded-xl text-xs text-blue-900 flex items-start gap-3">
        <Sparkles className="w-5 h-5 text-blue-600 shrink-0 mt-0.5" />
        <div>
          <p className="font-semibold text-blue-950">What the workbook contains</p>
          <p className="mt-0.5 text-blue-800 leading-relaxed">
            A Summary sheet (counts, tax totals, tolerance, preparer) and an All Records sheet are always included, plus the
            tabs selected below. Rows are colour-coded by category, with IGST / CGST / SGST / Cess per source, filters and frozen headers.
          </p>
        </div>
      </div>

      {/* Section Selection Card */}
      <div className="bg-white rounded-xl border border-gray-200 p-6 shadow-xs space-y-6">
        <div className="flex items-center justify-between pb-3 border-b border-gray-100">
          <div>
            <h3 className="text-base font-bold text-gray-900">Configure Workbook Sheets</h3>
            <p className="text-xs text-gray-500 mt-0.5">
              Choose the additional tabs to include (Summary and All Records are always included)
            </p>
          </div>

          <div className="flex items-center gap-2 text-xs">
            <button
              type="button"
              onClick={selectAll}
              className="text-blue-600 hover:text-blue-800 font-medium"
            >
              Select All
            </button>
            <span className="text-gray-300">|</span>
            <button
              type="button"
              onClick={deselectAll}
              className="text-gray-500 hover:text-gray-700"
            >
              Deselect All
            </button>
          </div>
        </div>

        <div className="space-y-3">
          {REPORT_SECTIONS.map((sec) => {
            const isChecked = selectedSections.includes(sec.id);
            return (
              <div
                key={sec.id}
                onClick={() => toggleSection(sec.id)}
                className={`p-4 rounded-xl border transition-colors cursor-pointer flex items-start gap-3 ${
                  isChecked
                    ? 'border-blue-300 bg-blue-50/30'
                    : 'border-gray-200 hover:bg-gray-50 bg-white'
                }`}
              >
                <input
                  type="checkbox"
                  checked={isChecked}
                  onChange={() => {}} // handled by parent div onClick
                  className="w-4 h-4 text-blue-600 rounded border-gray-300 mt-1 focus:ring-blue-500"
                />

                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-sm font-bold text-gray-900">{sec.label}</span>
                    <span className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border ${sec.sheetColor}`}>
                      Sheet Tab
                    </span>
                  </div>
                  <p className="text-xs text-gray-500 mt-1 leading-relaxed">{sec.description}</p>
                </div>
              </div>
            );
          })}
        </div>

        {/* Generate / Download Controls */}
        <div className="pt-4 border-t border-gray-100 flex flex-col sm:flex-row items-center justify-between gap-4">
          <div className="flex items-center gap-2 text-xs text-gray-500">
            <Layers className="w-4 h-4 text-gray-400" />
            <span>
              <strong>{selectedSections.length + 2}</strong> sheets (Summary + All Records + {selectedSections.length} selected)
            </span>
          </div>

          <div className="flex items-center gap-3 w-full sm:w-auto">
            <button
              type="button"
              disabled={isGenerating}
              onClick={handleGenerate}
              className="flex-1 sm:flex-initial inline-flex items-center justify-center gap-2 px-5 py-2.5 bg-blue-600 text-white rounded-lg text-xs font-semibold hover:bg-blue-700 disabled:opacity-50 transition-colors shadow-xs"
            >
              {isGenerating ? (
                <>
                  <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                  <span>Preparing workbook...</span>
                </>
              ) : (
                <>
                  <Download className="w-4 h-4" />
                  <span>Generate &amp; Download .xlsx</span>
                </>
              )}
            </button>


          </div>
        </div>
      </div>

      {/* Per-supplier statements and email text */}
      <SupplierFollowUpSection sessionId={sessionId} />

      {/* Exposure summary */}
      <div className="bg-white rounded-xl border border-gray-200 p-6 shadow-xs space-y-4">
        <h4 className="text-sm font-bold text-gray-900 flex items-center gap-2">
          <ShieldCheck className="w-4 h-4 text-blue-600" />
          <span>Reconciliation Snapshot</span>
        </h4>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs">
          <div className="p-3 bg-gray-50 rounded-lg border border-gray-200">
            <span className="text-gray-500 block">Matched documents</span>
            <span className="text-base font-bold text-green-700 mt-1 block">
              {formatNumber(summary?.matched)} records
            </span>
            <span className="text-[11px] text-gray-400 mt-0.5 block">
              Tax as per PR {formatCurrency(summary?.pr_total_tax)} · GSTR-2B {formatCurrency(summary?.gstr2b_total_tax)}
            </span>
          </div>

          <div className="p-3 bg-gray-50 rounded-lg border border-gray-200">
            <span className="text-gray-500 block">In PR, not in GSTR-2B</span>
            <span className="text-base font-bold text-red-700 mt-1 block">
              {formatNumber(summary?.pr_only)} records
            </span>
            <span className="text-[11px] text-gray-400 mt-0.5 block">
              Tax involved {formatCurrency(summary?.pr_only_tax)} — follow up with suppliers
            </span>
          </div>

          <div className="p-3 bg-gray-50 rounded-lg border border-gray-200">
            <span className="text-gray-500 block">In GSTR-2B, not in PR</span>
            <span className="text-base font-bold text-amber-700 mt-1 block">
              {formatNumber(summary?.gstr2b_only)} records
            </span>
            <span className="text-[11px] text-gray-400 mt-0.5 block">
              Tax involved {formatCurrency(summary?.gstr2b_only_tax)} — verify whether recorded in books
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}
