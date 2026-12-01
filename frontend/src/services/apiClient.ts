/**
 * API client service configuration.
 * Re-exports the API client, error extractors, and authentication endpoints targeting the FastAPI backend.
 */

export * from '../api/client';
export {
  authApi,
  sessionsApi,
  reviewApi,
  reportsApi,
  auditApi,
  ApiError,
  extractErrorMessage,
} from '../api/client';

export default {
  auth: () => import('../api/client').then((m) => m.authApi),
  sessions: () => import('../api/client').then((m) => m.sessionsApi),
  review: () => import('../api/client').then((m) => m.reviewApi),
  reports: () => import('../api/client').then((m) => m.reportsApi),
  audit: () => import('../api/client').then((m) => m.auditApi),
};


