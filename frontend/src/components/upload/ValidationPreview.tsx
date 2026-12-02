import { useState } from 'react';
import { CheckCircle2, AlertOctagon, ChevronDown, ChevronRight, AlertTriangle, Info } from 'lucide-react';
import type { ParseError } from '../../types';

interface ValidationPreviewProps {
  recordCount: number;
  errors?: ParseError[];
  warnings?: ParseError[];
  notices?: string[];
  title?: string;
}

export default function ValidationPreview({
  recordCount,
  errors = [],
  warnings = [],
  notices = [],
  title = 'Upload Validation Summary',
}: ValidationPreviewProps) {
  const [showErrors, setShowErrors] = useState<boolean>(true);
  const [showWarnings, setShowWarnings] = useState<boolean>(false);

  const hasErrors = errors && errors.length > 0;
  const rejectedRows = new Set(errors.map((e) => `${e.sheet ?? ''}:${e.row_number}`)).size;
  const hasWarnings = warnings && warnings.length > 0;

  return (
    <div className="bg-white rounded-xl border border-gray-200 p-5 shadow-sm space-y-4">
      <div className="flex items-center justify-between pb-3 border-b border-gray-100">
        <h4 className="text-sm font-bold text-gray-900">{title}</h4>
        <span className="text-xs text-gray-500">Validation Status</span>
      </div>

      {/* Success banner */}
      <div className="flex items-center gap-3 p-3.5 bg-green-50 border border-green-200 rounded-lg text-green-800">
        <CheckCircle2 className="w-5 h-5 text-green-600 shrink-0" />
        <div className="text-sm">
          <span className="font-semibold">{recordCount}</span> records imported.
          {hasErrors && (
            <span className="text-red-700 font-medium"> {rejectedRows} row(s) were rejected and are not part of the reconciliation.</span>
          )}
        </div>
      </div>

      {notices.length > 0 && (
        <ul className="p-3 bg-blue-50 border border-blue-200 rounded-lg text-xs text-blue-900 space-y-1">
          {notices.map((n) => (
            <li key={n} className="flex gap-2">
              <Info className="w-3.5 h-3.5 shrink-0 mt-0.5" />
              <span>{n}</span>
            </li>
          ))}
        </ul>
      )}

      {/* Error Section */}
      {hasErrors && (
        <div className="border border-red-200 rounded-lg overflow-hidden bg-red-50/30">
          <button
            type="button"
            onClick={() => setShowErrors(!showErrors)}
            className="w-full flex items-center justify-between p-3.5 text-left text-red-800 bg-red-50 hover:bg-red-100/70 transition-colors"
          >
            <div className="flex items-center gap-2">
              <AlertOctagon className="w-4 h-4 text-red-600" />
              <span className="text-sm font-semibold">
                {errors.length} Import Error{errors.length > 1 ? 's' : ''} (rows not imported)
              </span>
            </div>
            {showErrors ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
          </button>

          {showErrors && (
            <div className="overflow-x-auto max-h-60 border-t border-red-200 bg-white">
              <table className="min-w-full divide-y divide-red-100 text-xs text-left">
                <thead className="bg-red-50/60 font-semibold text-red-900 uppercase tracking-wider">
                  <tr>
                    <th className="px-3 py-2 w-28">Sheet / Row</th>
                    <th className="px-3 py-2 w-32">Field</th>
                    <th className="px-3 py-2">Raw Value</th>
                    <th className="px-3 py-2">Error Details</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-red-100 text-red-700">
                  {errors.map((err, idx) => (
                    <tr key={idx} className="hover:bg-red-50/40">
                      <td className="px-3 py-2 font-mono font-medium">
                        {err.sheet && err.sheet !== 'CSV' ? `${err.sheet} · ` : ''}
                        {err.row_number}
                      </td>
                      <td className="px-3 py-2 font-mono text-gray-700">{err.field}</td>
                      <td className="px-3 py-2 font-mono text-gray-600 truncate max-w-[150px]">
                        {err.raw_value !== undefined && err.raw_value !== null ? String(err.raw_value) : '—'}
                      </td>
                      <td className="px-3 py-2 text-red-800">{err.message}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Warning Section */}
      {hasWarnings && (
        <div className="border border-amber-200 rounded-lg overflow-hidden bg-amber-50/30">
          <button
            type="button"
            onClick={() => setShowWarnings(!showWarnings)}
            className="w-full flex items-center justify-between p-3.5 text-left text-amber-800 bg-amber-50 hover:bg-amber-100/70 transition-colors"
          >
            <div className="flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-amber-600" />
              <span className="text-sm font-semibold">
                {warnings.length} Validation Finding{warnings.length > 1 ? 's' : ''} (imported, please review)
              </span>
            </div>
            {showWarnings ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
          </button>

          {showWarnings && (
            <div className="overflow-x-auto max-h-60 border-t border-amber-200 bg-white">
              <table className="min-w-full divide-y divide-amber-100 text-xs text-left">
                <thead className="bg-amber-50/60 font-semibold text-amber-900 uppercase tracking-wider">
                  <tr>
                    <th className="px-3 py-2 w-20">Row</th>
                    <th className="px-3 py-2 w-32">Field</th>
                    <th className="px-3 py-2 w-20">Severity</th>
                    <th className="px-3 py-2">Finding</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-amber-100 text-amber-800">
                  {warnings.map((warn, idx) => (
                    <tr key={idx} className="hover:bg-amber-50/40">
                      <td className="px-3 py-2 font-mono font-medium">{warn.row_number}</td>
                      <td className="px-3 py-2 font-mono text-gray-700">{warn.field}</td>
                      <td className="px-3 py-2 uppercase text-[10px] font-semibold">{warn.severity ?? 'warning'}</td>
                      <td className="px-3 py-2">{warn.message}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
