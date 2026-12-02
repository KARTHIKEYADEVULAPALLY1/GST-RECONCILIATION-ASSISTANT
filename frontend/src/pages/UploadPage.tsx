import { useState } from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import {
  UploadCloud,
  ChevronRight,
  Play,
  FileCheck2,
  Calendar,
  Sparkles,
  HelpCircle,
  X,
  Lock,
  Info,
} from 'lucide-react';
import FileDropzone from '../components/upload/FileDropzone';
import ValidationPreview from '../components/upload/ValidationPreview';
import { SessionStatusBadge } from '../components/ui/Badge';
import { useSession, useRunMatching, useValidationPreview } from '../hooks/useReconciliation';
import { usePermissions } from '../hooks/usePermissions';
import { sessionsApi } from '../api/client';
import { useToast } from '../components/ui/Toast';
import { formatMonthName, formatNumber } from '../utils/format';
import type { UploadResponse } from '../types';

function describeUpload(res: UploadResponse, label: string): string {
  const parts = [`${formatNumber(res.imported_count)} of ${formatNumber(res.total_rows)} ${label} rows imported`];
  if (res.rejected_row_count > 0) parts.push(`${formatNumber(res.rejected_row_count)} rejected (see details below)`);
  if (res.sheets_used.length > 1) parts.push(`sheets: ${res.sheets_used.join(', ')}`);
  return parts.join(' · ');
}

export default function UploadPage() {
  const { sessionId = '' } = useParams<{ sessionId: string }>();
  const navigate = useNavigate();
  const { error, success } = useToast();

  const { data: session, isLoading: isLoadingSession, refetch: refetchSession } = useSession(sessionId);
  const { data: preview, refetch: refetchPreview } = useValidationPreview(sessionId);
  const runMatchingMutation = useRunMatching(sessionId);
  const { canModifySession, isLocked, canEdit } = usePermissions(session);

  const [prFile, setPrFile] = useState<File | null>(null);
  const [isUploadingPR, setIsUploadingPR] = useState(false);
  const [prNotices, setPrNotices] = useState<string[]>([]);

  const [gstr2bFile, setGstr2bFile] = useState<File | null>(null);
  const [isUploadingGSTR2B, setIsUploadingGSTR2B] = useState(false);
  const [gstr2bNotices, setGstr2bNotices] = useState<string[]>([]);

  const [showConfirmModal, setShowConfirmModal] = useState(false);
  const [tolerance, setTolerance] = useState('0.00');
  const toleranceValid = /^\d{1,3}(\.\d{1,2})?$/.test(tolerance) && Number(tolerance) <= 100;
  const hasExistingResults = session?.status === 'review_pending';

  const handleUpload = async (kind: 'pr' | 'gstr2b', file: File) => {
    const isPr = kind === 'pr';
    (isPr ? setPrFile : setGstr2bFile)(file);
    (isPr ? setIsUploadingPR : setIsUploadingGSTR2B)(true);
    try {
      const res = isPr
        ? await sessionsApi.uploadPR(sessionId, file)
        : await sessionsApi.uploadGSTR2B(sessionId, file);
      (isPr ? setPrNotices : setGstr2bNotices)(res.notices || []);
      const message = describeUpload(res, isPr ? 'Purchase Register' : 'GSTR-2B');
      if (res.rejected_row_count > 0) {
        error(message, isPr ? 'PR imported with rejections' : 'GSTR-2B imported with rejections');
      } else {
        success(message, isPr ? 'PR Uploaded' : 'GSTR-2B Uploaded');
      }
      refetchSession();
      refetchPreview();
    } catch (err: any) {
      error(err.message || 'Failed to upload file', isPr ? 'PR Upload Error' : 'GSTR-2B Upload Error');
    } finally {
      (isPr ? setIsUploadingPR : setIsUploadingGSTR2B)(false);
    }
  };
  const handleUploadPR = (file: File) => handleUpload('pr', file);
  const handleUploadGSTR2B = (file: File) => handleUpload('gstr2b', file);

  const prRecordCount = session?.pr_record_count ?? null;
  const gstr2bRecordCount = session?.gstr2b_record_count ?? null;
  const hasPR = Boolean(prRecordCount && prRecordCount > 0);
  const hasGSTR2B = Boolean(gstr2bRecordCount && gstr2bRecordCount > 0);
  const isReadyToMatch = hasPR && hasGSTR2B && canModifySession;

  const handleRunMatching = async () => {
    setShowConfirmModal(false);
    try {
      await runMatchingMutation.mutateAsync(Number(tolerance).toFixed(2));
      navigate(`/sessions/${sessionId}/review`);
    } catch {
      // Error handled by mutation
    }
  };

  if (isLoadingSession) {
    return (
      <div className="max-w-7xl mx-auto p-6 space-y-6">
        <div className="h-8 bg-gray-200 rounded w-1/3 animate-pulse" />
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          <div className="h-96 bg-gray-200 rounded-xl animate-pulse" />
          <div className="h-96 bg-gray-200 rounded-xl animate-pulse" />
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-7xl mx-auto space-y-6">
      {/* Header & Breadcrumb */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 pb-4 border-b border-gray-200">
        <div>
          <nav className="flex items-center gap-1.5 text-xs text-gray-500 mb-1">
            <Link to="/dashboard" className="hover:text-blue-600 transition-colors">
              Dashboard
            </Link>
            <ChevronRight className="w-3.5 h-3.5" />
            <span className="text-gray-700 font-medium">{session?.name}</span>
            <ChevronRight className="w-3.5 h-3.5" />
            <span className="text-gray-900 font-bold">Upload Source Files</span>
          </nav>
          <div className="flex items-center gap-3">
            <h2 className="text-xl font-bold text-gray-900">{session?.name}</h2>
            {session && <SessionStatusBadge status={session.status} />}
          </div>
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

      {(isLocked || !canEdit) && (
        <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg text-xs text-slate-700 flex items-center gap-2">
          <Lock className="w-4 h-4 text-slate-500" />
          {isLocked
            ? 'This session has been signed off and is locked. An Administrator can re-open it from the Review page.'
            : 'Your role is read-only (Viewer). Uploads and matching are disabled.'}
        </div>
      )}

      {/* Two-Panel Upload Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Left Panel: Purchase Register (PR) */}
        <div className="bg-white rounded-xl border border-gray-200 p-6 shadow-xs space-y-5">
          <div className="flex items-start justify-between pb-3 border-b border-gray-100">
            <div>
              <div className="flex items-center gap-2">
                <span className="w-2.5 h-2.5 rounded-full bg-blue-600" />
                <h3 className="text-base font-bold text-gray-900">Purchase Register (Books)</h3>
              </div>
              <p className="text-xs text-gray-500 mt-0.5">
                Internal accounting/ERP records (Tally, SAP, Zoho Books, etc.)
              </p>
            </div>
            {(prFile?.name || session?.pr_filename) && (
              <span className="text-[11px] font-mono text-gray-500 bg-gray-50 px-2 py-0.5 rounded border">
                {prFile?.name || session?.pr_filename}
              </span>
            )}
          </div>

          <FileDropzone
            label="Upload Purchase Register"
            sublabel="Excel (.xlsx) or CSV with supplier GSTIN, invoice number, taxable value and IGST / CGST / SGST / Cess"
            disabled={isUploadingPR || !canModifySession}
            onFileAccepted={handleUploadPR}
          />

          {isUploadingPR && (
            <div className="flex items-center justify-center gap-2 py-3 text-xs text-blue-600 font-semibold bg-blue-50 rounded-lg animate-pulse">
              <UploadCloud className="w-4 h-4 animate-bounce" />
              <span>Parsing and validating Purchase Register...</span>
            </div>
          )}

          {/* Validation Feedback */}
          {session?.pr_filename && (
            <ValidationPreview
              title="Purchase Register Validation"
              recordCount={prRecordCount ?? 0}
              errors={preview?.pr_errors}
              warnings={preview?.pr_warnings}
              notices={prNotices}
            />
          )}
        </div>

        {/* Right Panel: GSTR-2B (GSTN Portal) */}
        <div className="bg-white rounded-xl border border-gray-200 p-6 shadow-xs space-y-5">
          <div className="flex items-start justify-between pb-3 border-b border-gray-100">
            <div>
              <div className="flex items-center gap-2">
                <span className="w-2.5 h-2.5 rounded-full bg-green-600" />
                <h3 className="text-base font-bold text-gray-900">GSTR-2B (GSTN Portal)</h3>
              </div>
              <p className="text-xs text-gray-500 mt-0.5">
                Official auto-drafted ITC statement downloaded from the GST Portal
              </p>
            </div>
            {(gstr2bFile?.name || session?.gstr2b_filename) && (
              <span className="text-[11px] font-mono text-gray-500 bg-gray-50 px-2 py-0.5 rounded border">
                {gstr2bFile?.name || session?.gstr2b_filename}
              </span>
            )}
          </div>

          <FileDropzone
            label="Upload GSTR-2B Statement"
            sublabel="The GSTR-2B Excel downloaded from the GST Portal (B2B and B2B-CDNR sheets are read) or a flat .xlsx/.csv"
            disabled={isUploadingGSTR2B || !canModifySession}
            onFileAccepted={handleUploadGSTR2B}
          />

          {isUploadingGSTR2B && (
            <div className="flex items-center justify-center gap-2 py-3 text-xs text-green-600 font-semibold bg-green-50 rounded-lg animate-pulse">
              <UploadCloud className="w-4 h-4 animate-bounce" />
              <span>Parsing and validating GSTR-2B records...</span>
            </div>
          )}

          {/* Validation Feedback */}
          {session?.gstr2b_filename && (
            <ValidationPreview
              title="GSTR-2B Statement Validation"
              recordCount={gstr2bRecordCount ?? 0}
              errors={preview?.gstr2b_errors}
              warnings={preview?.gstr2b_warnings}
              notices={gstr2bNotices}
            />
          )}
        </div>
      </div>

      {/* Bottom Action Bar: Run Matching */}
      <div className="bg-white rounded-xl border border-gray-200 p-6 shadow-xs flex flex-col sm:flex-row items-center justify-between gap-4">
        <div className="space-y-1 text-center sm:text-left">
          <h4 className="text-sm font-bold text-gray-900 flex items-center gap-2 justify-center sm:justify-start">
            <Sparkles className="w-4 h-4 text-blue-600" />
            <span>Level-1 Matching Engine</span>
          </h4>
          <p className="text-xs text-gray-500">
            Matches on supplier GSTIN + document type + normalised document number, compares taxable value,
            tax heads and cess (optional rupee tolerance), and lists records found in only one source.
          </p>
        </div>

        <div className="flex items-center gap-3">
          {session?.status === 'review_pending' || session?.status === 'completed' ? (
            <button
              type="button"
              onClick={() => navigate(`/sessions/${sessionId}/review`)}
              className="inline-flex items-center gap-2 px-5 py-2.5 bg-blue-50 text-blue-700 border border-blue-200 rounded-lg text-sm font-semibold hover:bg-blue-100 transition-colors shadow-xs"
            >
              <FileCheck2 className="w-4 h-4" />
              <span>View Existing Reconciliation</span>
            </button>
          ) : null}

          <button
            type="button"
            disabled={!isReadyToMatch || runMatchingMutation.isPending}
            onClick={() => setShowConfirmModal(true)}
            className="inline-flex items-center gap-2 px-6 py-2.5 bg-blue-600 text-white rounded-lg text-sm font-semibold hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors shadow-sm"
          >
            {runMatchingMutation.isPending ? (
              <>
                <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                <span>Running Matching Engine...</span>
              </>
            ) : (
              <>
                <Play className="w-4 h-4 fill-current" />
                <span>Run Matching Engine</span>
              </>
            )}
          </button>
        </div>
      </div>

      {/* Confirmation Dialog Modal */}
      {showConfirmModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/60 backdrop-blur-xs">
          <div className="bg-white rounded-xl shadow-2xl border border-gray-200 w-full max-w-md overflow-hidden">
            <div className="px-6 py-4 border-b border-gray-200 bg-gray-50 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <HelpCircle className="w-5 h-5 text-blue-600" />
                <h3 className="text-base font-bold text-gray-900">Confirm Reconciliation Run</h3>
              </div>
              <button
                type="button"
                onClick={() => setShowConfirmModal(false)}
                className="text-gray-400 hover:text-gray-600 p-1 rounded"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-6 space-y-3">
              <p className="text-sm text-gray-700">
                You are about to run automated matching for:
              </p>
              <ul className="text-xs space-y-2 bg-gray-50 p-3 rounded-lg border border-gray-200">
                <li className="flex justify-between">
                  <span className="text-gray-500">Purchase Register Records:</span>
                  <span className="font-semibold text-gray-900 font-mono">
                    {formatNumber(prRecordCount ?? session?.pr_record_count ?? 0)}
                  </span>
                </li>
                <li className="flex justify-between">
                  <span className="text-gray-500">GSTR-2B Statement Records:</span>
                  <span className="font-semibold text-gray-900 font-mono">
                    {formatNumber(gstr2bRecordCount ?? session?.gstr2b_record_count ?? 0)}
                  </span>
                </li>
              </ul>
              <div className="space-y-1">
                <label htmlFor="tolerance" className="text-xs font-semibold text-gray-700 block">
                  Rupee tolerance per amount (₹)
                </label>
                <input
                  id="tolerance"
                  type="text"
                  inputMode="decimal"
                  value={tolerance}
                  onChange={(e) => setTolerance(e.target.value.trim())}
                  className={`w-32 px-3 py-1.5 text-sm border rounded-lg font-mono focus:outline-none focus:ring-2 ${
                    toleranceValid ? 'border-gray-300 focus:ring-blue-500' : 'border-red-400 focus:ring-red-400'
                  }`}
                />
                <p className="text-[11px] text-gray-500">
                  Differences up to this amount (e.g. 1.00 for round-off) are reported as “matched with tolerance”. Max ₹100.
                </p>
              </div>
              {hasExistingResults && (
                <p className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-lg p-2 flex gap-2">
                  <Info className="w-4 h-4 shrink-0" />
                  Re-running replaces the current results, including any review decisions and manual links.
                </p>
              )}
            </div>

            <div className="px-6 py-4 bg-gray-50 border-t border-gray-200 flex items-center justify-end gap-3">
              <button
                type="button"
                onClick={() => setShowConfirmModal(false)}
                className="px-4 py-2 border border-gray-300 rounded-lg text-xs font-semibold text-gray-700 bg-white hover:bg-gray-50 transition-colors"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleRunMatching}
                disabled={!toleranceValid}
                className="px-4 py-2 disabled:opacity-50 bg-blue-600 text-white rounded-lg text-xs font-semibold hover:bg-blue-700 transition-colors shadow-xs"
              >
                Confirm & Run
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
