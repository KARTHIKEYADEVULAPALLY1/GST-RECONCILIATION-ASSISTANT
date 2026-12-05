import {
  buildApiUrl,
  formatHtmlErrorMessage,
  isHtmlResponse,
  validateApiConfig,
  type ApiEnvLike,
} from './config.ts';

export class ApiError extends Error {
  public status: number;
  public detail?: unknown;
  public response?: {
    status: number;
    statusText?: string;
    data?: unknown;
  };
  public isAxiosError?: boolean;

  constructor(
    status: number,
    message: string,
    detail?: unknown,
    responseObj?: { status: number; statusText?: string; data?: unknown }
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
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
      if (!isHtmlResponse('', data)) {
        serverMessage = data.trim();
      }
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

export async function toApiError(res: Response, url: string, logDev = false): Promise<ApiError> {
  const contentType = res.headers.get('content-type') || '';
  let errorBody: any = null;
  let rawText = '';
  try {
    rawText = await res.text();
    if (rawText && rawText.trim() && !isHtmlResponse(contentType, rawText)) {
      try {
        errorBody = JSON.parse(rawText);
      } catch {
        // Response body is plain text rather than JSON
      }
    }
  } catch {
    // Stream read failed
  }

  const htmlReturned = isHtmlResponse(contentType, rawText);
  let errorMessage = '';

  if (errorBody) {
    if (Array.isArray(errorBody.errors) && errorBody.detail === 'Validation error') {
      errorMessage = errorBody.errors
        .map((e: any) => [Array.isArray(e?.loc) ? e.loc.slice(1).join('.') : '', e?.msg].filter(Boolean).join(': '))
        .join('; ');
    } else if (typeof errorBody.detail === 'string') {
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
    if (htmlReturned) {
      errorMessage = formatHtmlErrorMessage(res.status, url);
    } else if (rawText && rawText.trim()) {
      errorMessage = rawText.trim();
    } else if (res.status === 401) {
      errorMessage = 'Incorrect email or password. Please verify your credentials.';
    } else if (res.status === 403) {
      errorMessage = 'Access denied. Your account is inactive or lacks permissions.';
    } else if (res.status === 404) {
      errorMessage = `API endpoint not found: ${url}`;
    } else if (res.status === 502 || res.status === 503 || res.status === 504) {
      errorMessage = 'Backend service is temporarily unavailable (Bad Gateway / Timeout).';
    } else {
      errorMessage = `HTTP error ${res.status}: ${res.statusText || 'Request failed'}`;
    }
  }

  const safeData = htmlReturned ? { code: 'HTML_RESPONSE', message: errorMessage } : errorBody || rawText;
  const responseObj = {
    status: res.status,
    statusText: res.statusText,
    data: safeData,
  };

  if (logDev) {
    console.error(`[API Error ${res.status}] ${url}:`, { message: errorMessage, response: responseObj });
  }

  return new ApiError(res.status, errorMessage, safeData, responseObj);
}

export async function parseJsonResponse<T>(res: Response, url: string): Promise<T> {
  if (res.status === 204 || res.status === 205) {
    return undefined as T;
  }

  const contentType = res.headers.get('content-type') || '';
  const rawText = await res.text();

  if (isHtmlResponse(contentType, rawText)) {
    throw new ApiError(res.status || 502, formatHtmlErrorMessage(res.status || 200, url), {
      code: 'HTML_RESPONSE',
      contentType,
      url,
    });
  }

  if (!rawText.trim()) {
    throw new ApiError(res.status || 502, `The API server returned an empty response from ${url}.`, {
      code: 'EMPTY_JSON_RESPONSE',
      contentType,
      url,
    });
  }

  try {
    return JSON.parse(rawText) as T;
  } catch {
    throw new ApiError(
      res.status || 502,
      `Received an invalid (non-JSON) response from ${url}. Ensure VITE_API_URL points to the backend API.`,
      {
        code: 'INVALID_JSON_RESPONSE',
        contentType,
        url,
        snippet: rawText.slice(0, 200),
      }
    );
  }
}

export interface HttpRequesterDeps {
  getEnv: () => ApiEnvLike;
  getToken: () => string | null;
  onUnauthorized?: (path: string) => void;
  fetchImpl?: typeof fetch;
}

export function createHttpClient(deps: HttpRequesterDeps) {
  const doFetch = deps.fetchImpl ?? fetch;

  async function rawRequest(path: string, options: RequestInit = {}): Promise<Response> {
    const env = deps.getEnv();
    const { baseUrl, error: configError } = validateApiConfig(env);
    if (configError) {
      throw new ApiError(0, configError, { code: 'MISSING_API_CONFIG' });
    }

    const token = deps.getToken();
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      ...(options.headers as Record<string, string>),
    };
    if (token) {
      headers['Authorization'] = `Bearer ${token}`;
    }
    if (typeof FormData !== 'undefined' && options.body instanceof FormData) {
      delete headers['Content-Type'];
    }

    const url = buildApiUrl(path, baseUrl);
    let res: Response;
    try {
      res = await doFetch(url, { ...options, headers });
    } catch (networkErr: any) {
      const networkMsg =
        networkErr?.message === 'Failed to fetch'
          ? 'Unable to reach the backend server. Please verify that the API service is running.'
          : networkErr?.message || 'Network error occurred. Please check your connection.';
      throw new ApiError(0, networkMsg, networkErr);
    }

    if (res.status === 401 && deps.onUnauthorized) {
      deps.onUnauthorized(path);
    }
    if (!res.ok) {
      throw await toApiError(res, url, Boolean(env.DEV));
    }
    return res;
  }

  async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
    const env = deps.getEnv();
    const { baseUrl } = validateApiConfig(env);
    const url = buildApiUrl(path, baseUrl);
    const res = await rawRequest(path, options);
    return parseJsonResponse<T>(res, url);
  }

  return { rawRequest, request };
}
