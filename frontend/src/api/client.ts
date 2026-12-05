import { useAuthStore } from '../store/authStore';
import {
  buildApiUrl,
  buildAuditLogsPath,
  buildReportDownloadPath,
  buildSessionStatsPath,
  buildSessionsListPath,
  formatHtmlErrorMessage,
  isHtmlResponse,
  validateApiConfig,
} from './config.ts';
import { ApiError, createHttpClient, extractErrorMessage } from './http.ts';
import type {
  User,
  UserRole,
  Tenant,
  TeamMember,
  Client,
  ReconciliationSession,
  SessionDashboardStats,
  MatchResult,
  SessionSummary,
  PaginatedMatchResults,
  PaginatedSessions,
  AuditLog,
  ReportSection,
  UploadResponse,
  ValidationPreviewResponse,
  SuggestedMatchList,
  SupplierFollowUpList,
  ImsActionList,
  ImsAction,
  ImsItem,
  RetentionOverview,
  RetentionClient,
  DueDateItem,
  RetentionSessionItem,
  DeletionResult,
} from '../types';

export { ApiError, extractErrorMessage };

/** Expired or revoked token: clear the session and send the user to the login page. */
function handleUnauthorized(path: string) {
  if (/\/auth\/(token|login|reset-password|verify-email|forgot-password)/.test(path)) return;
  const { isAuthenticated, logout } = useAuthStore.getState();
  if (isAuthenticated) {
    logout();
    if (window.location.pathname !== '/login') {
      window.location.assign('/login?expired=1');
    }
  }
}

const { rawRequest, request } = createHttpClient({
  getEnv: () => import.meta.env ?? {},
  getToken: () => useAuthStore.getState().accessToken,
  onUnauthorized: handleUnauthorized,
});

// Auth API
type TokenResponse = { access_token: string; token_type: string; user: User };

export const authApi = {
  login: (email: string, password: string) => {
    const form = new URLSearchParams();
    form.append('username', email.trim());
    form.append('password', password);
    return request<TokenResponse>('/api/auth/token', {
      method: 'POST',
      body: form.toString(),
      headers: { 'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8' },
    });
  },
  /** Creates a new firm with the caller as its Admin and signs them in. */
  register: (data: { firm_name: string; firm_gstin?: string; full_name: string; email: string; password: string }) =>
    request<TokenResponse>('/api/auth/register', { method: 'POST', body: JSON.stringify(data) }),
  options: () => request<{ self_registration: boolean }>('/api/auth/options'),
  forgotPassword: (email: string) =>
    request<{ message: string }>('/api/auth/forgot-password', { method: 'POST', body: JSON.stringify({ email: email.trim() }) }),
  resetPassword: (token: string, newPassword: string) =>
    request<TokenResponse>('/api/auth/reset-password', {
      method: 'POST',
      body: JSON.stringify({ token, new_password: newPassword }),
    }),
  verifyEmail: (token: string) =>
    request<{ message: string }>('/api/auth/verify-email', { method: 'POST', body: JSON.stringify({ token }) }),
  resendVerification: () => request<{ message: string }>('/api/auth/resend-verification', { method: 'POST' }),
  me: () => request<User>('/api/auth/me'),
  /** Returns a fresh token: every other signed-in session is signed out. */
  changePassword: (currentPassword: string, newPassword: string) =>
    request<TokenResponse>('/api/auth/change-password', {
      method: 'POST',
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    }),
};

// The firm's clients
export const clientsApi = {
  list: (opts: { search?: string; includeInactive?: boolean } = {}) => {
    const params = new URLSearchParams();
    if (opts.search?.trim()) params.append('search', opts.search.trim());
    if (opts.includeInactive) params.append('include_inactive', 'true');
    const q = params.toString();
    return request<Client[]>(`/api/clients${q ? `?${q}` : ''}`);
  },
  create: (data: { name: string; gstin?: string | null }) =>
    request<Client>('/api/clients', { method: 'POST', body: JSON.stringify(data) }),
  update: (id: string, data: { name?: string; gstin?: string | null; is_active?: boolean }) =>
    request<Client>(`/api/clients/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
  remove: (id: string) => request<void>(`/api/clients/${id}`, { method: 'DELETE' }),
};

// Firm (tenant) & team management
export const teamApi = {
  firm: () => request<Tenant>('/api/tenants/me'),
  list: () => request<TeamMember[]>('/api/tenants/me/users'),
  create: (data: { email: string; full_name: string; role: UserRole; password: string }) =>
    request<TeamMember>('/api/tenants/me/users', { method: 'POST', body: JSON.stringify(data) }),
  update: (userId: string, data: { role?: UserRole; is_active?: boolean; full_name?: string }) =>
    request<TeamMember>(`/api/tenants/me/users/${userId}`, { method: 'PATCH', body: JSON.stringify(data) }),
};

// Data retention (Admin)
export const retentionApi = {
  overview: () => request<RetentionOverview>('/api/retention'),
  setAutoDelete: (enabled: boolean) =>
    request<RetentionOverview>('/api/retention/settings', { method: 'PATCH', body: JSON.stringify({ auto_delete_expired: enabled }) }),
  setClientRetention: (clientId: string, months: number) =>
    request<RetentionClient>(`/api/retention/clients/${clientId}`, { method: 'PATCH', body: JSON.stringify({ retention_months: months }) }),
  hold: (sessionId: string, reason: string) =>
    request<RetentionSessionItem>(`/api/retention/sessions/${sessionId}/hold`, { method: 'POST', body: JSON.stringify({ reason }) }),
  release: (sessionId: string, disposalDate: string) =>
    request<RetentionSessionItem>(`/api/retention/sessions/${sessionId}/release`, { method: 'POST', body: JSON.stringify({ disposal_date: disposalDate }) }),
  setUserRetention: (months: number) =>
    request<RetentionOverview>('/api/retention/settings', { method: 'PATCH', body: JSON.stringify({ user_retention_months: months }) }),
  anonymiseUser: (userId: string, reason: string) =>
    request<RetentionOverview>(`/api/retention/users/${userId}/anonymise`, { method: 'POST', body: JSON.stringify({ reason }) }),
  setDueDate: (fyStart: number, dueDate: string) =>
    request<DueDateItem>(`/api/retention/due-dates/${fyStart}`, { method: 'PUT', body: JSON.stringify({ due_date: dueDate }) }),
  remove: (sessionIds: string[], reason: string) =>
    request<DeletionResult>('/api/retention/delete', { method: 'POST', body: JSON.stringify({ session_ids: sessionIds, reason }) }),
};

// Sessions API
export const sessionsApi = {
  list: (page = 1, pageSize = 20, clientId?: string, search?: string) =>
    request<PaginatedSessions>(buildSessionsListPath({ page, pageSize, clientId, search })),
  stats: (clientId?: string) => request<SessionDashboardStats>(buildSessionStatsPath(clientId)),
  create: (data: { client_id: string; period_month: number; period_year: number; name: string }) =>
    request<ReconciliationSession>('/api/reconciliations/sessions', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  get: (id: string) => request<ReconciliationSession>(`/api/reconciliations/sessions/${id}`),
  remove: (id: string) =>
    request<void>(`/api/reconciliations/sessions/${id}`, { method: 'DELETE' }),
  uploadPR: (sessionId: string, file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return request<UploadResponse>(`/api/reconciliations/sessions/${sessionId}/upload/pr`, {
      method: 'POST',
      body: fd,
    });
  },
  uploadGSTR2B: (sessionId: string, file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return request<UploadResponse>(`/api/reconciliations/sessions/${sessionId}/upload/gstr2b`, {
      method: 'POST',
      body: fd,
    });
  },
  validationPreview: (sessionId: string) =>
    request<ValidationPreviewResponse>(`/api/reconciliations/sessions/${sessionId}/validation-preview`),
  runMatching: (sessionId: string, tolerance = '0.00') =>
    request<SessionSummary>(
      `/api/reconciliations/sessions/${sessionId}/run-matching?tolerance=${encodeURIComponent(tolerance)}`,
      { method: 'POST' }
    ),
  results: (sessionId: string, page = 1, pageSize = 50, statusFilter?: string, search?: string) => {
    const params = new URLSearchParams({ page: page.toString(), page_size: pageSize.toString() });
    if (statusFilter && statusFilter !== 'all') {
      params.append('status', statusFilter);
    }
    if (search && search.trim()) {
      params.append('search', search.trim());
    }
    return request<PaginatedMatchResults>(
      `/api/reconciliations/sessions/${sessionId}/results?${params.toString()}`
    );
  },
  summary: (sessionId: string) =>
    request<SessionSummary>(`/api/reconciliations/sessions/${sessionId}/summary`),
  complete: (sessionId: string, force = false, note?: string) =>
    request<ReconciliationSession>(`/api/reconciliations/sessions/${sessionId}/complete`, {
      method: 'POST',
      body: JSON.stringify({ force, note }),
    }),
  reopen: (sessionId: string) =>
    request<ReconciliationSession>(`/api/reconciliations/sessions/${sessionId}/reopen`, { method: 'POST' }),
};

// Review API
export const reviewApi = {
  accept: (matchId: string, note?: string) =>
    request<MatchResult>(`/api/review/matches/${matchId}/accept`, {
      method: 'PATCH',
      body: JSON.stringify({ reviewer_note: note || null }),
    }),
  reject: (matchId: string, note?: string) =>
    request<MatchResult>(`/api/review/matches/${matchId}/reject`, {
      method: 'PATCH',
      body: JSON.stringify({ reviewer_note: note || null }),
    }),
  suggestions: (sessionId: string) =>
    request<SuggestedMatchList>(`/api/review/sessions/${sessionId}/suggestions`),
  reset: (matchId: string) =>
    request<MatchResult>(`/api/review/matches/${matchId}/reset`, { method: 'PATCH' }),
  manualLink: (prId: string, gstr2bId: string, note?: string) =>
    request<MatchResult>(`/api/review/matches/manual-link`, {
      method: 'POST',
      body: JSON.stringify({ pr_record_id: prId, gstr2b_record_id: gstr2bId, reviewer_note: note }),
    }),
};

// Reports API
/** Fetch a file with the bearer token (a plain <a href> cannot send it) and save it. */
async function downloadFile(path: string, fallbackName: string): Promise<string> {
  const res = await rawRequest(path, { method: 'GET' });
  const contentType = res.headers.get('Content-Type') || '';
  if (isHtmlResponse(contentType, '')) {
    const { baseUrl } = validateApiConfig(import.meta.env ?? {});
    const resolvedUrl = buildApiUrl(path, baseUrl);
    throw new ApiError(res.status || 502, formatHtmlErrorMessage(res.status || 200, resolvedUrl), {
      code: 'HTML_RESPONSE',
      contentType,
      url: resolvedUrl,
    });
  }
  const blob = await res.blob();
  const disposition = res.headers.get('Content-Disposition') || '';
  const match = /filename="?([^"]+)"?/i.exec(disposition);
  const filename = match?.[1] || fallbackName;

  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  return filename;
}

export const reportsApi = {
  /** Reconciliation workbook, generated fresh on every call. */
  download: (sessionId: string, sections?: ReportSection[] | null) =>
    downloadFile(buildReportDownloadPath(sessionId, sections), 'GST_Reconciliation.xlsx'),
  supplierFollowUps: (sessionId: string) =>
    request<SupplierFollowUpList>(`/api/reports/sessions/${sessionId}/supplier-followups`),
  /** Index + one sheet per supplier, or a single supplier's sheet when gstin is given. */
  downloadSupplierFollowUps: (sessionId: string, gstin?: string) =>
    downloadFile(
      `/api/reports/sessions/${sessionId}/supplier-followups/download${gstin ? `?gstin=${encodeURIComponent(gstin)}` : ''}`,
      'Supplier_Followup.xlsx'
    ),
};

// IMS (Invoice Management System) action list — decision support only
export const imsApi = {
  get: (sessionId: string) => request<ImsActionList>(`/api/ims/sessions/${sessionId}`),
  setAction: (recordId: string, action: ImsAction | null, note?: string) =>
    request<ImsItem>(`/api/ims/records/${recordId}`, {
      method: 'PATCH',
      body: JSON.stringify({ action, note: note || null }),
    }),
  download: (sessionId: string) => downloadFile(`/api/ims/sessions/${sessionId}/download`, 'IMS_Actions.xlsx'),
};

// Audit API
export const auditApi = {
  sessionLogs: (sessionId: string, page = 1, action?: string, pageSize = 50) =>
    request<{ items: AuditLog[]; total: number; page: number; page_size: number; total_pages: number }>(
      buildAuditLogsPath(sessionId, { page, pageSize, action })
    ),
};
