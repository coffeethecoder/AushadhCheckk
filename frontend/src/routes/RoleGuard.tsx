import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';
import type { Role } from '../api/types';

/**
 * Client-side route gating. This is a UX affordance, NOT authorization.
 *
 * Every protected endpoint enforces its own role server-side via a FastAPI
 * dependency (CLAUDE.md §3.2). Hiding a route here stops an honest user
 * wandering into a broken page; it stops an attacker from nothing.
 */
export function RoleGuard({ allow }: { allow: Role[] }) {
  const { status, user } = useAuth();
  const location = useLocation();

  if (status === 'loading') {
    return (
      <div className="p-8 text-sm text-slate-500" role="status">
        Loading…
      </div>
    );
  }

  if (!user) {
    // Preserve the intended destination so login can return them here (P3).
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  if (!allow.includes(user.role)) return <Navigate to="/" replace />;

  return <Outlet />;
}
