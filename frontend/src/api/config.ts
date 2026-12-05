export interface ApiEnvLike {
  VITE_API_URL?: string;
  VITE_ALLOW_SAME_ORIGIN_API?: string;
  PROD?: boolean;
  DEV?: boolean;
}

export interface ApiConfigResult {
  baseUrl: string;
  error: string | null;
}

/**
 * Validates and normalizes ``VITE_API_URL`` for runtime requests and production Vite builds.
 * Same-origin deployments (Vite dev proxy or Docker nginx) may omit ``VITE_API_URL`` when
 * not in production or when ``VITE_ALLOW_SAME_ORIGIN_API=true``.
 */
export function validateApiConfig(env: ApiEnvLike): ApiConfigResult {
  const raw = (env.VITE_API_URL ?? '').trim();
  const allowSameOrigin = (env.VITE_ALLOW_SAME_ORIGIN_API ?? '').trim().toLowerCase() === 'true';
  const isProd = Boolean(env.PROD);

  if (!raw) {
    if (isProd && !allowSameOrigin) {
      return {
        baseUrl: '',
        error:
          'Missing API configuration: VITE_API_URL is not configured for this production build. ' +
          'Set VITE_API_URL to your backend API origin and rebuild.',
      };
    }
    return { baseUrl: '', error: null };
  }

  let parsed: URL;
  try {
    parsed = new URL(raw);
  } catch {
    return {
      baseUrl: '',
      error: `Invalid API configuration: VITE_API_URL ("${raw}") must be an absolute http:// or https:// URL.`,
    };
  }

  if ((parsed.protocol !== 'http:' && parsed.protocol !== 'https:') || !parsed.hostname) {
    return {
      baseUrl: '',
      error: `Invalid API configuration: VITE_API_URL ("${raw}") must use http:// or https:// with a valid hostname.`,
    };
  }

  const cleanBase = raw.replace(/\/+$/, '').replace(/\/api$/, '');
  return { baseUrl: cleanBase, error: null };
}

export function buildApiUrl(path: string, baseUrl: string): string {
  const apiPath = path.startsWith('/api') ? path : `/api${path.startsWith('/') ? path : `/${path}`}`;
  if (!baseUrl) return apiPath;
  const cleanBase = baseUrl.replace(/\/+$/, '').replace(/\/api$/, '');
  return `${cleanBase}${apiPath}`;
}

export function isHtmlResponse(contentType: string | null | undefined, bodyText: string | null | undefined): boolean {
  const ct = (contentType ?? '').toLowerCase();
  if (ct.includes('text/html') || ct.includes('application/xhtml+xml')) {
    return true;
  }
  const trimmed = (bodyText ?? '').trimStart();
  return /^<\s*(?:!doctype\b|html\b|head\b|body\b)/i.test(trimmed);
}

export function formatHtmlErrorMessage(status: number, url: string): string {
  if (status >= 200 && status < 300) {
    return (
      `Received an HTML page instead of JSON from ${url}. ` +
      'Verify that VITE_API_URL points to the backend server and /api routes are not falling back to index.html.'
    );
  }
  if (status === 404) {
    return (
      `API endpoint returned an HTML 404 page instead of JSON (${url}). ` +
      'Check VITE_API_URL and backend route configuration.'
    );
  }
  if (status === 502 || status === 503 || status === 504) {
    return (
      `Backend service is temporarily unavailable (HTTP ${status}). ` +
      'If running on Render, the service may be waking up—please retry shortly.'
    );
  }
  return `Server returned an unexpected HTML response (HTTP ${status}) instead of JSON from ${url}.`;
}

export interface AuditActionOption {
  value: string;
  label: string;
}

export interface AuditActionGroup {
  label: string;
  options: AuditActionOption[];
}

export const AUDIT_ACTION_GROUPS: AuditActionGroup[] = [
  {
    label: 'Session & Files',
    options: [
      { value: 'session_created', label: 'Session Created' },
      { value: 'file_uploaded', label: 'File Uploaded' },
      { value: 'matching_started', label: 'Matching Started' },
      { value: 'matching_completed', label: 'Matching Completed' },
      { value: 'session_completed', label: 'Session Signed Off (Completed)' },
      { value: 'session_reopened', label: 'Session Reopened' },
      { value: 'session_deleted', label: 'Session Deleted' },
    ],
  },
  {
    label: 'Review & Manual Links',
    options: [
      { value: 'match_accepted', label: 'Match Accepted' },
      { value: 'match_rejected', label: 'Match Rejected' },
      { value: 'match_review_reset', label: 'Review Undone (Reset)' },
      { value: 'manual_link_created', label: 'Manual Link Created' },
    ],
  },
  {
    label: 'Reports & IMS',
    options: [
      { value: 'report_generated', label: 'Report / Workbook Downloaded' },
      { value: 'ims_action_set', label: 'IMS Override Set' },
    ],
  },
  {
    label: 'Retention, Clients & Team',
    options: [
      { value: 'legal_hold_set', label: 'Legal Hold Placed' },
      { value: 'legal_hold_released', label: 'Legal Hold Released' },
      { value: 'retention_updated', label: 'Retention Settings Updated' },
      { value: 'retention_deleted', label: 'Expired Session Deleted' },
      { value: 'client_created', label: 'Client Created' },
      { value: 'client_updated', label: 'Client Updated / Archived' },
      { value: 'user_created', label: 'User Created' },
      { value: 'user_updated', label: 'User Updated / Password Changed' },
      { value: 'user_anonymised', label: 'Former User Anonymised' },
    ],
  },
];

export const ALL_AUDIT_ACTIONS: string[] = AUDIT_ACTION_GROUPS.flatMap((g) => g.options.map((o) => o.value));

export function buildReportDownloadPath(sessionId: string, sections?: string[] | null): string {
  const base = `/api/reports/sessions/${sessionId}/download`;
  if (sections == null) {
    return base;
  }
  if (sections.length === 0) {
    return `${base}?include_sections=false`;
  }
  const params = new URLSearchParams();
  sections.forEach((s) => params.append('sections', s));
  return `${base}?${params.toString()}`;
}

export function buildAuditLogsPath(
  sessionId: string,
  opts: { page?: number; pageSize?: number; action?: string } = {}
): string {
  const params = new URLSearchParams();
  params.set('page', String(opts.page ?? 1));
  if (opts.pageSize !== undefined) {
    params.set('page_size', String(opts.pageSize));
  }
  if (opts.action && opts.action !== 'all') {
    params.set('action', opts.action);
  }
  return `/api/audit/sessions/${sessionId}/logs?${params.toString()}`;
}

export function buildSessionsListPath(
  opts: { page?: number; pageSize?: number; clientId?: string; search?: string } = {}
): string {
  const params = new URLSearchParams();
  params.set('page', String(opts.page ?? 1));
  params.set('page_size', String(opts.pageSize ?? 20));
  if (opts.clientId) {
    params.set('client_id', opts.clientId);
  }
  if (opts.search && opts.search.trim()) {
    params.set('search', opts.search.trim());
  }
  return `/api/reconciliations/sessions?${params.toString()}`;
}

export function buildSessionStatsPath(clientId?: string): string {
  if (clientId) {
    return `/api/reconciliations/sessions/stats?client_id=${encodeURIComponent(clientId)}`;
  }
  return '/api/reconciliations/sessions/stats';
}
