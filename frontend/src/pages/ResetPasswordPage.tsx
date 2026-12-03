import React, { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { AlertCircle } from 'lucide-react';
import AuthShell from '../components/layout/AuthShell';
import PasswordInput from '../components/ui/PasswordInput';
import { authApi, extractErrorMessage } from '../api/client';
import { useAuthStore } from '../store/authStore';

export default function ResetPasswordPage() {
  const [params] = useSearchParams();
  const token = params.get('token') || '';
  const navigate = useNavigate();
  const login = useAuthStore((s) => s.login);
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [error, setError] = useState<string | null>(token ? null : 'This link is incomplete. Please open the link from the email again.');
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (password !== confirm) {
      setError('Passwords do not match.');
      return;
    }
    setBusy(true);
    try {
      const res = await authApi.resetPassword(token, password);
      login(res.access_token, res.user);
      navigate('/dashboard');
    } catch (err) {
      setError(extractErrorMessage(err).message.replace(/^\[HTTP \d+\]\s*/, ''));
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell title="Choose a new password" subtitle="You'll be signed in, and any other devices will be signed out.">
      <form onSubmit={submit} className="space-y-4">
        {error && (
          <p className="p-3 rounded-lg bg-red-50 border border-red-200 text-xs text-red-700 flex gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" /> {error}
          </p>
        )}
        <div>
          <label htmlFor="rp-new" className="block text-xs font-semibold text-gray-700 uppercase tracking-wider mb-1.5">New password</label>
          <PasswordInput id="rp-new" required minLength={8} maxLength={128} value={password}
            onChange={(e) => setPassword(e.target.value)} placeholder="At least 8 characters" autoComplete="new-password" />
        </div>
        <div>
          <label htmlFor="rp-confirm" className="block text-xs font-semibold text-gray-700 uppercase tracking-wider mb-1.5">Confirm new password</label>
          <PasswordInput id="rp-confirm" required minLength={8} maxLength={128} value={confirm}
            onChange={(e) => setConfirm(e.target.value)} autoComplete="new-password" />
        </div>
        <button type="submit" disabled={busy || !token}
          className="w-full py-2.5 rounded-lg text-sm font-semibold text-white bg-blue-600 hover:bg-blue-700 disabled:opacity-50">
          {busy ? 'Saving…' : 'Save new password'}
        </button>
      </form>
      <p className="mt-6 text-xs text-gray-500 text-center">
        Link expired? <Link to="/forgot-password" className="text-blue-600 font-semibold hover:underline">Request a new one</Link>
      </p>
    </AuthShell>
  );
}
