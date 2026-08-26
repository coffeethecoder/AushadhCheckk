import { NavLink } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { cn } from '../../lib/cn';
import { useAuth } from '../../contexts/AuthContext';

interface NavItem {
  to: string;
  labelKey: string;
}

const PUBLIC_ITEMS: NavItem[] = [
  { to: '/', labelKey: 'nav.home' },
  { to: '/scan', labelKey: 'nav.scan' },
  { to: '/registry', labelKey: 'nav.registry' },
  { to: '/about', labelKey: 'nav.about' },
];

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

// Client-side convenience only. The server enforces the role on every one of
// these endpoints regardless of what the nav shows (CLAUDE.md §3.2).
const PHARMACIST_ITEMS: NavItem[] = [{ to: '/pharmacy', labelKey: 'nav.pharmacy' }];
const ADMIN_ITEMS: NavItem[] = [{ to: '/admin', labelKey: 'nav.admin' }];

export function Nav({
  onNavigate,
  compact = false,
}: {
  onNavigate?: () => void;
  compact?: boolean;
}) {
  const { t } = useTranslation();
  const { status, user } = useAuth();

  const items = [
    ...PUBLIC_ITEMS,
    ...(status === 'authenticated' ? AUTHENTICATED_ITEMS : []),
    ...(compact && status === 'authenticated' ? MOBILE_ONLY_ITEMS : []),
    ...(user?.role === 'pharmacist' ? PHARMACIST_ITEMS : []),
    ...(user?.role === 'admin' ? ADMIN_ITEMS : []),
  ];

  return (
    <nav aria-label="Main" className="flex flex-col gap-1 md:flex-row md:items-center md:gap-1">
      {items.map((item) => (
        <NavLink
          key={item.to}
          to={item.to}
          end={item.to === '/'}
          onClick={onNavigate}
          className={({ isActive }) =>
            cn(
              'rounded-lg px-3 py-2 text-sm font-medium transition',
              'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-900',
              isActive
                ? 'relative text-brand-900 after:absolute after:inset-x-3 after:-bottom-0.5 after:h-0.5 after:rounded-full after:bg-brand-500'
                : 'text-slate-600 hover:bg-slate-100 hover:text-brand-900',
            )
          }
        >
          {t(item.labelKey)}
        </NavLink>
      ))}
    </nav>
  );
}
