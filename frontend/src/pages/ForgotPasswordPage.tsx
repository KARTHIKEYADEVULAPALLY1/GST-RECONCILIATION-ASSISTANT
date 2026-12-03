import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { Mail, CheckCircle2, AlertCircle } from 'lucide-react';
import AuthShell from '../components/layout/AuthShell';
import { authApi, extractErrorMessage } from '../api/client';

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState('');
  const [sent, setSent] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      setSent((await authApi.forgotPassword(email)).message);
    } catch (err) {
      setError(extractErrorMessage(err).message.replace(/^\[HTTP \d+\]\s*/, ''));
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell title="Reset your password" subtitle="We'll email you a link to choose a new password.">
      {sent ? (
        <div className="p-3.5 rounded-lg bg-green-50 border border-green-200 text-xs text-green-800 flex gap-2.5">
          <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
          <span>{sent}</span>
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-4">
          {error && (
            <p className="p-3 rounded-lg bg-red-50 border border-red-200 text-xs text-red-700 flex gap-2">
              <AlertCircle className="w-4 h-4 shrink-0" /> {error}
            </p>
          )}
          <div>
            <label htmlFor="fp-email" className="block text-xs font-semibold text-gray-700 uppercase tracking-wider mb-1.5">
              Work email address
            </label>
            <div className="relative">
              <Mail className="w-4 h-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input id="fp-email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)}
                autoComplete="email" placeholder="you@yourfirm.com"
                className="w-full pl-9 pr-3.5 py-2.5 text-sm border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500" />
            </div>
          </div>
          <button type="submit" disabled={busy}
            className="w-full py-2.5 rounded-lg text-sm font-semibold text-white bg-blue-600 hover:bg-blue-700 disabled:opacity-50">
            {busy ? 'Sending…' : 'Send reset link'}
          </button>
        </form>
      )}
      <p className="mt-6 text-xs text-gray-500 text-center">
        <Link to="/login" className="text-blue-600 font-semibold hover:underline">Back to sign in</Link>
      </p>
    </AuthShell>
  );
}
