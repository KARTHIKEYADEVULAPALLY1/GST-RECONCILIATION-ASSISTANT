import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { sessionsApi, reviewApi, clientsApi } from '../api/client';
import { useToast } from '../components/ui/Toast';

// Query Keys
export const reconciliationKeys = {
  all: ['reconciliation'] as const,
  sessions: () => [...reconciliationKeys.all, 'sessions'] as const,
  sessionStats: (clientId?: string) => [...reconciliationKeys.all, 'session-stats', clientId ?? 'all'] as const,
  session: (id: string) => [...reconciliationKeys.all, 'session', id] as const,
  summary: (id: string) => [...reconciliationKeys.all, 'summary', id] as const,
  results: (id: string, page: number, pageSize: number, statusFilter?: string, search?: string) =>
    [...reconciliationKeys.all, 'results', id, { page, pageSize, statusFilter, search }] as const,
};

// Fetch list of reconciliation sessions (paginated + optional client/search filter)
export function useSessionsList(page = 1, pageSize = 20, clientId?: string, search?: string) {
  return useQuery({
    queryKey: [...reconciliationKeys.sessions(), page, pageSize, clientId ?? 'all', search ?? ''],
    queryFn: () => sessionsApi.list(page, pageSize, clientId, search),
  });
}

// Fetch accurate backend-aggregated dashboard session KPIs across all pages
export function useSessionDashboardStats(clientId?: string) {
  return useQuery({
    queryKey: reconciliationKeys.sessionStats(clientId),
    queryFn: () => sessionsApi.stats(clientId),
  });
}

// Suggested pairs for unmatched records (refreshed whenever review data changes)
export function useSuggestions(sessionId: string, enabled = true) {
  return useQuery({
    queryKey: [...reconciliationKeys.all, 'suggestions', sessionId] as const,
    queryFn: () => reviewApi.suggestions(sessionId),
    enabled: Boolean(sessionId) && enabled,
  });
}

// The firm's clients
export const clientKeys = {
  all: ['clients'] as const,
  list: (includeInactive: boolean) => ['clients', { includeInactive }] as const,
};

export function useClients(includeInactive = false) {
  return useQuery({
    queryKey: clientKeys.list(includeInactive),
    queryFn: () => clientsApi.list({ includeInactive }),
  });
}

// Fetch single session details
export function useSession(sessionId: string) {
  return useQuery({
    queryKey: reconciliationKeys.session(sessionId),
    queryFn: () => sessionsApi.get(sessionId),
    enabled: Boolean(sessionId),
  });
}

// Fetch session summary stats
export function useSessionSummary(sessionId: string) {
  return useQuery({
    queryKey: reconciliationKeys.summary(sessionId),
    queryFn: () => sessionsApi.summary(sessionId),
    enabled: Boolean(sessionId),
  });
}

// Fetch match results with pagination and filtering
export function useMatchResults(
  sessionId: string,
  page = 1,
  pageSize = 50,
  statusFilter?: string,
  search?: string
) {
  return useQuery({
    queryKey: reconciliationKeys.results(sessionId, page, pageSize, statusFilter, search),
    queryFn: () => sessionsApi.results(sessionId, page, pageSize, statusFilter, search),
    enabled: Boolean(sessionId),
  });
}

// Create a new reconciliation session
export function useCreateSession() {
  const queryClient = useQueryClient();
  const { success, error } = useToast();

  return useMutation({
    mutationFn: (data: { client_id: string; period_month: number; period_year: number; name: string }) =>
      sessionsApi.create(data),
    onSuccess: () => {
      success('Reconciliation session created successfully', 'Session Created');
      queryClient.invalidateQueries({ queryKey: reconciliationKeys.sessions() });
      queryClient.invalidateQueries({ queryKey: clientKeys.all });
    },
    onError: (err: Error) => {
      error(err.message || 'Failed to create reconciliation session', 'Error');
    },
  });
}

// Run matching algorithm
export function useRunMatching(sessionId: string) {
  const queryClient = useQueryClient();
  const { success, error } = useToast();

  return useMutation({
    mutationFn: (tolerance: string = '0.00') => sessionsApi.runMatching(sessionId, tolerance),
    onSuccess: (summary) => {
      success(
        `${summary.matched} matched, ${summary.amount_mismatch} mismatches, ` +
          `${summary.pr_only} only in PR, ${summary.gstr2b_only} only in GSTR-2B.`,
        'Matching complete'
      );
      queryClient.invalidateQueries({ queryKey: reconciliationKeys.all });
    },
    onError: (err: Error) => {
      error(err.message || 'Error occurred while running matching engine', 'Matching Failed');
    },
  });
}

// Upload rejections + cross-record validation warnings
export function useValidationPreview(sessionId: string, enabled = true) {
  return useQuery({
    queryKey: [...reconciliationKeys.all, 'validation', sessionId] as const,
    queryFn: () => sessionsApi.validationPreview(sessionId),
    enabled: Boolean(sessionId) && enabled,
  });
}

// Sign-off: complete (lock) or re-open a session
export function useCompleteSession(sessionId: string) {
  const queryClient = useQueryClient();
  const { success, error } = useToast();
  return useMutation({
    mutationFn: ({ force, note }: { force?: boolean; note?: string }) =>
      sessionsApi.complete(sessionId, Boolean(force), note),
    onSuccess: () => {
      success('Reconciliation signed off and locked', 'Session completed');
      queryClient.invalidateQueries({ queryKey: reconciliationKeys.all });
    },
    onError: (err: Error) => error(err.message || 'Could not complete session', 'Sign-off blocked'),
  });
}

export function useReopenSession(sessionId: string) {
  const queryClient = useQueryClient();
  const { success, error } = useToast();
  return useMutation({
    mutationFn: () => sessionsApi.reopen(sessionId),
    onSuccess: () => {
      success('Session re-opened for review', 'Session re-opened');
      queryClient.invalidateQueries({ queryKey: reconciliationKeys.all });
    },
    onError: (err: Error) => error(err.message || 'Could not re-open session', 'Error'),
  });
}

// Undo an accept/reject decision
export function useResetReview(sessionId?: string) {
  const queryClient = useQueryClient();
  const { success, error } = useToast();
  return useMutation({
    mutationFn: (matchId: string) => reviewApi.reset(matchId),
    onSuccess: () => {
      success('Review decision undone', 'Reset');
      if (sessionId) {
        queryClient.invalidateQueries({ queryKey: reconciliationKeys.summary(sessionId) });
      }
      queryClient.invalidateQueries({ queryKey: reconciliationKeys.all });
    },
    onError: (err: Error) => error(err.message || 'Failed to reset review', 'Error'),
  });
}

// Accept a match / discrepancy
export function useAcceptMatch(sessionId?: string) {
  const queryClient = useQueryClient();
  const { success, error } = useToast();

  return useMutation({
    mutationFn: ({ matchId, note }: { matchId: string; note?: string }) =>
      reviewApi.accept(matchId, note),
    onSuccess: () => {
      success('Record marked as Accepted by reviewer', 'Reviewed');
      if (sessionId) {
        queryClient.invalidateQueries({ queryKey: reconciliationKeys.summary(sessionId) });
      }
      queryClient.invalidateQueries({ queryKey: reconciliationKeys.all });
    },
    onError: (err: Error) => {
      error(err.message || 'Failed to accept record', 'Error');
    },
  });
}

// Reject a match / discrepancy
export function useRejectMatch(sessionId?: string) {
  const queryClient = useQueryClient();
  const { success, error } = useToast();

  return useMutation({
    mutationFn: ({ matchId, note }: { matchId: string; note?: string }) =>
      reviewApi.reject(matchId, note),
    onSuccess: () => {
      success('Record marked as Rejected by reviewer', 'Reviewed');
      if (sessionId) {
        queryClient.invalidateQueries({ queryKey: reconciliationKeys.summary(sessionId) });
      }
      queryClient.invalidateQueries({ queryKey: reconciliationKeys.all });
    },
    onError: (err: Error) => {
      error(err.message || 'Failed to reject record', 'Error');
    },
  });
}

// Manually link PR record with GSTR-2B record
export function useManualLink(sessionId?: string) {
  const queryClient = useQueryClient();
  const { success, error } = useToast();

  return useMutation({
    mutationFn: ({
      prId,
      gstr2bId,
      note,
    }: {
      prId: string;
      gstr2bId: string;
      note?: string;
    }) => reviewApi.manualLink(prId, gstr2bId, note),
    onSuccess: () => {
      success('PR and GSTR-2B records successfully linked manually', 'Records Linked');
      if (sessionId) {
        queryClient.invalidateQueries({ queryKey: reconciliationKeys.summary(sessionId) });
      }
      queryClient.invalidateQueries({ queryKey: reconciliationKeys.all });
    },
    onError: (err: Error) => {
      error(err.message || 'Failed to link records', 'Error');
    },
  });
}
