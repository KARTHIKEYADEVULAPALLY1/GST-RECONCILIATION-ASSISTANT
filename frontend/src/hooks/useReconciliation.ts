import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { sessionsApi, reviewApi } from '../api/client';
import { useToast } from '../components/ui/Toast';

// Query Keys
export const reconciliationKeys = {
  all: ['reconciliation'] as const,
  sessions: () => [...reconciliationKeys.all, 'sessions'] as const,
  session: (id: string) => [...reconciliationKeys.all, 'session', id] as const,
  summary: (id: string) => [...reconciliationKeys.all, 'summary', id] as const,
  results: (id: string, page: number, pageSize: number, statusFilter?: string, search?: string) =>
    [...reconciliationKeys.all, 'results', id, { page, pageSize, statusFilter, search }] as const,
};

// Fetch list of reconciliation sessions
export function useSessionsList(page = 1, pageSize = 20) {
  return useQuery({
    queryKey: [...reconciliationKeys.sessions(), page, pageSize],
    queryFn: () => sessionsApi.list(page, pageSize),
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
    mutationFn: (data: { period_month: number; period_year: number; name: string }) =>
      sessionsApi.create(data),
    onSuccess: () => {
      success('Reconciliation session created successfully', 'Session Created');
      queryClient.invalidateQueries({ queryKey: reconciliationKeys.sessions() });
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
    mutationFn: () => sessionsApi.runMatching(sessionId),
    onSuccess: (data) => {
      success(
        `Matching completed! ${data.total_matched} matched, ${data.total_mismatches} mismatches identified.`,
        'Matching Success'
      );
      queryClient.invalidateQueries({ queryKey: reconciliationKeys.session(sessionId) });
      queryClient.invalidateQueries({ queryKey: reconciliationKeys.summary(sessionId) });
      queryClient.invalidateQueries({ queryKey: reconciliationKeys.all });
    },
    onError: (err: Error) => {
      error(err.message || 'Error occurred while running matching engine', 'Matching Failed');
    },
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
