import { homePath } from '../../lib/homePath';
import type { User } from '../../api/types';

export interface NavItem {
  to: string;
  labelKey: string;
  /** Match this path exactly. Set on Home so a sub-page does not light it up. */
  end?: boolean;
}

const PUBLIC_ITEMS: NavItem[] = [
  { to: '/scan', labelKey: 'nav.scan' },
  { to: '/registry', labelKey: 'nav.registry' },
];

/**
 * About is an orientation page — what this is, where the data comes from, what
 * the verdicts mean. That is a first-visit question, so it stays in the guest
 * nav and drops out once someone signs in. The route and the footer link both
 * remain, so it is never unreachable.
 */
const GUEST_ITEMS: NavItem[] = [{ to: '/about', labelKey: 'nav.about' }];

const AUTHENTICATED_ITEMS: NavItem[] = [
  { to: '/history', labelKey: 'nav.history' },
  { to: '/alerts', labelKey: 'nav.alerts' },
];

/**
 * Only in the collapsed mobile menu. On wider screens Settings is reached from
 * the user's name in the header, which is where people look for it — but that
 * link is hidden on small screens, so it would otherwise be unreachable.
 */
const MOBILE_ONLY_ITEMS: NavItem[] = [{ to: '/settings', labelKey: 'nav.settings' }];

/**
 * The nav for a given viewer. Pure, so the role rules are testable without a
 * DOM or a mocked auth context.
 *
 * There is deliberately no separate Pharmacy/Admin entry. For those roles Home
 * already resolves to that dashboard, and two links to one destination is what
 * made the nav read as broken. Role visibility here is client-side convenience
 * only — the server enforces the role on every endpoint regardless of what the
 * nav shows (CLAUDE.md §3.2).
 */
export function navItems(
  status: string,
  user: Pick<User, 'role'> | null | undefined,
  compact = false,
): NavItem[] {
  const signedIn = status === 'authenticated';
  return [
    { to: homePath(user), labelKey: 'nav.home', end: true },
    ...PUBLIC_ITEMS,
    ...(signedIn ? AUTHENTICATED_ITEMS : GUEST_ITEMS),
    ...(compact && signedIn ? MOBILE_ONLY_ITEMS : []),
  ];
}
