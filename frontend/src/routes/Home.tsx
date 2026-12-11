import { lazy } from 'react';
import { Navigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';

// Lazy like every other page: Landing alone pulls in recharts + gsap (~1 MB of
// source), which used to load on every route, including /scan. The Suspense
// boundary in router.tsx covers these.
const Landing = lazy(() => import('../pages/Landing'));
const Dashboard = lazy(() => import('../pages/Dashboard'));

/**
 * Resolves `/` by role.
 *
 * Guests see the landing page — the scan flow is NOT gated behind signup, and
 * the conversion prompt lives at Zone 5 of the result page, after the user has
 * seen why an account is worth having (P1, docs/Round2_Response.md).
 *
 * Only `/` redirects. A pharmacist who navigates to /about or /registry gets the
 * public page as normal.
 */
export function Home() {
  const { status, user } = useAuth();

  if (status === 'loading') {
    return (
      <div className="mx-auto max-w-5xl px-4 py-10 sm:px-6" role="status">
        <div className="h-8 w-64 animate-pulse rounded bg-slate-200" />
        <div className="mt-6 grid gap-3 sm:grid-cols-3">
          {[0, 1, 2].map((tile) => (
            <div key={tile} className="h-24 animate-pulse rounded-xl bg-slate-100" />
          ))}
        </div>
      </div>
    );
  }

  if (!user) return <Landing />;
  if (user.role === 'pharmacist') return <Navigate to="/pharmacy" replace />;
  if (user.role === 'admin') return <Navigate to="/admin" replace />;
  return <Dashboard />;
}
