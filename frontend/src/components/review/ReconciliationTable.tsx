import { Inbox } from 'lucide-react';
import MatchResultRow from './MatchResultRow';
import type { MatchResult } from '../../types';

interface ReconciliationTableProps {
  items: MatchResult[];
  isLoading: boolean;
  onAccept?: (matchId: string, note?: string) => void;
  onReject?: (matchId: string, note?: string) => void;
  onManualLink?: (match: MatchResult) => void;
  onReset?: (matchId: string) => void;
  readOnly?: boolean;
}

export default function ReconciliationTable({
  items,
  isLoading,
  onAccept,
  onReject,
  onManualLink,
  onReset,
  readOnly = false,
}: ReconciliationTableProps) {
  return (
    <div className="bg-white border border-gray-200 rounded-xl shadow-xs overflow-hidden">
      {/* Table Header Bar */}
      <div className="grid grid-cols-12 gap-3 px-4 py-3 bg-gray-50 border-b border-gray-200 text-xs font-bold text-gray-500 uppercase tracking-wider select-none">
        <div className="col-span-2">Match Status</div>
        <div className="col-span-3">Purchase Register (Books)</div>
        <div className="col-span-3">GSTR-2B (GSTN Portal)</div>
        <div className="col-span-2">Variance (Diff)</div>
        <div className="col-span-2 text-right">Reviewer Actions</div>
      </div>

      {/* Table Content */}
      <div className="divide-y divide-gray-100">
        {isLoading ? (
          // Skeleton loader
          Array.from({ length: 6 }).map((_, idx) => (
            <div key={idx} className="p-4 grid grid-cols-12 gap-3 animate-pulse">
              <div className="col-span-2 space-y-2">
                <div className="h-5 bg-gray-200 rounded-full w-24" />
                <div className="h-3 bg-gray-100 rounded w-16" />
              </div>
              <div className="col-span-3 space-y-1.5">
                <div className="h-4 bg-gray-200 rounded w-28" />
                <div className="h-3 bg-gray-100 rounded w-44" />
                <div className="h-3 bg-gray-100 rounded w-36" />
              </div>
              <div className="col-span-3 space-y-1.5">
                <div className="h-4 bg-gray-200 rounded w-28" />
                <div className="h-3 bg-gray-100 rounded w-44" />
                <div className="h-3 bg-gray-100 rounded w-36" />
              </div>
              <div className="col-span-2 space-y-1.5">
                <div className="h-3 bg-gray-200 rounded w-16" />
                <div className="h-3 bg-gray-200 rounded w-16" />
              </div>
              <div className="col-span-2 flex justify-end gap-2">
                <div className="h-7 bg-gray-200 rounded-lg w-16" />
                <div className="h-7 bg-gray-200 rounded-lg w-16" />
              </div>
            </div>
          ))
        ) : items.length === 0 ? (
          <div className="py-16 text-center text-gray-500">
            <Inbox className="w-10 h-10 mx-auto text-gray-300 stroke-1 mb-2" />
            <h4 className="text-sm font-semibold text-gray-700">No records found</h4>
            <p className="text-xs text-gray-500 max-w-sm mx-auto mt-1">
              There are no matching or discrepancy records in this category. Try switching the filter tabs above.
            </p>
          </div>
        ) : (
          items.map((item) => (
            <MatchResultRow
              key={item.id}
              item={item}
              onAccept={onAccept}
              onReject={onReject}
              onManualLink={onManualLink}
              onReset={onReset}
              readOnly={readOnly}
            />
          ))
        )}
      </div>
    </div>
  );
}
