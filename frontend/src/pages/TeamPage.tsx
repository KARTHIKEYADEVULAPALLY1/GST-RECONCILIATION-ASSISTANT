import React, { useState } from 'react';
import { Navigate } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Users, UserPlus, Building2, ShieldCheck, Info } from 'lucide-react';
import clsx from 'clsx';
import { extractErrorMessage, teamApi } from '../api/client';
import { useAuthStore } from '../store/authStore';
import { useToast } from '../components/ui/Toast';
import PasswordInput from '../components/ui/PasswordInput';
import { formatDate } from '../utils/format';
import type { UserRole } from '../types';

const ROLE_HELP: Record<UserRole, string> = {
  admin: 'Everything, plus manage team members, force sign-off and re-open locked sessions',
  reviewer: 'Create sessions, upload files, run matching and review results',
  viewer: 'Read only: results, reports and audit trail',
};

const fieldClass =
  'w-full px-3 py-2 text-sm border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500';

function message(err: unknown) {
  return extractErrorMessage(err).message.replace(/^\[HTTP \d+\]\s*/, '');
}

export default function TeamPage() {
  const me = useAuthStore((s) => s.user);
  const queryClient = useQueryClient();
  const { success, error } = useToast();

  const [email, setEmail] = useState('');
  const [fullName, setFullName] = useState('');
  const [role, setRole] = useState<UserRole>('reviewer');
  const [password, setPassword] = useState('');

  const isAdmin = me?.role === 'admin';
  const { data: firm } = useQuery({ queryKey: ['team', 'firm'], queryFn: teamApi.firm, enabled: isAdmin });
  const { data: members = [], isLoading } = useQuery({ queryKey: ['team', 'members'], queryFn: teamApi.list, enabled: isAdmin });

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ['team', 'members'] });
    queryClient.invalidateQueries({ queryKey: ['retention'] });  // former-users list
  };

  const createMutation = useMutation({
    mutationFn: () => teamApi.create({ email: email.trim(), full_name: fullName.trim(), role, password }),
    onSuccess: (user) => {
      success(`${user.email} can now sign in with the temporary password you set.`, 'Team member added');
      setEmail('');
      setFullName('');
      setPassword('');
      setRole('reviewer');
      refresh();
    },
    onError: (err) => error(message(err), 'Could not add member'),
  });

  const updateMutation = useMutation({
    mutationFn: (args: { id: string; role?: UserRole; is_active?: boolean }) =>
      teamApi.update(args.id, { role: args.role, is_active: args.is_active }),
    onSuccess: () => {
      success('Team member updated', 'Saved');
      refresh();
    },
    onError: (err) => error(message(err), 'Update failed'),
  });

  if (!isAdmin) return <Navigate to="/dashboard" replace />;

  const handleAdd = (e: React.FormEvent) => {
    e.preventDefault();
    createMutation.mutate();
  };

  return (
    <div className="max-w-5xl mx-auto space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pb-4 border-b border-gray-200">
        <div>
          <h2 className="text-xl font-bold text-gray-900 flex items-center gap-2">
            <Users className="w-5 h-5 text-blue-600" /> Team
          </h2>
          <p className="text-xs text-gray-500 mt-0.5">Add colleagues to your firm and control what they can do.</p>
        </div>
        {firm && (
          <div className="flex items-center gap-2 text-xs text-gray-700 bg-white px-3 py-2 rounded-lg border border-gray-200">
            <Building2 className="w-4 h-4 text-blue-600" />
            <span className="font-semibold">{firm.name}</span>
            {firm.gstin && <span className="font-mono text-gray-500">{firm.gstin}</span>}
          </div>
        )}
      </div>

      {/* Add member */}
      <form onSubmit={handleAdd} className="bg-white rounded-xl border border-gray-200 p-6 shadow-xs space-y-4">
        <h3 className="text-sm font-bold text-gray-900 flex items-center gap-2">
          <UserPlus className="w-4 h-4 text-blue-600" /> Add a team member
        </h3>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label htmlFor="m-name" className="text-xs font-semibold text-gray-700 block mb-1">Full name</label>
            <input id="m-name" required minLength={2} maxLength={255} value={fullName}
              onChange={(e) => setFullName(e.target.value)} className={fieldClass} placeholder="e.g. Anil Kumar" />
          </div>
          <div>
            <label htmlFor="m-email" className="text-xs font-semibold text-gray-700 block mb-1">Work email</label>
            <input id="m-email" type="email" required value={email}
              onChange={(e) => setEmail(e.target.value)} className={fieldClass} placeholder="anil@yourfirm.com" />
          </div>
          <div>
            <label htmlFor="m-role" className="text-xs font-semibold text-gray-700 block mb-1">Role</label>
            <select id="m-role" value={role} onChange={(e) => setRole(e.target.value as UserRole)} className={fieldClass}>
              <option value="reviewer">Reviewer</option>
              <option value="viewer">Viewer</option>
              <option value="admin">Admin</option>
            </select>
            <p className="text-[11px] text-gray-500 mt-1">{ROLE_HELP[role]}</p>
          </div>
          <div>
            <label htmlFor="m-pass" className="text-xs font-semibold text-gray-700 block mb-1">Temporary password</label>
            <PasswordInput id="m-pass" withIcon={false} required minLength={8} maxLength={128} value={password}
              onChange={(e) => setPassword(e.target.value)} placeholder="At least 8 characters"
              autoComplete="new-password" className="py-2" />
          </div>
        </div>
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-2">
          <p className="text-[11px] text-gray-500 flex items-start gap-1.5">
            <Info className="w-3.5 h-3.5 shrink-0 mt-0.5" />
            Share the temporary password privately. They can change it from “Change password” after signing in.
          </p>
          <button type="submit" disabled={createMutation.isPending}
            className="px-4 py-2 bg-blue-600 text-white rounded-lg text-xs font-semibold hover:bg-blue-700 disabled:opacity-50">
            {createMutation.isPending ? 'Adding…' : 'Add member'}
          </button>
        </div>
      </form>

      {/* Members */}
      <div className="bg-white rounded-xl border border-gray-200 shadow-xs overflow-hidden">
        <div className="px-6 py-3 border-b border-gray-200 bg-gray-50 text-xs font-bold text-gray-600 uppercase tracking-wider">
          Members ({members.length})
        </div>
        {isLoading ? (
          <div className="p-6 text-xs text-gray-500">Loading…</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead className="text-left text-[11px] uppercase tracking-wider text-gray-500">
                <tr>
                  <th className="px-6 py-2">Name</th>
                  <th className="px-6 py-2">Email</th>
                  <th className="px-6 py-2">Role</th>
                  <th className="px-6 py-2">Status</th>
                  <th className="px-6 py-2">Added</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {members.map((m) => {
                  const isMe = m.id === me?.id;
                  const removed = !!m.anonymised_at;
                  return (
                    <tr key={m.id} className={clsx(!m.is_active && 'opacity-60')}>
                      <td className="px-6 py-3 font-medium text-gray-900">
                        {m.full_name}
                        {isMe && <span className="ml-2 text-[10px] text-blue-700 bg-blue-50 px-1.5 py-0.5 rounded">You</span>}
                      </td>
                      <td className="px-6 py-3 text-gray-600">{m.email}</td>
                      <td className="px-6 py-3">
                        <select
                          aria-label={`Role for ${m.email}`}
                          value={m.role}
                          disabled={isMe || removed || updateMutation.isPending}
                          title={isMe ? 'You cannot change your own role' : removed ? "This former user's details have been removed" : ''}
                          onChange={(e) => updateMutation.mutate({ id: m.id, role: e.target.value as UserRole })}
                          className="text-xs border border-gray-300 rounded-md px-2 py-1 disabled:bg-gray-50"
                        >
                          <option value="admin">Admin</option>
                          <option value="reviewer">Reviewer</option>
                          <option value="viewer">Viewer</option>
                        </select>
                      </td>
                      <td className="px-6 py-3">
                        {isMe ? (
                          <span className="text-xs text-green-700 inline-flex items-center gap-1">
                            <ShieldCheck className="w-3.5 h-3.5" /> Active
                          </span>
                        ) : removed ? (
                          <span className="text-xs text-gray-500" title={`Details removed on ${formatDate(m.anonymised_at!)}`}>
                            Details removed
                          </span>
                        ) : (
                          <button
                            type="button"
                            disabled={updateMutation.isPending}
                            onClick={() => {
                              if (m.is_active && !window.confirm(`Deactivate ${m.email}? They will no longer be able to sign in.`)) return;
                              updateMutation.mutate({ id: m.id, is_active: !m.is_active });
                            }}
                            className={clsx(
                              'text-xs font-semibold px-2.5 py-1 rounded-md border',
                              m.is_active
                                ? 'text-green-700 border-green-200 bg-green-50 hover:bg-red-50 hover:text-red-700 hover:border-red-200'
                                : 'text-gray-600 border-gray-300 bg-white hover:bg-gray-50'
                            )}
                            title={m.is_active ? 'Click to deactivate' : 'Click to reactivate'}
                          >
                            {m.is_active ? 'Active' : 'Deactivated'}
                          </button>
                        )}
                      </td>
                      <td className="px-6 py-3 text-xs text-gray-500">{formatDate(m.created_at)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
