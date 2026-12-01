import { useState } from 'react';
import { useParams, Link } from 'react-router-dom';
import {
  FileSpreadsheet,
  Download,
  AlertTriangle,
  Calendar,
  Sparkles,
  Layers,
  ShieldCheck,
} from 'lucide-react';
import { useSession, useSessionSummary } from '../hooks/useReconciliation';
import { reportsApi } from '../api/client';
import { useToast } from '../components/ui/Toast';
import { formatMonthName, formatNumber } from '../utils/format';

interface ReportSection {
  id: string;
  label: string;
  description: string;
  sheetColor: string;
}

const REPORT_SECTIONS: ReportSection[] = [
  {
    id: 'executive_summary',
    label: 'Executive Summary & ITC Reconciliation Statement',
    description: 'High-level ITC summary statement formatted for CA audit files and management review.',
    sheetColor: 'bg-blue-100 text-blue-800 border-blue-200',
  },
  {
    id: 'matched',
    label: 'Matched Invoices (Eligible for Immediate Credit)',
    description: 'Invoices where GSTIN, invoice number, and tax amounts match perfectly or within round-off tolerance.',
    sheetColor: 'bg-green-100 text-green-800 border-green-200',
  },
  {
    id: 'mismatches',
    label: 'Tax & Value Discrepancies (Amount/Tax Mismatch)',
    description: 'Invoices with differential taxable or tax amounts requiring supplier credit note or debit note.',
    sheetColor: 'bg-amber-100 text-amber-800 border-amber-200',
  },
  {
    id: 'pr_only',
    label: 'Purchase Register Only (Supplier Default / Missing GSTR-1)',
    description: 'Invoices in your books missing from GSTR-2B. ITC cannot be claimed under Section 16(2)(aa).',
    sheetColor: 'bg-red-100 text-red-800 border-red-200',
  },
  {
    id: 'gstr2b_only',
    label: 'GSTR-2B Only (Unclaimed Invoices in GST Portal)',
    description: 'Invoices appearing in GSTR-2B but missing from internal accounts. Potential unclaimed credit.',
    sheetColor: 'bg-purple-100 text-purple-800 border-purple-200',
  },
  {
    id: 'audit_log',
    label: 'Reviewer Action Log & Manual Link Adjustments',
    description: 'Complete record of manual linkages, approvals, and reviewer notes with timestamps.',
    sheetColor: 'bg-gray-100 text-gray-800 border-gray-200',
  },
];

export default function ReportsPage() {
  const { sessionId = '' } = useParams<{ sessionId: string }>();
  const { toast, error } = useToast();

  const { data: session } = useSession(sessionId);
  const { data: summary } = useSessionSummary(sessionId);

  const [selectedSections, setSelectedSections] = useState<string[]>(
    REPORT_SECTIONS.map((s) => s.id)
  );
  const [isGenerating, setIsGenerating] = useState(false);
  const [downloadReady, setDownloadReady] = useState(false);

  const toggleSection = (id: string) => {
    setSelectedSections((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const selectAll = () => setSelectedSections(REPORT_SECTIONS.map((s) => s.id));
  const deselectAll = () => setSelectedSections([]);

  const handleGenerate = async () => {
    if (selectedSections.length === 0) {
      error('Please select at least one report section to include', 'Selection Required');
      return;
    }

    setIsGenerating(true);
    try {
      await reportsApi.generate(sessionId, selectedSections);
      setDownloadReady(true);
      toast('Excel Reconciliation Report generated successfully!', 'success', 'Report Ready');
    } catch (err: any) {
      error(err.message || 'Failed to generate report workbook', 'Generation Error');
    } finally {
      setIsGenerating(false);
    }
  };

  const downloadUrl = reportsApi.downloadUrl(sessionId);

  return (
    <div className="max-w-5xl mx-auto space-y-6">
      {/* Legal Disclaimer */}
      <div className="p-4 bg-amber-50 border-l-4 border-amber-500 rounded-r-xl shadow-xs flex items-start gap-3">
        <AlertTriangle className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
        <div className="text-xs text-amber-900 leading-relaxed">
          <span className="font-bold uppercase tracking-wider block text-[11px] text-amber-800 mb-0.5">
            Statutory Legal Notice & CA Disclaimer
          </span>
          This tool assists in data reconciliation only. The determination of Input Tax Credit (ITC) eligibility requires professional Chartered Accountant judgment under Section 16/17 of the CGST Act, 2017.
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
            Generate multi-tab Excel workbooks formatted for statutory GST audit compliance
          </p>
        </div>

        <div className="flex items-center gap-2 text-xs text-gray-600 bg-white px-3 py-2 rounded-lg border border-gray-200 shadow-xs">
          <Calendar className="w-4 h-4 text-blue-600" />
          <span>
            Period: <strong>{session ? `${formatMonthName(session.period_month)} ${session.period_year}` : '—'}</strong>
          </span>
        </div>
      </div>

      {/* Color-code Callout Note */}
      <div className="p-4 bg-blue-50/70 border border-blue-200 rounded-xl text-xs text-blue-900 flex items-start gap-3">
        <Sparkles className="w-5 h-5 text-blue-600 shrink-0 mt-0.5" />
        <div>
          <p className="font-semibold text-blue-950">Audit-Ready Color Coding Included</p>
          <p className="mt-0.5 text-blue-800 leading-relaxed">
            Report includes color-coded detail sheets: Matched (green), Mismatches (amber), PR Only / GSTR-2B Only (red). Formatted with autofit columns, freeze panes, and formula aggregates.
          </p>
        </div>
      </div>

      {/* Section Selection Card */}
      <div className="bg-white rounded-xl border border-gray-200 p-6 shadow-xs space-y-6">
        <div className="flex items-center justify-between pb-3 border-b border-gray-100">
          <div>
            <h3 className="text-base font-bold text-gray-900">Configure Workbook Sheets</h3>
            <p className="text-xs text-gray-500 mt-0.5">
              Select which schedules and reconciliations to include in the exported report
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
              <strong>{selectedSections.length}</strong> of {REPORT_SECTIONS.length} sheets selected
            </span>
          </div>

          <div className="flex items-center gap-3 w-full sm:w-auto">
            <button
              type="button"
              disabled={isGenerating || selectedSections.length === 0}
              onClick={handleGenerate}
              className="flex-1 sm:flex-initial inline-flex items-center justify-center gap-2 px-5 py-2.5 bg-blue-600 text-white rounded-lg text-xs font-semibold hover:bg-blue-700 disabled:opacity-50 transition-colors shadow-xs"
            >
              {isGenerating ? (
                <>
                  <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                  <span>Generating Excel Sheets...</span>
                </>
              ) : (
                <>
                  <FileSpreadsheet className="w-4 h-4" />
                  <span>Generate Excel Report</span>
                </>
              )}
            </button>

            {downloadReady && (
              <a
                href={downloadUrl}
                download
                className="flex-1 sm:flex-initial inline-flex items-center justify-center gap-2 px-5 py-2.5 bg-green-600 text-white rounded-lg text-xs font-semibold hover:bg-green-700 transition-colors shadow-xs"
              >
                <Download className="w-4 h-4" />
                <span>Download .xlsx</span>
              </a>
            )}
          </div>
        </div>
      </div>

      {/* ITC Summary & Statutory Statement preview */}
      <div className="bg-white rounded-xl border border-gray-200 p-6 shadow-xs space-y-4">
        <h4 className="text-sm font-bold text-gray-900 flex items-center gap-2">
          <ShieldCheck className="w-4 h-4 text-blue-600" />
          <span>Statutory ITC Implication Summary (Section 16/Rule 36)</span>
        </h4>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs">
          <div className="p-3 bg-gray-50 rounded-lg border border-gray-200">
            <span className="text-gray-500 block">Eligible Matched Invoices</span>
            <span className="text-base font-bold text-green-700 mt-1 block">
              {formatNumber(summary?.matched)} records
            </span>
            <span className="text-[11px] text-gray-400 mt-0.5 block">100% credit claimable in GSTR-3B</span>
          </div>

          <div className="p-3 bg-gray-50 rounded-lg border border-gray-200">
            <span className="text-gray-500 block">At-Risk Credit (PR Only)</span>
            <span className="text-base font-bold text-red-700 mt-1 block">
              {formatNumber(summary?.pr_only)} records
            </span>
            <span className="text-[11px] text-gray-400 mt-0.5 block">Disallowed under Sec 16(2)(aa)</span>
          </div>

          <div className="p-3 bg-gray-50 rounded-lg border border-gray-200">
            <span className="text-gray-500 block">Unaccounted Invoices (2B Only)</span>
            <span className="text-base font-bold text-amber-700 mt-1 block">
              {formatNumber(summary?.gstr2b_only)} records
            </span>
            <span className="text-[11px] text-gray-400 mt-0.5 block">Verify if invoices were received</span>
          </div>
        </div>
      </div>
    </div>
  );
}
