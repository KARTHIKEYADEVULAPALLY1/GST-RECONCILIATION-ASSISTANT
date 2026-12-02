import React, { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { ShieldCheck, Mail, AlertCircle, ArrowRight, Building2, User as UserIcon, Hash, Info } from 'lucide-react';
import clsx from 'clsx';
import { authApi, extractErrorMessage } from '../api/client';
import { useAuthStore } from '../store/authStore';
import PasswordInput from '../components/ui/PasswordInput';

type Mode = 'signin' | 'signup';

const inputClass =
  'w-full pl-9 pr-3.5 py-2.5 text-sm border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 transition-colors';
const labelClass = 'block text-xs font-semibold text-gray-700 uppercase tracking-wider mb-1.5';

/** Strip the "[HTTP 401] " prefix: end users only need the message. */
function friendly(err: unknown): string {
  return extractErrorMessage(err).message.replace(/^\[HTTP \d+\]\s*/, '');
}

export default function LoginPage() {
  const [searchParams] = useSearchParams();
  const [mode, setMode] = useState<Mode>(searchParams.get('mode') === 'signup' ? 'signup' : 'signin');
  const [signupEnabled, setSignupEnabled] = useState(false);

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [firmName, setFirmName] = useState('');
  const [firmGstin, setFirmGstin] = useState('');

  const [isLoading, setIsLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(
    searchParams.get('expired') ? 'Your session has expired. Please sign in again.' : null
  );

  const login = useAuthStore((s) => s.login);
  const navigate = useNavigate();

  useEffect(() => {
    authApi
      .options()
      .then((o) => setSignupEnabled(o.self_registration))
      .catch(() => setSignupEnabled(false));
  }, []);

  const switchMode = (next: Mode) => {
    setMode(next);
    setErrorMessage(null);
    setPassword('');
    setConfirmPassword('');
  };

  const handleSignIn = async () => {
    const response = await authApi.login(email, password);
    login(response.access_token, response.user);
    navigate('/dashboard');
  };

  const handleSignUp = async () => {
    if (password !== confirmPassword) {
      throw new Error('Passwords do not match.');
    }
    const response = await authApi.register({
      firm_name: firmName.trim(),
      firm_gstin: firmGstin.trim() || undefined,
      full_name: fullName.trim(),
      email: email.trim(),
      password,
    });
    login(response.access_token, response.user);
    navigate('/dashboard');
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage(null);
    setIsLoading(true);
    try {
      await (mode === 'signin' ? handleSignIn() : handleSignUp());
    } catch (err: unknown) {
      setErrorMessage(err instanceof Error && !(err as { status?: number }).status ? err.message : friendly(err));
    } finally {
      setIsLoading(false);
    }
  };

  const isSignup = mode === 'signup' && signupEnabled;

  return (
    <div className="min-h-screen bg-slate-900 flex flex-col justify-center py-12 sm:px-6 lg:px-8 relative overflow-hidden">
      <div className="absolute top-1/4 left-1/2 -translate-x-1/2 w-96 h-96 bg-blue-600/10 rounded-full blur-3xl pointer-events-none" />

      <div className="sm:mx-auto sm:w-full sm:max-w-md relative z-10 text-center">
        <div className="mx-auto w-12 h-12 rounded-xl bg-blue-600 flex items-center justify-center text-white shadow-lg mb-4">
          <ShieldCheck className="w-7 h-7" />
        </div>
        <h2 className="text-2xl font-bold tracking-tight text-white">GST Reconciliation Assistant</h2>
        <p className="mt-1.5 text-xs text-blue-400 font-medium uppercase tracking-wider">
          Professional GST Reconciliation for CA Firms
        </p>
      </div>

      <div className="mt-8 sm:mx-auto sm:w-full sm:max-w-md relative z-10 px-4 sm:px-0">
        <div className="bg-white py-8 px-6 shadow-2xl rounded-2xl sm:px-10 border border-gray-100">
          {signupEnabled && (
            <div className="grid grid-cols-2 gap-1 p-1 bg-gray-100 rounded-lg mb-6" role="tablist">
              {(
                [
                  ['signin', 'Sign in'],
                  ['signup', 'Create account'],
                ] as const
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  role="tab"
                  aria-selected={mode === id}
                  onClick={() => switchMode(id)}
                  className={clsx(
                    'py-2 text-sm font-semibold rounded-md transition-colors',
                    mode === id ? 'bg-white text-blue-700 shadow-sm' : 'text-gray-600 hover:text-gray-900'
                  )}
                >
                  {label}
                </button>
              ))}
            </div>
          )}

          <div className="mb-6">
            <h3 className="text-base font-bold text-gray-900">
              {isSignup ? 'Register your firm' : 'Sign in to your account'}
            </h3>
            <p className="text-xs text-gray-500 mt-0.5">
              {isSignup
                ? 'Creates a new firm workspace with you as its Administrator.'
                : "Access your firm's GSTR-2B vs Books reconciliation workspace"}
            </p>
          </div>

          {errorMessage && (
            <div className="mb-5 p-3.5 rounded-lg bg-red-50 border border-red-200 flex items-start gap-2.5 text-xs text-red-700">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-red-600" />
              <span className="break-words">{errorMessage}</span>
            </div>
          )}

          <form className="space-y-4" onSubmit={handleSubmit}>
            {isSignup && (
              <>
                <div>
                  <label htmlFor="firm" className={labelClass}>Firm name</label>
                  <div className="relative">
                    <Building2 className="w-4 h-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
                    <input id="firm" required minLength={2} maxLength={255} value={firmName}
                      onChange={(e) => setFirmName(e.target.value)} placeholder="Sharma & Associates"
                      autoComplete="organization" className={inputClass} />
                  </div>
                </div>
                <div>
                  <label htmlFor="gstin" className={labelClass}>
                    Firm GSTIN <span className="normal-case font-normal text-gray-400">(optional)</span>
                  </label>
                  <div className="relative">
                    <Hash className="w-4 h-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
                    <input id="gstin" maxLength={15} value={firmGstin}
                      onChange={(e) => setFirmGstin(e.target.value.toUpperCase())} placeholder="27ABCDE1234F1Z5"
                      className={clsx(inputClass, 'font-mono uppercase')} />
                  </div>
                </div>
                <div>
                  <label htmlFor="name" className={labelClass}>Your name</label>
                  <div className="relative">
                    <UserIcon className="w-4 h-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
                    <input id="name" required minLength={2} maxLength={255} value={fullName}
                      onChange={(e) => setFullName(e.target.value)} placeholder="Full name"
                      autoComplete="name" className={inputClass} />
                  </div>
                </div>
              </>
            )}

            <div>
              <label htmlFor="email" className={labelClass}>Work email address</label>
              <div className="relative">
                <Mail className="w-4 h-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@yourfirm.com" autoComplete="email" className={inputClass} />
              </div>
            </div>

            <div>
              <div className="flex items-center justify-between">
                <label htmlFor="password" className={labelClass}>Password</label>
                {!isSignup && (
                  <Link to="/forgot-password" className="text-xs text-blue-600 font-semibold hover:underline mb-1.5">
                    Forgot password?
                  </Link>
                )}
              </div>
              <PasswordInput id="password" required minLength={isSignup ? 8 : 1} maxLength={128} value={password}
                onChange={(e) => setPassword(e.target.value)} placeholder={isSignup ? 'At least 8 characters' : 'Your password'}
                autoComplete={isSignup ? 'new-password' : 'current-password'} />
            </div>

            {isSignup && (
              <div>
                <label htmlFor="confirm" className={labelClass}>Confirm password</label>
                <PasswordInput id="confirm" required minLength={8} maxLength={128} value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)} placeholder="Re-enter password"
                  autoComplete="new-password" />
              </div>
            )}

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
                    <span>{isSignup ? 'Create account' : 'Sign in'}</span>
                    <ArrowRight className="w-4 h-4" />
                  </>
                )}
              </button>
            </div>
          </form>

          <div className="mt-6 pt-5 border-t border-gray-100 text-xs text-gray-500 flex items-start gap-2">
            <Info className="w-4 h-4 shrink-0 mt-0.5 text-gray-400" />
            <p>
              {isSignup
                ? 'Joining a firm that already uses this app? Ask its administrator to add you from the Team page instead of creating a new account.'
                : signupEnabled
                  ? 'New here? Use “Create account” to register your firm. Staff of an existing firm are added by its administrator.'
                  : "Don't have an account? Ask your firm's administrator to add you."}
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
