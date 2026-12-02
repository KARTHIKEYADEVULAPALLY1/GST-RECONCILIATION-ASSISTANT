import React, { useState } from 'react';
import { KeyRound, X } from 'lucide-react';
import { authApi, extractErrorMessage } from '../../api/client';
import { useToast } from '../ui/Toast';
import { useAuthStore } from '../../store/authStore';
import PasswordInput from '../ui/PasswordInput';

interface ChangePasswordModalProps {
  onClose: () => void;
}

export default function ChangePasswordModal({ onClose }: ChangePasswordModalProps) {
  const { success } = useToast();
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [confirm, setConfirm] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const setToken = useAuthStore((s) => s.setToken);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (next !== confirm) {
      setError('New passwords do not match.');
      return;
    }
    setSaving(true);
    try {
      const res = await authApi.changePassword(current, next);
      setToken(res.access_token); // keep this browser signed in; others are signed out
      success('Your password has been changed. Other devices have been signed out.', 'Password updated');
      onClose();
    } catch (err) {
      setError(extractErrorMessage(err).message.replace(/^\[HTTP \d+\]\s*/, ''));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/60" role="dialog" aria-modal="true">
      <form onSubmit={handleSubmit} className="bg-white rounded-xl shadow-2xl border border-gray-200 w-full max-w-sm overflow-hidden text-gray-900">
        <div className="px-5 py-3 border-b border-gray-200 bg-gray-50 flex items-center justify-between">
          <h3 className="text-sm font-bold flex items-center gap-2">
            <KeyRound className="w-4 h-4 text-blue-600" /> Change password
          </h3>
          <button type="button" onClick={onClose} aria-label="Close" className="text-gray-400 hover:text-gray-600 p-1 rounded">
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="p-5 space-y-3">
          {error && <p className="text-xs text-red-700 bg-red-50 border border-red-200 rounded-lg p-2.5">{error}</p>}
          <div>
            <label htmlFor="cp-current" className="text-xs font-semibold text-gray-700 block mb-1">Current password</label>
            <PasswordInput id="cp-current" withIcon={false} required value={current}
              onChange={(e) => setCurrent(e.target.value)} autoComplete="current-password" className="py-2" />
          </div>
          <div>
            <label htmlFor="cp-new" className="text-xs font-semibold text-gray-700 block mb-1">New password</label>
            <PasswordInput id="cp-new" withIcon={false} required minLength={8} maxLength={128} value={next}
              onChange={(e) => setNext(e.target.value)} placeholder="At least 8 characters"
              autoComplete="new-password" className="py-2" />
          </div>
          <div>
            <label htmlFor="cp-confirm" className="text-xs font-semibold text-gray-700 block mb-1">Confirm new password</label>
            <PasswordInput id="cp-confirm" withIcon={false} required minLength={8} maxLength={128} value={confirm}
              onChange={(e) => setConfirm(e.target.value)} autoComplete="new-password" className="py-2" />
          </div>
        </div>
        <div className="px-5 py-3 bg-gray-50 border-t border-gray-200 flex justify-end gap-2">
          <button type="button" onClick={onClose} className="px-3 py-1.5 text-xs font-semibold text-gray-700 border border-gray-300 rounded-lg bg-white hover:bg-gray-50">
            Cancel
          </button>
          <button type="submit" disabled={saving} className="px-3 py-1.5 text-xs font-semibold text-white bg-blue-600 rounded-lg hover:bg-blue-700 disabled:opacity-50">
            {saving ? 'Saving…' : 'Update password'}
          </button>
        </div>
      </form>
    </div>
  );
}
