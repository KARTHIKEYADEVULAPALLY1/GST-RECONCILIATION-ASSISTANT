import { useAuthStore } from '../store/authStore';
import type { ReconciliationSession } from '../types';

/**
 * UI-side mirror of the backend role checks (the API remains the source of truth):
 * Viewers are read-only, Reviewers can upload/match/review, Admins can also force
 * sign-off, re-open completed sessions and delete drafts.
 */
export function usePermissions(session?: ReconciliationSession | null) {
  const role = useAuthStore((s) => s.user?.role ?? 'viewer');
  const isAdmin = role === 'admin';
  const canEdit = role === 'admin' || role === 'reviewer';
  const isLocked = session?.status === 'completed';
  return {
    role,
    isAdmin,
    canEdit,
    isLocked,
    /** Upload, run matching and review actions are allowed. */
    canModifySession: canEdit && !isLocked,
  };
}
