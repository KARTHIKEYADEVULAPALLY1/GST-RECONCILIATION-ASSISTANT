import { useLocation, Link } from 'react-router-dom';
import { Bell, ChevronRight, Scale } from 'lucide-react';
import { useAuthStore } from '../../store/authStore';

export default function TopBar() {
  const location = useLocation();
  const user = useAuthStore((s) => s.user);

  // Derive title & breadcrumb based on pathname
  const path = location.pathname;
  let pageTitle = 'Dashboard';
  let breadcrumbNode = null;

  if (path.startsWith('/dashboard')) {
    pageTitle = 'Reconciliation Dashboard';
  } else if (path.startsWith('/clients')) {
    pageTitle = 'Clients';
  } else if (path.startsWith('/team')) {
    pageTitle = 'Team & Access';
  } else if (path.startsWith('/retention')) {
    pageTitle = 'Data Retention';
  } else if (path.includes('/ims')) {
    pageTitle = 'IMS Action List';
  } else if (path.includes('/upload')) {
    const sessionMatch = path.match(/\/sessions\/([^/]+)/);
    const sessionId = sessionMatch ? sessionMatch[1] : '';
    pageTitle = 'Upload Source Documents';
    breadcrumbNode = (
      <div className="flex items-center gap-1.5 text-xs text-gray-500">
        <Link to="/dashboard" className="hover:text-blue-600 transition-colors">
          Dashboard
        </Link>
        <ChevronRight className="w-3.5 h-3.5" />
        <span className="font-mono text-gray-600">
          Session {sessionId.slice(0, 8)}
        </span>
        <ChevronRight className="w-3.5 h-3.5" />
        <span className="text-gray-900 font-medium">Upload</span>
      </div>
    );
  } else if (path.includes('/review')) {
    const sessionMatch = path.match(/\/sessions\/([^/]+)/);
    const sessionId = sessionMatch ? sessionMatch[1] : '';
    pageTitle = 'Reconciliation Review & Matching';
    breadcrumbNode = (
      <div className="flex items-center gap-1.5 text-xs text-gray-500">
        <Link to="/dashboard" className="hover:text-blue-600 transition-colors">
          Dashboard
        </Link>
        <ChevronRight className="w-3.5 h-3.5" />
        <span className="font-mono text-gray-600">
          Session {sessionId.slice(0, 8)}
        </span>
        <ChevronRight className="w-3.5 h-3.5" />
        <span className="text-gray-900 font-medium">Review</span>
      </div>
    );
  } else if (path.includes('/reports')) {
    const sessionMatch = path.match(/\/sessions\/([^/]+)/);
    const sessionId = sessionMatch ? sessionMatch[1] : '';
    pageTitle = 'Reconciliation Reports & Exports';
    breadcrumbNode = (
      <div className="flex items-center gap-1.5 text-xs text-gray-500">
        <Link to="/dashboard" className="hover:text-blue-600 transition-colors">
          Dashboard
        </Link>
        <ChevronRight className="w-3.5 h-3.5" />
        <span className="font-mono text-gray-600">
          Session {sessionId.slice(0, 8)}
        </span>
        <ChevronRight className="w-3.5 h-3.5" />
        <span className="text-gray-900 font-medium">Reports</span>
      </div>
    );
  } else if (path.includes('/audit')) {
    const sessionMatch = path.match(/\/sessions\/([^/]+)/);
    const sessionId = sessionMatch ? sessionMatch[1] : '';
    pageTitle = 'Audit Trail & Change Log';
    breadcrumbNode = (
      <div className="flex items-center gap-1.5 text-xs text-gray-500">
        <Link to="/dashboard" className="hover:text-blue-600 transition-colors">
          Dashboard
        </Link>
        <ChevronRight className="w-3.5 h-3.5" />
        <span className="font-mono text-gray-600">
          Session {sessionId.slice(0, 8)}
        </span>
        <ChevronRight className="w-3.5 h-3.5" />
        <span className="text-gray-900 font-medium">Audit</span>
      </div>
    );
  }

  const roleBadgeColor = {
    admin: 'bg-purple-100 text-purple-800 border-purple-200',
    reviewer: 'bg-blue-100 text-blue-800 border-blue-200',
    viewer: 'bg-gray-100 text-gray-800 border-gray-200',
  }[user?.role || 'viewer'];

  return (
    <header className="h-16 bg-white border-b border-gray-200 px-6 flex items-center justify-between z-10 shrink-0">
      <div className="flex flex-col">
        {breadcrumbNode && <div className="mb-0.5">{breadcrumbNode}</div>}
        <h1 className="text-lg font-bold text-gray-900 leading-tight flex items-center gap-2">
          {pageTitle}
        </h1>
      </div>

      <div className="flex items-center gap-4">
        {/* Compliance indicator */}
        <div className="hidden md:flex items-center gap-1.5 text-xs text-gray-600 bg-gray-50 px-3 py-1.5 rounded-full border border-gray-200">
          <Scale className="w-3.5 h-3.5 text-blue-600" />
          <span>PR ↔ GSTR-2B Reconciliation</span>
        </div>

        {/* User Role Badge */}
        {user?.role && (
          <span
            className={`text-xs font-semibold uppercase px-2.5 py-1 rounded-full border ${roleBadgeColor}`}
          >
            {user.role}
          </span>
        )}

        {/* Notification Bell */}
        <button
          type="button"
          title="Notifications"
          className="relative p-2 text-gray-400 hover:text-gray-600 hover:bg-gray-100 rounded-full transition-colors"
        >
          <Bell className="w-5 h-5" />
          <span className="absolute top-1.5 right-1.5 w-2 h-2 bg-blue-600 rounded-full" />
        </button>
      </div>
    </header>
  );
}
