import { useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { CheckCircle2, AlertCircle } from 'lucide-react';
import AuthShell from '../components/layout/AuthShell';
import { authApi, extractErrorMessage } from '../api/client';
import { useAuthStore } from '../store/authStore';

export default function VerifyEmailPage() {
  const [params] = useSearchParams();
  const token = params.get('token') || '';
  const { isAuthenticated, setUser } = useAuthStore();
  const [state, setState] = useState<{ ok: boolean; message: string } | null>(null);
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return; // StrictMode runs effects twice; a token is single-use
    started.current = true;
    if (!token) {
      setState({ ok: false, message: 'This link is incomplete. Please open the link from the email again.' });
      return;
    }
    authApi
      .verifyEmail(token)
      .then(async (res) => {
        setState({ ok: true, message: res.message });
        if (useAuthStore.getState().isAuthenticated) {
          try {
            setUser(await authApi.me());
          } catch {
            // not signed in on this device: nothing to refresh
          }
        }
      })
      .catch((err) => setState({ ok: false, message: extractErrorMessage(err).message.replace(/^\[HTTP \d+\]\s*/, '') }));
  }, [token, setUser]);

  return (
    <AuthShell title="Confirm your email">
      {!state ? (
        <p className="text-sm text-gray-600 mt-4">Confirming…</p>
      ) : (
        <p className={`mt-4 p-3.5 rounded-lg border text-sm flex gap-2.5 ${state.ok ? 'bg-green-50 border-green-200 text-green-800' : 'bg-red-50 border-red-200 text-red-700'}`}>
          {state.ok ? <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" /> : <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />}
          <span>{state.message}</span>
        </p>
      )}
      <p className="mt-6 text-xs text-gray-500 text-center">
        <Link to={isAuthenticated ? '/dashboard' : '/login'} className="text-blue-600 font-semibold hover:underline">
          {isAuthenticated ? 'Go to the dashboard' : 'Go to sign in'}
        </Link>
        {!state?.ok && isAuthenticated && <span> · you can send a new link from the banner in the app</span>}
      </p>
    </AuthShell>
  );
}
