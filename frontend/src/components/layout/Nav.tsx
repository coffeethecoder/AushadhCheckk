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

export function Nav({ onNavigate }: { onNavigate?: () => void }) {
  const { t } = useTranslation();
  const { status } = useAuth();

  const items =
    status === 'authenticated' ? [...PUBLIC_ITEMS, ...AUTHENTICATED_ITEMS] : PUBLIC_ITEMS;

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
                ? 'bg-brand-50 text-brand-900'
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
