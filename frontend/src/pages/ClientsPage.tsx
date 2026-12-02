import React, { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Briefcase, PlusCircle, Search, Pencil, Archive, ArchiveRestore, FolderOpen, Check, X } from 'lucide-react';
import clsx from 'clsx';
import { clientsApi, extractErrorMessage } from '../api/client';
import { clientKeys, useClients } from '../hooks/useReconciliation';
import { usePermissions } from '../hooks/usePermissions';
import { useToast } from '../components/ui/Toast';
import type { Client } from '../types';

const GSTIN_RE = /^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/;
const fieldClass =
  'w-full px-3 py-2 text-sm border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500';

function message(err: unknown) {
  return extractErrorMessage(err).message.replace(/^\[HTTP \d+\]\s*/, '');
}

function gstinProblem(value: string): string | null {
  const v = value.trim().toUpperCase();
  if (!v) return null;
  return GSTIN_RE.test(v) ? null : 'GSTIN should be 15 characters, e.g. 27ABCDE1234F1Z5';
}

function formatPeriod(period: string | null) {
  if (!period) return '—';
  const [mm, yyyy] = period.split('/');
  const name = new Date(Number(yyyy), Number(mm) - 1, 1).toLocaleString('en-IN', { month: 'short' });
  return `${name} ${yyyy}`;
}

export default function ClientsPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { success, error } = useToast();
  const { canEdit, isAdmin } = usePermissions();

  const [showArchived, setShowArchived] = useState(false);
  const [search, setSearch] = useState('');
  const [name, setName] = useState('');
  const [gstin, setGstin] = useState('');
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editName, setEditName] = useState('');
  const [editGstin, setEditGstin] = useState('');

  const { data: clients = [], isLoading } = useClients(showArchived);
  const refresh = () => queryClient.invalidateQueries({ queryKey: clientKeys.all });

  const visible = useMemo(() => {
    const q = search.trim().toLowerCase();
    return clients.filter((c) => !q || c.name.toLowerCase().includes(q) || (c.gstin || '').toLowerCase().includes(q));
  }, [clients, search]);

  const createMutation = useMutation({
    mutationFn: () => clientsApi.create({ name: name.trim(), gstin: gstin.trim().toUpperCase() || null }),
    onSuccess: (c) => {
      success(`${c.name} added. You can now start a reconciliation for it.`, 'Client added');
      setName('');
      setGstin('');
      refresh();
    },
    onError: (err) => error(message(err), 'Could not add client'),
  });

  const updateMutation = useMutation({
    mutationFn: (args: { id: string; data: { name?: string; gstin?: string | null; is_active?: boolean } }) =>
      clientsApi.update(args.id, args.data),
    onSuccess: () => {
      success('Client updated', 'Saved');
      setEditingId(null);
      refresh();
    },
    onError: (err) => error(message(err), 'Update failed'),
  });

  const handleAdd = (e: React.FormEvent) => {
    e.preventDefault();
    const problem = gstinProblem(gstin);
    if (problem) {
      error(problem, 'Check the GSTIN');
      return;
    }
    createMutation.mutate();
  };

  const startEdit = (c: Client) => {
    setEditingId(c.id);
    setEditName(c.name);
    setEditGstin(c.gstin || '');
  };

  const saveEdit = (c: Client) => {
    const problem = gstinProblem(editGstin);
    if (problem) {
      error(problem, 'Check the GSTIN');
      return;
    }
    const data: { name?: string; gstin?: string | null } = {};
    if (editName.trim() !== c.name) data.name = editName.trim();
    const newGstin = editGstin.trim().toUpperCase() || null;
    if (newGstin !== c.gstin) data.gstin = newGstin;
    if (Object.keys(data).length === 0) {
      setEditingId(null);
      return;
    }
    updateMutation.mutate({ id: c.id, data });
  };

  return (
    <div className="max-w-6xl mx-auto space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pb-4 border-b border-gray-200">
        <div>
          <h2 className="text-xl font-bold text-gray-900 flex items-center gap-2">
            <Briefcase className="w-5 h-5 text-blue-600" /> Clients
          </h2>
          <p className="text-xs text-gray-500 mt-0.5">
            The businesses your firm reconciles. Each monthly reconciliation belongs to one client.
          </p>
        </div>
      </div>

      {canEdit && (
        <form onSubmit={handleAdd} className="bg-white rounded-xl border border-gray-200 p-5 shadow-xs">
          <h3 className="text-sm font-bold text-gray-900 flex items-center gap-2 mb-3">
            <PlusCircle className="w-4 h-4 text-blue-600" /> Add a client
          </h3>
          <div className="grid grid-cols-1 md:grid-cols-[2fr_1.3fr_auto] gap-3 items-end">
            <div>
              <label htmlFor="c-name" className="text-xs font-semibold text-gray-700 block mb-1">Client name</label>
              <input id="c-name" required minLength={2} maxLength={255} value={name}
                onChange={(e) => setName(e.target.value)} placeholder="e.g. Acme Traders Pvt Ltd" className={fieldClass} />
            </div>
            <div>
              <label htmlFor="c-gstin" className="text-xs font-semibold text-gray-700 block mb-1">
                GSTIN <span className="font-normal text-gray-400">(recommended)</span>
              </label>
              <input id="c-gstin" maxLength={15} value={gstin}
                onChange={(e) => setGstin(e.target.value.toUpperCase())} placeholder="27ABCDE1234F1Z5"
                className={clsx(fieldClass, 'font-mono uppercase')} />
            </div>
            <button type="submit" disabled={createMutation.isPending}
              className="px-4 py-2 bg-blue-600 text-white rounded-lg text-xs font-semibold hover:bg-blue-700 disabled:opacity-50 h-[38px]">
              {createMutation.isPending ? 'Adding…' : 'Add client'}
            </button>
          </div>
          <p className="text-[11px] text-gray-500 mt-2">
            With a GSTIN, uploaded GSTR-2B files are checked to make sure they belong to this client.
          </p>
        </form>
      )}

      <div className="bg-white rounded-xl border border-gray-200 shadow-xs overflow-hidden">
        <div className="px-5 py-3 border-b border-gray-200 bg-gray-50 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <span className="text-xs font-bold text-gray-600 uppercase tracking-wider">
            {showArchived ? 'All clients' : 'Active clients'} ({visible.length})
          </span>
          <div className="flex items-center gap-3">
            <label className="text-xs text-gray-600 flex items-center gap-1.5 cursor-pointer">
              <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />
              Show archived
            </label>
            <div className="relative">
              <Search className="w-4 h-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search name or GSTIN"
                aria-label="Search clients"
                className="pl-9 pr-3 py-1.5 text-xs bg-white border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 w-56" />
            </div>
          </div>
        </div>

        {isLoading ? (
          <div className="p-6 text-xs text-gray-500">Loading…</div>
        ) : visible.length === 0 ? (
          <div className="py-12 text-center text-gray-500">
            <FolderOpen className="w-8 h-8 mx-auto text-gray-300 stroke-1 mb-2" />
            <p className="text-sm font-medium text-gray-700">
              {clients.length === 0 ? 'No clients yet' : 'No clients match your search'}
            </p>
            {clients.length === 0 && canEdit && (
              <p className="text-xs text-gray-400 mt-1">Add your first client above to start reconciling.</p>
            )}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead className="text-left text-[11px] uppercase tracking-wider text-gray-500">
                <tr>
                  <th className="px-5 py-2">Client</th>
                  <th className="px-5 py-2">GSTIN</th>
                  <th className="px-5 py-2 text-center">Sessions</th>
                  <th className="px-5 py-2">Latest period</th>
                  <th className="px-5 py-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {visible.map((c) => {
                  const editing = editingId === c.id;
                  return (
                    <tr key={c.id} className={clsx(!c.is_active && 'opacity-60')}>
                      <td className="px-5 py-3">
                        {editing ? (
                          <input aria-label="Client name" value={editName} onChange={(e) => setEditName(e.target.value)}
                            className={clsx(fieldClass, 'py-1')} />
                        ) : (
                          <span className="font-medium text-gray-900">
                            {c.name}
                            {!c.is_active && (
                              <span className="ml-2 text-[10px] text-gray-600 bg-gray-100 px-1.5 py-0.5 rounded">Archived</span>
                            )}
                          </span>
                        )}
                      </td>
                      <td className="px-5 py-3 font-mono text-xs text-gray-700">
                        {editing ? (
                          <input aria-label="Client GSTIN" value={editGstin} maxLength={15}
                            disabled={c.session_count > 0 && Boolean(c.gstin)}
                            title={c.session_count > 0 && c.gstin ? 'GSTIN is locked once the client has sessions' : ''}
                            onChange={(e) => setEditGstin(e.target.value.toUpperCase())}
                            className={clsx(fieldClass, 'py-1 font-mono uppercase disabled:bg-gray-50')} />
                        ) : (
                          c.gstin || <span className="text-gray-400 font-sans">Not set</span>
                        )}
                      </td>
                      <td className="px-5 py-3 text-center">
                        <button type="button" onClick={() => navigate(`/dashboard?client=${c.id}`)}
                          className="text-blue-700 hover:underline font-semibold text-xs" title="Show this client's sessions">
                          {c.session_count}
                        </button>
                      </td>
                      <td className="px-5 py-3 text-xs text-gray-600">{formatPeriod(c.latest_period)}</td>
                      <td className="px-5 py-3">
                        <div className="flex items-center justify-end gap-1.5 text-xs">
                          {editing ? (
                            <>
                              <button type="button" onClick={() => saveEdit(c)} disabled={updateMutation.isPending}
                                className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-green-200 bg-green-50 text-green-800 hover:bg-green-100">
                                <Check className="w-3.5 h-3.5" /> Save
                              </button>
                              <button type="button" onClick={() => setEditingId(null)}
                                className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-gray-300 bg-white text-gray-700 hover:bg-gray-50">
                                <X className="w-3.5 h-3.5" /> Cancel
                              </button>
                            </>
                          ) : (
                            <>
                              {canEdit && c.is_active && (
                                <button type="button" onClick={() => navigate(`/dashboard?action=new&client=${c.id}`)}
                                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-blue-600 text-white font-semibold hover:bg-blue-700">
                                  <PlusCircle className="w-3.5 h-3.5" /> New session
                                </button>
                              )}
                              {canEdit && (
                                <button type="button" onClick={() => startEdit(c)} title="Edit client" aria-label={`Edit ${c.name}`}
                                  className="p-1.5 rounded text-gray-500 hover:text-blue-700 hover:bg-blue-50">
                                  <Pencil className="w-4 h-4" />
                                </button>
                              )}
                              {isAdmin && (
                                <button
                                  type="button"
                                  disabled={updateMutation.isPending}
                                  onClick={() => {
                                    if (c.is_active && !window.confirm(`Archive ${c.name}? Its sessions are kept, but no new sessions can be started.`)) return;
                                    updateMutation.mutate({ id: c.id, data: { is_active: !c.is_active } });
                                  }}
                                  title={c.is_active ? 'Archive client' : 'Restore client'}
                                  aria-label={c.is_active ? `Archive ${c.name}` : `Restore ${c.name}`}
                                  className="p-1.5 rounded text-gray-500 hover:text-amber-700 hover:bg-amber-50"
                                >
                                  {c.is_active ? <Archive className="w-4 h-4" /> : <ArchiveRestore className="w-4 h-4" />}
                                </button>
                              )}
                            </>
                          )}
                        </div>
                      </td>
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
