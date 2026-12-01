export type UserRole = 'admin' | 'reviewer' | 'viewer';

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  tenant_id: string;
}

export interface AuthState {
  user: User | null;
  accessToken: string | null;
  isAuthenticated: boolean;
}

export type SessionStatus = 
  | 'draft'
  | 'files_uploaded' 
  | 'validation_pending'
  | 'matching_in_progress'
  | 'review_pending'
  | 'completed';

export type MatchStatus =
  | 'matched'
  | 'amount_mismatch'
  | 'invoice_no_mismatch'
  | 'pr_only'
  | 'gstr2b_only'
  | 'duplicate_in_pr'
  | 'duplicate_in_gstr2b'
  | 'manually_linked'
  | 'accepted_by_reviewer'
  | 'rejected_by_reviewer'
  | 'matched_with_tolerance';

export interface ReconciliationSession {
  id: string;
  period_month: number;
  period_year: number;
  name: string;
  status: SessionStatus;
  pr_filename: string | null;
  gstr2b_filename: string | null;
  pr_record_count: number | null;
  gstr2b_record_count: number | null;
  created_at: string;
  created_by: string;
}

export interface PRRecordSummary {
  id: string;
  supplier_gstin: string;
  supplier_name: string | null;
  invoice_number: string;
  invoice_date: string | null;
  taxable_value: string;
  igst: string;
  cgst: string;
  sgst: string;
  total_tax: string;
}

export interface GSTR2BRecordSummary {
  id: string;
  supplier_gstin: string;
  supplier_name: string | null;
  invoice_number: string;
  invoice_date: string | null;
  document_type: string | null;
  reverse_charge: boolean;
  taxable_value: string;
  igst: string;
  cgst: string;
  sgst: string;
  total_tax: string;
}

export interface MatchResult {
  id: string;
  match_status: MatchStatus;
  taxable_diff: string | null;
  tax_diff: string | null;
  mismatch_reason: string | null;
  reviewer_note: string | null;
  reviewed_at: string | null;
  pr_record: PRRecordSummary | null;
  gstr2b_record: GSTR2BRecordSummary | null;
}

export interface SessionSummary {
  total_pr: number;
  total_gstr2b: number;
  matched: number;
  amount_mismatch: number;
  pr_only: number;
  gstr2b_only: number;
  duplicates: number;
  reviewed: number;
  reconciliation_rate: number;
  total_records?: number;
}

export interface PaginatedMatchResults {
  items: MatchResult[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface PaginatedSessions {
  items: ReconciliationSession[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface AuditLog {
  id: string;
  user_email: string;
  action: string;
  entity_type: string;
  entity_id: string | null;
  old_value: Record<string, unknown> | null;
  new_value: Record<string, unknown> | null;
  ip_address: string | null;
  created_at: string;
}

export interface ParseError {
  row_number: number;
  field: string;
  raw_value: unknown;
  message: string;
}

export interface ValidationPreview {
  total_rows: number;
  valid_rows: number;
  errors: ParseError[];
  warnings: ParseError[];
}
