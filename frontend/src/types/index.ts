export type UserRole = 'admin' | 'reviewer' | 'viewer';

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  tenant_id: string;
  /** False only for self-registered accounts that have not confirmed their email yet. */
  email_verified?: boolean;
}

export interface TeamMember extends User {
  is_active: boolean;
  created_at: string;
  deactivated_at?: string | null;
  /** Set once a former user's name and email have been removed; the account can't be changed. */
  anonymised_at?: string | null;
}

export interface Tenant {
  id: string;
  name: string;
  gstin: string | null;
  is_active: boolean;
  created_at: string;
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

export interface Client {
  id: string;
  name: string;
  gstin: string | null;
  is_active: boolean;
  created_at: string;
  session_count: number;
  latest_period: string | null;
  retention_months?: number;
}

// Data retention (Admin)
export interface RetentionSessionItem {
  session_id: string;
  session_name: string;
  client_id: string;
  client_name: string;
  client_gstin: string | null;
  period_month: number;
  period_year: number;
  status: SessionStatus;
  retention_months: number;
  financial_year: string;
  annual_return_due_date: string;
  due_date_extended: boolean;
  normal_expiry_date: string;
  hold_disposal_date: string | null;
  disposal_expiry_date: string | null;
  expiry_date: string;
  expiry_basis: string;
  expired: boolean;
  deletable: boolean;
  pr_records: number;
  gstr2b_records: number;
  match_results: number;
  legal_hold: boolean;
  legal_hold_reason: string | null;
  legal_hold_at: string | null;
}

export interface RetentionClient {
  id: string;
  name: string;
  gstin: string | null;
  is_active: boolean;
  retention_months: number;
}

export interface RetentionOverview {
  today: string;
  warning_days: number;
  auto_delete_expired: boolean;
  default_retention_months: number;
  expired: RetentionSessionItem[];
  expiring: RetentionSessionItem[];
  held: RetentionSessionItem[];
  clients: RetentionClient[];
  due_dates: DueDateItem[];
  user_retention_months: number;
  auth_link_keep_days: number;
  former_users: FormerUserItem[];
}

export interface FormerUserItem {
  user_id: string;
  full_name: string;
  email: string;
  role: UserRole;
  deactivated_on: string;
  remove_after: string;
  due: boolean;
  basis: string;
}

export interface DueDateItem {
  financial_year_start: number;
  financial_year: string;
  statutory_due_date: string;
  due_date: string;
  extended: boolean;
  session_count: number;
}

export interface DeletionResult {
  sessions: number;
  pr_records: number;
  gstr2b_records: number;
  match_results: number;
  records: number;
}

export interface ReconciliationSession {
  id: string;
  client_id: string;
  client_name: string | null;
  client_gstin: string | null;
  period_month: number;
  period_year: number;
  name: string;
  status: SessionStatus;
  pr_filename: string | null;
  gstr2b_filename: string | null;
  pr_record_count: number | null;
  gstr2b_record_count: number | null;
  match_tolerance?: string | null;
  completed_at?: string | null;
  created_at: string;
  created_by: string;
  legal_hold?: boolean;
  legal_hold_reason?: string | null;
}

export interface PRRecordSummary {
  id: string;
  supplier_gstin: string;
  supplier_name: string | null;
  invoice_number: string;
  invoice_date: string | null;
  document_type?: string | null;
  taxable_value: string;
  igst: string;
  cgst: string;
  sgst: string;
  cess?: string;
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
  place_of_supply?: string | null;
  itc_availability?: string | null;
  taxable_value: string;
  igst: string;
  cgst: string;
  sgst: string;
  cess?: string;
  total_tax: string;
}

export interface MatchResult {
  id: string;
  match_status: MatchStatus;
  /** Matching-engine verdict; unchanged by reviewer actions. */
  original_status?: MatchStatus | null;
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
  pending_review?: number;
  pr_total_tax?: string;
  gstr2b_total_tax?: string;
  pr_only_tax?: string;
  gstr2b_only_tax?: string;
  mismatch_tax_diff?: string;
}

export interface PaginatedMatchResults {
  items: MatchResult[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface SessionDashboardStats {
  total: number;
  draft: number;
  files_uploaded: number;
  matching_in_progress: number;
  review_pending: number;
  completed: number;
  ready_to_match: number;
}

export interface PaginatedSessions {
  items: ReconciliationSession[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  stats?: SessionDashboardStats | null;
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
  raw_value?: unknown;
  message: string;
  sheet?: string | null;
  severity?: 'warning' | 'error';
}

/** Response of the PR / GSTR-2B upload endpoints: the session plus row-level import results. */
export interface UploadResponse extends ReconciliationSession {
  total_rows: number;
  imported_count: number;
  rejected_row_count: number;
  skipped_rows: number;
  errors: ParseError[];
  errors_truncated: boolean;
  sheets_used: string[];
  notices: string[];
}

export interface ValidationPreviewResponse {
  pr_errors: ParseError[];
  pr_warnings: ParseError[];
  gstr2b_errors: ParseError[];
  gstr2b_warnings: ParseError[];
  pr_valid_count: number;
  gstr2b_valid_count: number;
}

export type ReportSection =
  | 'executive_summary'
  | 'matched'
  | 'mismatches'
  | 'pr_only'
  | 'gstr2b_only'
  | 'duplicates'
  | 'audit_log';

export interface SuggestedMatch {
  pr_match_id: string;
  gstr2b_match_id: string;
  pr_record: PRRecordSummary;
  gstr2b_record: GSTR2BRecordSummary;
  score: number;
  confidence: 'high' | 'medium';
  reasons: string[];
  taxable_diff: string;
  tax_diff: string;
}

export interface SuggestedMatchList {
  items: SuggestedMatch[];
  total: number;
  high_confidence: number;
}

export interface SupplierFollowUpItem {
  kind: 'missing_in_2b' | 'value_mismatch' | 'not_in_books';
  invoice_number: string;
  invoice_date: string | null;
  document_type: string | null;
  our_taxable: string | null;
  our_tax: string | null;
  reported_taxable: string | null;
  reported_tax: string | null;
  reported_invoice_number: string | null;
  detail: string | null;
  review_status: string;
}

export interface SupplierFollowUp {
  supplier_gstin: string;
  supplier_name: string | null;
  missing_in_2b: number;
  value_mismatch: number;
  not_in_books: number;
  tax_at_stake: string;
  email_subject: string;
  email_body: string;
  items: SupplierFollowUpItem[];
}

export interface SupplierFollowUpList {
  client_name: string | null;
  client_gstin: string | null;
  period_label: string;
  suppliers: SupplierFollowUp[];
}

export type ImsAction = 'accept' | 'reject' | 'pending';

export interface ImsItem {
  gstr2b_record_id: string;
  supplier_gstin: string;
  supplier_name: string | null;
  invoice_number: string;
  invoice_date: string | null;
  document_type: string | null;
  taxable_value: string;
  total_tax: string;
  reverse_charge: boolean;
  action: ImsAction | 'not_in_ims';
  recommended_action: ImsAction | 'not_in_ims';
  source: 'override' | 'reverse_charge' | 'reviewer' | 'engine' | 'carry_forward';
  reason: string;
  warnings: string[];
  override_action: ImsAction | null;
  override_note: string | null;
  override_at: string | null;
}

export interface CarryForwardItem {
  origin_session_id: string;
  origin_period: string;
  supplier_gstin: string;
  supplier_name: string | null;
  invoice_number: string;
  invoice_date: string | null;
  taxable_value: string;
  total_tax: string;
  months_outstanding: number;
  status: 'found_this_month' | 'still_missing';
  found_record_id: string | null;
  itc_deadline: string;
  days_to_deadline: number;
  deadline_status: 'ok' | 'due_soon' | 'passed';
}

export interface ImsActionList {
  period_label: string;
  client_name: string | null;
  client_gstin: string | null;
  summary: { accept: number; reject: number; pending: number; not_in_ims: number };
  items: ImsItem[];
  carry_forward: CarryForwardItem[];
}
