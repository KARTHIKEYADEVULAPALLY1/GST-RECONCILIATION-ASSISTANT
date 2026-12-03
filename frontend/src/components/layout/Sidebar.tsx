import { useState } from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import {
  LayoutDashboard,
  FileSpreadsheet,
  UploadCloud,
  CheckSquare,
  FileText,
  History,
  LogOut,
  PlusCircle,
  ShieldCheck,
  User as UserIcon,
  Users,
  KeyRound,
  Briefcase,
  Inbox,
  Archive,
} from 'lucide-react';
import ChangePasswordModal from './ChangePasswordModal';
import { useAuthStore } from '../../store/authStore';
import clsx from 'clsx';

export default function Sidebar() {
  const { user, logout } = useAuthStore();
  const location = useLocation();
  const navigate = useNavigate();
  const [showPasswordModal, setShowPasswordModal] = useState(false);
  const isAdmin = user?.role === 'admin';
  const canEdit = user?.role === 'admin' || user?.role === 'reviewer';

  // Extract sessionId if currently in a session view
  const sessionMatch = location.pathname.match(/\/sessions\/([^/]+)/);
  const currentSessionId = sessionMatch ? sessionMatch[1] : null;

  const handleLogout = () => {
    logout();
    navigate('/login');
  };

  return (
    <aside className="w-64 bg-[#1e2a3a] text-slate-300 flex flex-col shrink-0 select-none border-r border-slate-800">
      {/* Brand Header */}
      <div className="h-16 flex items-center px-6 gap-3 border-b border-slate-800 bg-[#172230]">
        <div className="w-9 h-9 rounded-lg bg-blue-600 flex items-center justify-center text-white shadow-md">
          <ShieldCheck className="w-5 h-5" />
        </div>
        <div className="flex flex-col">
          <span className="font-bold text-white text-sm tracking-wide leading-tight">
            GST Reconciliation
          </span>
          <span className="text-[10px] text-blue-400 font-medium uppercase tracking-wider">
            Assistant Portal
          </span>
        </div>
      </div>

      {/* Main Navigation */}
      <div className="flex-1 overflow-y-auto px-3 py-4 space-y-6">
        <div>
          <div className="px-3 mb-2 text-[10px] font-bold text-slate-400 uppercase tracking-wider">
            Main Navigation
          </div>
          <nav className="space-y-1">
            <NavLink
              to="/dashboard"
              className={({ isActive }) =>
                clsx(
                  'flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors',
                  isActive && !currentSessionId
                    ? 'bg-blue-600 text-white shadow-sm'
                    : 'text-slate-300 hover:bg-slate-800 hover:text-white'
                )
              }
            >
              <LayoutDashboard className="w-4 h-4 shrink-0" />
              <span>Dashboard</span>
            </NavLink>

            <NavLink
              to="/clients"
              className={({ isActive }) =>
                clsx(
                  'flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors',
                  isActive ? 'bg-blue-600 text-white shadow-sm' : 'text-slate-300 hover:bg-slate-800 hover:text-white'
                )
              }
            >
              <Briefcase className="w-4 h-4 shrink-0" />
              <span>Clients</span>
            </NavLink>

            {canEdit && (
              <button
                type="button"
                onClick={() => {
                  navigate('/dashboard?action=new');
                }}
                className="w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium text-slate-300 hover:bg-slate-800 hover:text-white transition-colors text-left"
              >
                <PlusCircle className="w-4 h-4 text-blue-400 shrink-0" />
                <span>+ New Session</span>
              </button>
            )}

            {isAdmin && (
              <NavLink
                to="/team"
                className={({ isActive }) =>
                  clsx(
                    'flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors',
                    isActive ? 'bg-blue-600 text-white shadow-sm' : 'text-slate-300 hover:bg-slate-800 hover:text-white'
                  )
                }
              >
                <Users className="w-4 h-4 shrink-0" />
                <span>Team</span>
              </NavLink>
            )}

            {isAdmin && (
              <NavLink
                to="/retention"
                className={({ isActive }) =>
                  clsx(
                    'flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors',
                    isActive ? 'bg-blue-600 text-white shadow-sm' : 'text-slate-300 hover:bg-slate-800 hover:text-white'
                  )
                }
              >
                <Archive className="w-4 h-4 shrink-0" />
                <span>Data retention</span>
              </NavLink>
            )}
          </nav>
        </div>

        {/* Contextual Session Navigation */}
        {currentSessionId && (
          <div>
            <div className="px-3 mb-2 text-[10px] font-bold text-slate-400 uppercase tracking-wider flex items-center justify-between">
              <span>Active Session</span>
              <span className="text-[9px] bg-slate-800 px-1.5 py-0.5 rounded text-blue-300">
                REC-{currentSessionId.slice(0, 5).toUpperCase()}
              </span>
            </div>
            <nav className="space-y-1">
              <NavLink
                to={`/sessions/${currentSessionId}/upload`}
                className={({ isActive }) =>
                  clsx(
                    'flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors',
                    isActive
                      ? 'bg-blue-600 text-white shadow-sm'
                      : 'text-slate-300 hover:bg-slate-800 hover:text-white'
                  )
                }
              >
                <UploadCloud className="w-4 h-4 shrink-0" />
                <span>Upload Data</span>
              </NavLink>

              <NavLink
                to={`/sessions/${currentSessionId}/review`}
                className={({ isActive }) =>
                  clsx(
                    'flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors',
                    isActive
                      ? 'bg-blue-600 text-white shadow-sm'
                      : 'text-slate-300 hover:bg-slate-800 hover:text-white'
                  )
                }
              >
                <CheckSquare className="w-4 h-4 shrink-0" />
                <span>Reconciliation Review</span>
              </NavLink>

              <NavLink
                to={`/sessions/${currentSessionId}/reports`}
                className={({ isActive }) =>
                  clsx(
                    'flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors',
                    isActive
                      ? 'bg-blue-600 text-white shadow-sm'
                      : 'text-slate-300 hover:bg-slate-800 hover:text-white'
                  )
                }
              >
                <FileSpreadsheet className="w-4 h-4 shrink-0" />
                <span>Reports & Export</span>
              </NavLink>

              <NavLink
                to={`/sessions/${currentSessionId}/ims`}
                className={({ isActive }) =>
                  clsx(
                    'flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors',
                    isActive
                      ? 'bg-blue-600 text-white shadow-sm'
                      : 'text-slate-300 hover:bg-slate-800 hover:text-white'
                  )
                }
              >
                <Inbox className="w-4 h-4 shrink-0" />
                <span>IMS Actions</span>
              </NavLink>

              <NavLink
                to={`/sessions/${currentSessionId}/audit`}
                className={({ isActive }) =>
                  clsx(
                    'flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors',
                    isActive
                      ? 'bg-blue-600 text-white shadow-sm'
                      : 'text-slate-300 hover:bg-slate-800 hover:text-white'
                  )
                }
              >
                <History className="w-4 h-4 shrink-0" />
                <span>Audit Trail</span>
              </NavLink>
            </nav>
          </div>
        )}

        {/* Regulatory Compliance Badge */}
        <div className="p-3 bg-slate-800/60 border border-slate-700/60 rounded-lg text-xs space-y-1">
          <div className="flex items-center gap-1.5 text-blue-400 font-semibold">
            <FileText className="w-3.5 h-3.5" />
            <span>Reconciliation Aid</span>
          </div>
          <p className="text-[11px] text-slate-400 leading-relaxed">
            Matches Purchase Register with GSTR-2B. Credit eligibility remains a professional judgement.
          </p>
        </div>
      </div>

      {/* User Footer */}
      <div className="p-3 border-t border-slate-800 bg-[#172230]">
        <div className="flex items-center justify-between gap-2 p-2 rounded-lg bg-slate-800/40">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-8 h-8 rounded-full bg-slate-700 flex items-center justify-center text-slate-300 shrink-0">
              <UserIcon className="w-4 h-4" />
            </div>
            <div className="min-w-0 flex-1">
              <p className="text-xs font-semibold text-white truncate">
                {user?.full_name || 'Tax Professional'}
              </p>
              <div className="flex items-center gap-1.5">
                <span className="text-[10px] text-slate-400 truncate">{user?.email}</span>
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setShowPasswordModal(true)}
            title="Change password"
            aria-label="Change password"
            className="p-1.5 text-slate-400 hover:text-blue-300 hover:bg-slate-700/50 rounded transition-colors"
          >
            <KeyRound className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={handleLogout}
            title="Sign out"
            className="p-1.5 text-slate-400 hover:text-red-400 hover:bg-slate-700/50 rounded transition-colors"
          >
            <LogOut className="w-4 h-4" />
          </button>
        </div>
      </div>
      {showPasswordModal && <ChangePasswordModal onClose={() => setShowPasswordModal(false)} />}
    </aside>
  );
}
