import { useState } from 'react';
import { MailWarning } from 'lucide-react';
import { authApi, extractErrorMessage } from '../../api/client';
import { useAuthStore } from '../../store/authStore';
import { useToast } from '../ui/Toast';

/** Shown to self-registered users until they confirm their email address. */
export default function VerifyEmailBanner() {
  const user = useAuthStore((s) => s.user);
  const { success, error } = useToast();
  const [busy, setBusy] = useState(false);
  if (!user || user.email_verified !== false) return null;

  const resend = async () => {
    setBusy(true);
    try {
      success((await authApi.resendVerification()).message, 'Email sent');
    } catch (err) {
      error(extractErrorMessage(err).message.replace(/^\[HTTP \d+\]\s*/, ''), 'Could not send');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mb-4 p-3 rounded-lg border border-amber-200 bg-amber-50 text-xs text-amber-900 flex flex-col sm:flex-row sm:items-center gap-2 justify-between">
      <span className="flex items-center gap-2">
        <MailWarning className="w-4 h-4 shrink-0" />
        Please confirm your email address ({user.email}) using the link we sent you, so you can reset your password if you ever need to.
      </span>
      <button type="button" onClick={resend} disabled={busy}
        className="px-3 py-1.5 rounded-md bg-white border border-amber-300 font-semibold hover:bg-amber-100 disabled:opacity-50 whitespace-nowrap">
        {busy ? 'Sending…' : 'Resend email'}
      </button>
    </div>
  );
}
