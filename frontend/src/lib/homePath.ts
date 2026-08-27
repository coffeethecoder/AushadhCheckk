import type { User } from '../api/types';

/**
 * Where "home" is for a given user.
 *
 * `/` resolves by role (routes/Home.tsx): guests get the landing page, patients
 * the dashboard, and pharmacists and admins are redirected to their own
 * dashboards. That redirect is why "Home" has to be resolved here too — a
 * pharmacist sitting on /pharmacy who clicks a link to `/` gets bounced
 * straight back, so the control looks dead. Pointing it at the resolved path
 * means the link navigates somewhere real and NavLink can mark it active.
 */
export function homePath(user: Pick<User, 'role'> | null | undefined): string {
  if (user?.role === 'pharmacist') return '/pharmacy';
  if (user?.role === 'admin') return '/admin';
  return '/';
}
