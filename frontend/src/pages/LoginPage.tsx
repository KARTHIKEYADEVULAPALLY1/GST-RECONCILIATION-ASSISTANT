import React, { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { ShieldCheck, Lock, Mail, AlertCircle, ArrowRight, CheckCircle2 } from 'lucide-react';
import { authApi, extractErrorMessage } from '../api/client';
import { useAuthStore } from '../store/authStore';

// Demo credentials are only advertised in development builds (or when explicitly enabled).
const SHOW_DEMO_ACCOUNTS = import.meta.env.DEV || import.meta.env.VITE_SHOW_DEMO_ACCOUNTS === 'true';

export default function LoginPage() {
  const [searchParams] = useSearchParams();
  const [email, setEmail] = useState(SHOW_DEMO_ACCOUNTS ? 'admin@demo.com' : '');
  const [password, setPassword] = useState(SHOW_DEMO_ACCOUNTS ? 'admin123' : '');
  const [isLoading, setIsLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(
    searchParams.get('expired') ? 'Your session has expired. Please sign in again.' : null
  );

  const login = useAuthStore((s) => s.login);
  const navigate = useNavigate();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage(null);
    setIsLoading(true);

    try {
      const response = await authApi.login(email, password);
      login(response.access_token, response.user);
      navigate('/dashboard');
    } catch (err: unknown) {
      const extracted = extractErrorMessage(err);
      setErrorMessage(extracted.message);
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-900 flex flex-col justify-center py-12 sm:px-6 lg:px-8 relative overflow-hidden">
      {/* Subtle background glow */}
      <div className="absolute top-1/4 left-1/2 -translate-x-1/2 w-96 h-96 bg-blue-600/10 rounded-full blur-3xl pointer-events-none" />

      <div className="sm:mx-auto sm:w-full sm:max-w-md relative z-10 text-center">
        <div className="mx-auto w-12 h-12 rounded-xl bg-blue-600 flex items-center justify-center text-white shadow-lg mb-4">
          <ShieldCheck className="w-7 h-7" />
        </div>
        <h2 className="text-2xl font-bold tracking-tight text-white">
          GST Reconciliation Assistant
        </h2>
        <p className="mt-1.5 text-xs text-blue-400 font-medium uppercase tracking-wider">
          Professional GST Reconciliation for CA Firms
        </p>
      </div>

      <div className="mt-8 sm:mx-auto sm:w-full sm:max-w-md relative z-10">
        <div className="bg-white py-8 px-6 shadow-2xl rounded-2xl sm:px-10 border border-gray-100">
          <div className="mb-6">
            <h3 className="text-base font-bold text-gray-900">Sign in to your account</h3>
            <p className="text-xs text-gray-500 mt-0.5">
              Access your firm's GSTR-2B vs Books reconciliation portal
            </p>
          </div>

          {errorMessage && (
            <div className="mb-5 p-3.5 rounded-lg bg-red-50 border border-red-200 flex items-start gap-2.5 text-xs text-red-700">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-red-600" />
              <div className="flex-1">
                <span className="font-semibold block mb-0.5">Authentication Failed</span>
                <span className="font-mono text-[11px] break-words">{errorMessage}</span>
              </div>
            </div>
          )}

          <form className="space-y-4" onSubmit={handleSubmit}>
            <div>
              <label className="block text-xs font-semibold text-gray-700 uppercase tracking-wider mb-1.5">
                Work Email Address
              </label>
              <div className="relative">
                <Mail className="w-4 h-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="ca@firmname.com"
                  className="w-full pl-9 pr-3.5 py-2.5 text-sm border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 transition-colors"
                />
              </div>
            </div>

            <div>
              <div className="flex items-center justify-between mb-1.5">
                <label className="block text-xs font-semibold text-gray-700 uppercase tracking-wider">
                  Password
                </label>
              </div>
              <div className="relative">
                <Lock className="w-4 h-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="w-full pl-9 pr-3.5 py-2.5 text-sm border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 transition-colors"
                />
              </div>
            </div>

            <div className="pt-2">
              <button
                type="submit"
                disabled={isLoading}
                className="w-full flex items-center justify-center gap-2 py-2.5 px-4 border border-transparent rounded-lg shadow-sm text-sm font-semibold text-white bg-blue-600 hover:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-blue-500 disabled:opacity-50 transition-colors"
              >
                {isLoading ? (
                  <div className="w-5 h-5 border-2 border-white border-t-transparent rounded-full animate-spin" />
                ) : (
                  <>
                    <span>Sign In to Workspace</span>
                    <ArrowRight className="w-4 h-4" />
                  </>
                )}
              </button>
            </div>
          </form>

          {/* Quick Demo Credentials Info (development only) */}
          {SHOW_DEMO_ACCOUNTS && (
          <div className="mt-6 pt-5 border-t border-gray-100 bg-gray-50 -mx-6 -mb-8 p-6 rounded-b-2xl">
            <div className="flex items-start gap-2 text-xs text-gray-600">
              <CheckCircle2 className="w-4 h-4 text-green-600 shrink-0 mt-0.5" />
              <div>
                <p className="font-semibold text-gray-800">Demo Accounts</p>
                <p className="text-[11px] text-gray-600 mt-1 leading-relaxed">
                  Admin: <code className="text-blue-600 font-mono font-semibold">admin@demo.com</code> / <code className="text-blue-600 font-mono font-semibold">admin123</code>
                  <br />
                  Reviewer: <code className="text-blue-600 font-mono font-semibold">reviewer@demo.com</code> / <code className="text-blue-600 font-mono font-semibold">reviewer123</code>
                  <br />
                  Viewer: <code className="text-blue-600 font-mono font-semibold">viewer@demo.com</code> / <code className="text-blue-600 font-mono font-semibold">viewer123</code>
                </p>
              </div>
            </div>
          </div>
          )}
        </div>
      </div>
    </div>
  );
}
