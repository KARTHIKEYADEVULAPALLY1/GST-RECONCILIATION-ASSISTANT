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
} from 'lucide-react';
import FileDropzone from '../components/upload/FileDropzone';
import ValidationPreview from '../components/upload/ValidationPreview';
import { SessionStatusBadge } from '../components/ui/Badge';
import { useSession, useRunMatching } from '../hooks/useReconciliation';
import { sessionsApi } from '../api/client';
import { useToast } from '../components/ui/Toast';
import { formatMonthName, formatNumber } from '../utils/format';
import type { ParseError } from '../types';

export default function UploadPage() {
  const { sessionId = '' } = useParams<{ sessionId: string }>();
  const navigate = useNavigate();
  const { error, success } = useToast();

  const { data: session, isLoading: isLoadingSession, refetch: refetchSession } = useSession(sessionId);
  const runMatchingMutation = useRunMatching(sessionId);

  // Purchase Register upload state
  const [prFile, setPrFile] = useState<File | null>(null);
  const [isUploadingPR, setIsUploadingPR] = useState(false);
  const [prRecordCount, setPrRecordCount] = useState<number | null>(null);
  const [prErrors, setPrErrors] = useState<ParseError[]>([]);

  // GSTR-2B upload state
  const [gstr2bFile, setGstr2bFile] = useState<File | null>(null);
  const [isUploadingGSTR2B, setIsUploadingGSTR2B] = useState(false);
  const [gstr2bRecordCount, setGstr2bRecordCount] = useState<number | null>(null);
  const [gstr2bErrors, setGstr2bErrors] = useState<ParseError[]>([]);

  // Confirmation modal state
  const [showConfirmModal, setShowConfirmModal] = useState(false);

  // Handle PR Upload
  const handleUploadPR = async (file: File) => {
    setPrFile(file);
    setIsUploadingPR(true);
    try {
      const res = await sessionsApi.uploadPR(sessionId, file);
      setPrRecordCount(res.record_count);
      setPrErrors(res.errors || []);
      success(`Successfully processed ${res.record_count} Purchase Register records`, 'PR Uploaded');
      refetchSession();
    } catch (err: any) {
      error(err.message || 'Failed to upload Purchase Register file', 'PR Upload Error');
    } finally {
      setIsUploadingPR(false);
    }
  };

  // Handle GSTR-2B Upload
  const handleUploadGSTR2B = async (file: File) => {
    setGstr2bFile(file);
    setIsUploadingGSTR2B(true);
    try {
      const res = await sessionsApi.uploadGSTR2B(sessionId, file);
      setGstr2bRecordCount(res.record_count);
      setGstr2bErrors(res.errors || []);
      success(`Successfully processed ${res.record_count} GSTR-2B records`, 'GSTR-2B Uploaded');
      refetchSession();
    } catch (err: any) {
      error(err.message || 'Failed to upload GSTR-2B file', 'GSTR-2B Upload Error');
    } finally {
      setIsUploadingGSTR2B(false);
    }
  };

  // Check if ready for matching
  const hasPR = (session?.pr_record_count && session.pr_record_count > 0) || (prRecordCount !== null && prRecordCount > 0);
  const hasGSTR2B = (session?.gstr2b_record_count && session.gstr2b_record_count > 0) || (gstr2bRecordCount !== null && gstr2bRecordCount > 0);
  const isReadyToMatch = hasPR && hasGSTR2B;

  const handleRunMatching = async () => {
    setShowConfirmModal(false);
    try {
      await runMatchingMutation.mutateAsync();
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
            Period: <strong>{session ? `${formatMonthName(session.period_month)} ${session.period_year}` : '—'}</strong>
          </span>
        </div>
      </div>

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
            sublabel="Upload Excel (.xlsx, .xls) or CSV containing invoice numbers, GSTIN, and tax amounts"
            disabled={isUploadingPR}
            onFileAccepted={handleUploadPR}
          />

          {isUploadingPR && (
            <div className="flex items-center justify-center gap-2 py-3 text-xs text-blue-600 font-semibold bg-blue-50 rounded-lg animate-pulse">
              <UploadCloud className="w-4 h-4 animate-bounce" />
              <span>Parsing and validating Purchase Register...</span>
            </div>
          )}

          {/* Validation Feedback */}
          {((prRecordCount !== null && prRecordCount > 0) || (session?.pr_record_count && session.pr_record_count > 0)) && (
            <ValidationPreview
              title="Purchase Register Validation"
              recordCount={prRecordCount ?? session?.pr_record_count ?? 0}
              errors={prErrors}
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
            sublabel="Upload Excel (.xlsx, .xls) or CSV downloaded from the official GST Portal"
            disabled={isUploadingGSTR2B}
            onFileAccepted={handleUploadGSTR2B}
          />

          {isUploadingGSTR2B && (
            <div className="flex items-center justify-center gap-2 py-3 text-xs text-green-600 font-semibold bg-green-50 rounded-lg animate-pulse">
              <UploadCloud className="w-4 h-4 animate-bounce" />
              <span>Parsing and validating GSTR-2B records...</span>
            </div>
          )}

          {/* Validation Feedback */}
          {((gstr2bRecordCount !== null && gstr2bRecordCount > 0) || (session?.gstr2b_record_count && session.gstr2b_record_count > 0)) && (
            <ValidationPreview
              title="GSTR-2B Statement Validation"
              recordCount={gstr2bRecordCount ?? session?.gstr2b_record_count ?? 0}
              errors={gstr2bErrors}
            />
          )}
        </div>
      </div>

      {/* Bottom Action Bar: Run Matching */}
      <div className="bg-white rounded-xl border border-gray-200 p-6 shadow-xs flex flex-col sm:flex-row items-center justify-between gap-4">
        <div className="space-y-1 text-center sm:text-left">
          <h4 className="text-sm font-bold text-gray-900 flex items-center gap-2 justify-center sm:justify-start">
            <Sparkles className="w-4 h-4 text-blue-600" />
            <span>Automated 3-Way Reconciliation Engine</span>
          </h4>
          <p className="text-xs text-gray-500">
            Performs exact GSTIN + Invoice No. matching, fuzzy matching with roundoff tolerance, and identifies missing ITC.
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
              <p className="text-xs text-gray-500 leading-relaxed">
                This will calculate invoice-level variances, tolerance thresholds, and classify all records into status buckets.
              </p>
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
                className="px-4 py-2 bg-blue-600 text-white rounded-lg text-xs font-semibold hover:bg-blue-700 transition-colors shadow-xs"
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
