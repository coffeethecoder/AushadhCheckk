/**
 * Nav composition by role.
 *
 * Two bugs are pinned here.
 *
 * Home used to be a hardcoded `/` for everyone. `/` resolves by role, so a
 * pharmacist on /pharmacy who clicked Home was redirected straight back and the
 * link read as dead — the same for an admin on /admin, and for a patient
 * already on the dashboard at `/`. Home now points at the resolved path, so it
 * navigates somewhere real and NavLink can mark it active.
 *
 * And About is a first-visit orientation page, so it belongs to the signed-out
 * nav only.
 */
import { describe, expect, it } from 'vitest';
import { navItems } from './navItems';
import type { User } from '../../api/types';

const as = (role: User['role']) => ({ role });
const paths = (items: { to: string }[]) => items.map((i) => i.to);
/** Home is always first. Indexed access is checked, so read it safely. */
const home = (items: { to: string; end?: boolean }[]) => {
  const first = items[0];
  if (!first) throw new Error('nav produced no items');
  return first;
};

describe('navItems', () => {
  it('sends each role Home to a page that is actually theirs', () => {
    expect(home(navItems('authenticated', as('pharmacist'))).to).toBe('/pharmacy');
    expect(home(navItems('authenticated', as('admin'))).to).toBe('/admin');
    expect(home(navItems('authenticated', as('patient'))).to).toBe('/');
    expect(home(navItems('anonymous', null)).to).toBe('/');
  });

  it('never lists a second link to the same destination as Home', () => {
    for (const role of ['patient', 'pharmacist', 'admin'] as const) {
      const all = paths(navItems('authenticated', as(role), true));
      const target = home(navItems('authenticated', as(role), true)).to;
      expect(all.filter((p) => p === target)).toHaveLength(1);
      expect(new Set(all).size).toBe(all.length);
    }
  });

  it('marks Home as an exact match so sub-pages do not light it up', () => {
    // Without this, /pharmacy/inventory would render Home as the active tab.
    expect(home(navItems('authenticated', as('pharmacist'))).end).toBe(true);
  });

  it('shows About to guests only', () => {
    expect(paths(navItems('anonymous', null))).toContain('/about');
    for (const role of ['patient', 'pharmacist', 'admin'] as const) {
      expect(paths(navItems('authenticated', as(role)))).not.toContain('/about');
    }
  });

  it('keeps the scan flow reachable for guests', () => {
    // Guest scanning is deliberate (P1) — gating it would defeat the product.
    expect(paths(navItems('anonymous', null))).toContain('/scan');
    expect(paths(navItems('anonymous', null))).toContain('/registry');
  });

  it('adds history and alerts only once signed in', () => {
    expect(paths(navItems('anonymous', null))).not.toContain('/history');
    expect(paths(navItems('authenticated', as('patient')))).toContain('/history');
    expect(paths(navItems('authenticated', as('patient')))).toContain('/alerts');
  });

  it('exposes Settings in the mobile menu only, and only when signed in', () => {
    expect(paths(navItems('authenticated', as('patient'), true))).toContain('/settings');
    expect(paths(navItems('authenticated', as('patient'), false))).not.toContain('/settings');
    expect(paths(navItems('anonymous', null, true))).not.toContain('/settings');
  });
});
