import { useAuthStore } from '../store/authStore';
import type {
  User,
  ReconciliationSession,
  MatchResult,
  SessionSummary,
  PaginatedMatchResults,
  PaginatedSessions,
  AuditLog,
  ParseError,
} from '../types';

const BASE_URL = import.meta.env.VITE_API_URL || '';

export class ApiError extends Error {
  public response?: {
    status: number;
    statusText?: string;
    data?: unknown;
  };
  public isAxiosError?: boolean;

  constructor(
    public status: number,
    message: string,
    public detail?: unknown,
    responseObj?: { status: number; statusText?: string; data?: unknown }
  ) {
    super(message);
    this.name = 'ApiError';
    this.isAxiosError = true;
    this.response = responseObj || {
      status,
      statusText: status === 200 ? 'OK' : `HTTP ${status}`,
      data: detail,
    };
  }
}

/**
 * Extracts a human-readable error message, HTTP status code, and raw details
 * from any error object (Fetch ApiError, AxiosError, standard Error, or string).
 */
export function extractErrorMessage(err: unknown): {
  message: string;
  statusCode?: number;
  details?: unknown;
} {
  if (!err) {
    return { message: 'An unexpected error occurred. Please try again.' };
  }

  const anyErr = err as any;

  // 1. Axios-style error or ApiError with response object
  if (anyErr?.response || anyErr?.isAxiosError) {
    const status = anyErr.response?.status ?? anyErr.status;
    const data = anyErr.response?.data ?? anyErr.detail;

    let serverMessage = '';
    if (typeof data === 'string' && data.trim()) {
      serverMessage = data.trim();
    } else if (data && typeof data === 'object') {
      if (typeof data.detail === 'string') {
        serverMessage = data.detail;
      } else if (Array.isArray(data.detail)) {
        serverMessage = data.detail
          .map((e: any) => e?.msg || (typeof e === 'string' ? e : JSON.stringify(e)))
          .join(', ');
      } else if (typeof data.error_description === 'string') {
        serverMessage = data.error_description;
      } else if (typeof data.error === 'string') {
        serverMessage = data.error;
      } else if (typeof data.message === 'string') {
        serverMessage = data.message;
      } else if (Array.isArray(data.errors)) {
        serverMessage = data.errors
          .map((e: any) => e?.msg || e?.message || (typeof e === 'string' ? e : JSON.stringify(e)))
          .join(', ');
      }
    }

    if (!serverMessage && anyErr.message && !anyErr.message.includes('object Object')) {
      serverMessage = anyErr.message;
    }

    const finalMessage = serverMessage || (status ? `HTTP ${status} error response` : 'Request failed');
    return {
      message: status ? `[HTTP ${status}] ${finalMessage}` : finalMessage,
      statusCode: status,
      details: data || anyErr.response,
    };
  }

  // 2. ApiError instance
  if (err instanceof ApiError) {
    const status = err.status;
    const msg = err.message;
    return {
      message: status > 0 ? `[HTTP ${status}] ${msg}` : msg,
      statusCode: status,
      details: err.detail || err.response,
    };
  }

  // 3. Standard JS Error
  if (err instanceof Error) {
    const isNetwork =
      err.message === 'Failed to fetch' ||
      err.name === 'TypeError' ||
      (err as any).code === 'ERR_NETWORK';
    const msg = isNetwork
      ? 'Unable to connect to the backend server. Please check your network connection and ensure the API server is running.'
      : err.message;
    return { message: msg, details: err.stack };
  }

  // 4. String error
  if (typeof err === 'string') {
    return { message: err };
  }

  return { message: String(err), details: err };
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = useAuthStore.getState().accessToken;
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(options.headers as Record<string, string>),
  };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  // Remove Content-Type for FormData (browser sets boundary automatically)
  if (options.body instanceof FormData) {
    delete headers['Content-Type'];
  }
  // Ensure path starts with /api and normalize with BASE_URL
  const apiPath = path.startsWith('/api') ? path : `/api${path.startsWith('/') ? path : `/${path}`}`;
  const url = BASE_URL ? `${BASE_URL.replace(/\/+$/, '')}${apiPath}` : apiPath;

  let res: Response;
  try {
    res = await fetch(url, { ...options, headers });
  } catch (networkErr: any) {
    const networkMsg =
      networkErr?.message === 'Failed to fetch'
        ? `Unable to connect to the backend server at ${url}. Please verify that the API service is running on port 8000.`
        : networkErr?.message || 'Network error occurred. Please check your connection.';
    console.error(`[API Network Error] ${url}:`, networkErr);
    throw new ApiError(0, networkMsg, networkErr);
  }

  if (!res.ok) {
    let errorBody: any = null;
    let rawText = '';
    try {
      rawText = await res.text();
      if (rawText && rawText.trim()) {
        try {
          errorBody = JSON.parse(rawText);
        } catch {
          // Response body is plain text or HTML
        }
      }
    } catch {
      // Stream read failed
    }

    let errorMessage = '';

    if (errorBody) {
      if (typeof errorBody.detail === 'string') {
        errorMessage = errorBody.detail;
      } else if (Array.isArray(errorBody.detail)) {
        errorMessage = errorBody.detail
          .map((e: any) => e?.msg || (typeof e === 'string' ? e : JSON.stringify(e)))
          .join(', ');
      } else if (typeof errorBody.error_description === 'string') {
        errorMessage = errorBody.error_description;
      } else if (typeof errorBody.error === 'string') {
        errorMessage = errorBody.error;
      } else if (typeof errorBody.message === 'string') {
        errorMessage = errorBody.message;
      } else if (Array.isArray(errorBody.errors)) {
        errorMessage = errorBody.errors
          .map((e: any) => e?.msg || e?.message || (typeof e === 'string' ? e : JSON.stringify(e)))
          .join(', ');
      }
    }

    if (!errorMessage) {
      if (rawText && rawText.trim() && !rawText.startsWith('<!DOCTYPE') && !rawText.startsWith('<html')) {
        errorMessage = rawText.trim();
      } else if (res.status === 401) {
        errorMessage = 'Incorrect email or password. Please verify your credentials.';
      } else if (res.status === 403) {
        errorMessage = 'Access denied. Your account is inactive or lacks permissions.';
      } else if (res.status === 404) {
        errorMessage = `API endpoint not found: ${url}`;
      } else if (res.status === 502 || res.status === 504) {
        errorMessage = 'Backend service is temporarily unavailable (Bad Gateway / Timeout).';
      } else {
        errorMessage = `HTTP error ${res.status}: ${res.statusText || 'Request failed'}`;
      }
    }

    const responseObj = {
      status: res.status,
      statusText: res.statusText,
      data: errorBody || rawText,
    };

    console.error(`[API Error ${res.status}] ${url}:`, {
      status: res.status,
      statusText: res.statusText,
      message: errorMessage,
      response: responseObj,
    });

    throw new ApiError(res.status, errorMessage, errorBody || rawText, responseObj);
  }

  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

// Auth API
export const authApi = {
  login: (email: string, password: string) => {
    const form = new URLSearchParams();
    form.append('grant_type', 'password');
    form.append('username', email.trim());
    form.append('password', password);
    form.append('email', email.trim());
    return request<{ access_token: string; token_type: string; user: User }>(
      '/api/auth/token',
      {
        method: 'POST',
        body: form.toString(),
        headers: { 'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8' },
      }
    );
  },
  loginJson: (email: string, password: string) => {
    return request<{ access_token: string; token_type: string; user: User }>(
      '/api/auth/token',
      {
        method: 'POST',
        body: JSON.stringify({ email: email.trim(), username: email.trim(), password }),
        headers: { 'Content-Type': 'application/json' },
      }
    );
  },
  me: () => request<User>('/api/auth/me'),
};

// Sessions API
export const sessionsApi = {
  list: (page = 1, pageSize = 20) =>
    request<PaginatedSessions | ReconciliationSession[]>(
      `/api/reconciliations/sessions?page=${page}&page_size=${pageSize}`
    ),
  create: (data: { period_month: number; period_year: number; name: string }) =>
    request<ReconciliationSession>('/api/reconciliations/sessions', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  get: (id: string) =>
    request<ReconciliationSession>(`/api/reconciliations/sessions/${id}`),
  uploadPR: (sessionId: string, file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return request<{ message: string; record_count: number; errors: ParseError[] }>(
      `/api/reconciliations/sessions/${sessionId}/upload/pr`,
      { method: 'POST', body: fd }
    );
  },
  uploadGSTR2B: (sessionId: string, file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return request<{ message: string; record_count: number; errors: ParseError[] }>(
      `/api/reconciliations/sessions/${sessionId}/upload/gstr2b`,
      { method: 'POST', body: fd }
    );
  },
  runMatching: (sessionId: string) =>
    request<{ message: string; total_matched: number; total_mismatches: number }>(
      `/api/reconciliations/sessions/${sessionId}/run-matching`,
      { method: 'POST' }
    ),
  results: (
    sessionId: string,
    page = 1,
    pageSize = 50,
    statusFilter?: string,
    search?: string
  ) => {
    const params = new URLSearchParams({
      page: page.toString(),
      page_size: pageSize.toString(),
    });
    if (statusFilter && statusFilter !== 'all') {
      params.append('status', statusFilter);
      params.append('match_status', statusFilter);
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
};

// Review API
export const reviewApi = {
  accept: (matchId: string, note?: string) =>
    request<MatchResult>(`/api/review/matches/${matchId}/accept`, {
      method: 'PATCH',
      body: JSON.stringify({ reviewer_note: note }),
    }),
  reject: (matchId: string, note?: string) =>
    request<MatchResult>(`/api/review/matches/${matchId}/reject`, {
      method: 'PATCH',
      body: JSON.stringify({ reviewer_note: note }),
    }),
  manualLink: (prId: string, gstr2bId: string, note?: string) =>
    request<MatchResult>(`/api/review/matches/manual-link`, {
      method: 'POST',
      body: JSON.stringify({
        pr_record_id: prId,
        gstr2b_record_id: gstr2bId,
        reviewer_note: note,
      }),
    }),
};

// Reports API
export const reportsApi = {
  generate: (sessionId: string, sections?: string[]) =>
    request<{ download_url: string }>(`/api/reports/sessions/${sessionId}/generate`, {
      method: 'POST',
      body: JSON.stringify({ sections: sections || [] }),
    }),
  downloadUrl: (sessionId: string) => `/api/reports/sessions/${sessionId}/download`,
};

// Audit API
export const auditApi = {
  sessionLogs: (sessionId: string, page = 1) =>
    request<{ items: AuditLog[]; total: number }>(
      `/api/audit/sessions/${sessionId}/logs?page=${page}`
    ),
};
