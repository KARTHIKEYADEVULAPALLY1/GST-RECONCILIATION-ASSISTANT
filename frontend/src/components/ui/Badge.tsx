import React from 'react';
import type { MatchStatus, SessionStatus } from '../../types';
import clsx from 'clsx';

const MATCH_STATUS_CONFIG: Record<MatchStatus, { label: string; className: string }> = {
  matched: { label: 'Matched', className: 'bg-green-100 text-green-800 border-green-200' },
  amount_mismatch: { label: 'Amount Mismatch', className: 'bg-orange-100 text-orange-800 border-orange-200' },
  invoice_no_mismatch: { label: 'Invoice No. Mismatch', className: 'bg-orange-100 text-orange-800 border-orange-200' },
  pr_only: { label: 'PR Only', className: 'bg-red-100 text-red-800 border-red-200' },
  gstr2b_only: { label: 'GSTR-2B Only', className: 'bg-amber-100 text-amber-800 border-amber-200' },
  duplicate_in_pr: { label: 'Duplicate in PR', className: 'bg-purple-100 text-purple-800 border-purple-200' },
  duplicate_in_gstr2b: { label: 'Duplicate in GSTR-2B', className: 'bg-purple-100 text-purple-800 border-purple-200' },
  manually_linked: { label: 'Manually Linked', className: 'bg-blue-100 text-blue-800 border-blue-200' },
  accepted_by_reviewer: { label: 'Accepted', className: 'bg-green-100 text-green-800 border-green-200' },
  rejected_by_reviewer: { label: 'Rejected', className: 'bg-gray-100 text-gray-700 border-gray-200' },
  matched_with_tolerance: { label: 'Matched (Tolerance)', className: 'bg-teal-100 text-teal-800 border-teal-200' },
};

interface BadgeProps {
  status: MatchStatus;
  size?: 'sm' | 'md';
}

export default function MatchStatusBadge({ status, size = 'md' }: BadgeProps) {
  const config = MATCH_STATUS_CONFIG[status] ?? {
    label: status.replace(/_/g, ' ').toUpperCase(),
    className: 'bg-gray-100 text-gray-700 border-gray-200',
  };
  return (
    <span
      className={clsx(
        'inline-flex items-center font-medium rounded-full border',
        size === 'sm' ? 'px-2 py-0.5 text-xs' : 'px-2.5 py-1 text-xs',
        config.className
      )}
    >
      <span className="w-1.5 h-1.5 rounded-full mr-1.5 bg-current opacity-70" />
      {config.label}
    </span>
  );
}

// Session Status Badge for Dashboard & Session list
export function SessionStatusBadge({ status }: { status: SessionStatus }) {
  const configs: Record<SessionStatus, { label: string; className: string }> = {
    draft: { label: 'Draft', className: 'bg-gray-100 text-gray-800 border-gray-200' },
    files_uploaded: { label: 'Files Uploaded', className: 'bg-blue-100 text-blue-800 border-blue-200' },
    validation_pending: { label: 'Validation Pending', className: 'bg-yellow-100 text-yellow-800 border-yellow-200' },
    matching_in_progress: { label: 'Matching Running', className: 'bg-indigo-100 text-indigo-800 border-indigo-200' },
    review_pending: { label: 'Review Pending', className: 'bg-amber-100 text-amber-800 border-amber-200' },
    completed: { label: 'Completed', className: 'bg-green-100 text-green-800 border-green-200' },
  };

  const config = configs[status] || { label: status, className: 'bg-gray-100 text-gray-800 border-gray-200' };

  return (
    <span className={clsx('inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium border', config.className)}>
      {config.label}
    </span>
  );
}

// Generic Badge
export function Badge({
  children,
  variant = 'default',
  size = 'sm',
}: {
  children: React.ReactNode;
  variant?: 'default' | 'success' | 'error' | 'warning' | 'info';
  size?: 'sm' | 'md';
}) {
  const variantClass = {
    default: 'bg-gray-100 text-gray-700 border-gray-200',
    success: 'bg-green-100 text-green-800 border-green-200',
    error: 'bg-red-100 text-red-800 border-red-200',
    warning: 'bg-amber-100 text-amber-800 border-amber-200',
    info: 'bg-blue-100 text-blue-800 border-blue-200',
  }[variant];

  return (
    <span
      className={clsx(
        'inline-flex items-center font-medium rounded-full border',
        size === 'sm' ? 'px-2 py-0.5 text-xs' : 'px-2.5 py-1 text-sm',
        variantClass
      )}
    >
      {children}
    </span>
  );
}
