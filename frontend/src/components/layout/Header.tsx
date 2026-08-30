import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { Menu, WifiOff, X } from 'lucide-react';
import { Nav } from './Nav';
import { AlertBell } from './AlertBell';
import { Button } from '../ui/Button';
import * as alertsApi from '../../api/alerts';
import { useAuth } from '../../contexts/AuthContext';
import { homePath } from '../../lib/homePath';
import { useOffline } from '../../contexts/OfflineContext';
import { useLanguage } from '../../contexts/LanguageContext';
import { LANGUAGE_LABELS, isLanguage } from '../../i18n/config';

export function Header() {
  const { t } = useTranslation();
  const { status, user, logout } = useAuth();
  const { isOnline } = useOffline();
  const { language, setLanguage, available } = useLanguage();
  const [menuOpen, setMenuOpen] = useState(false);

  // The bell is on every authenticated page, so this endpoint is deliberately
  // cheap. Guests never fire it — the bell is not rendered for them.
  const unread = useQuery({
    queryKey: ['alerts', 'unread-count'],
    queryFn: () => alertsApi.unreadCount(),
    enabled: status === 'authenticated',
  });

  return (
    <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/95 backdrop-blur">
      {!isOnline && (
        <div
          role="status"
          className="flex items-center justify-center gap-2 bg-verdict-no-alert-bg px-4 py-2 text-sm text-verdict-no-alert"
        >
          <WifiOff aria-hidden className="size-4 shrink-0" />
          <span>{t('common.offline')}</span>
        </div>
      )}

      <div className="mx-auto flex max-w-6xl items-center gap-3 px-4 py-3 sm:px-6">
        <Link
          to={homePath(user)}
          className="flex shrink-0 items-center gap-2 rounded focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-900"
        >
          <img src="/ac-logo.png" alt={t('app.name')} className="h-7 w-auto object-contain" />
          <span className="text-lg font-semibold tracking-tight text-brand-900">
            {t('app.name')}
          </span>
        </Link>

        <div className="hidden md:ml-4 md:block">
          <Nav />
        </div>

        <div className="ml-auto flex items-center gap-2">
          <label className="sr-only" htmlFor="language-select">
            Language
          </label>
          <select
            id="language-select"
            value={language}
            onChange={(event) => {
              if (isLanguage(event.target.value)) setLanguage(event.target.value);
            }}
            className="min-h-11 rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-sm text-slate-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-900"
          >
            {available.map((code) => (
              <option key={code} value={code}>
                {LANGUAGE_LABELS[code]}
              </option>
            ))}
          </select>

          {status === 'authenticated' ? (
            <>
              <AlertBell unreadCount={unread.data?.count ?? 0} />
              {/* The user's name is the way into Settings — the conventional
                  place people look, and otherwise the page is unreachable. */}
              <Link
                to="/settings"
                className="hidden rounded px-1 text-sm text-slate-600 underline-offset-4 hover:text-brand-900 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-900 sm:inline"
              >
                {user?.name}
              </Link>
              <Button variant="secondary" size="sm" onClick={() => void logout()}>
                {t('nav.signOut')}
              </Button>
            </>
          ) : (
            <div className="hidden items-center gap-2 sm:flex">
              <Link to="/login">
                <Button variant="ghost" size="sm">
                  {t('nav.signIn')}
                </Button>
              </Link>
              <Link to="/register">
                <Button size="sm">{t('nav.register')}</Button>
              </Link>
            </div>
          )}

          <button
            type="button"
            aria-expanded={menuOpen}
            aria-label="Toggle navigation"
            onClick={() => setMenuOpen((open) => !open)}
            className="flex size-11 items-center justify-center rounded-lg text-slate-600 hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-900 md:hidden"
          >
            {menuOpen ? (
              <X aria-hidden className="size-5" />
            ) : (
              <Menu aria-hidden className="size-5" />
            )}
          </button>
        </div>
      </div>

      {menuOpen && (
        <div className="border-t border-slate-200 px-4 py-3 md:hidden">
          <Nav compact onNavigate={() => setMenuOpen(false)} />
          {status !== 'authenticated' && (
            <div className="mt-3 flex gap-2">
              <Link to="/login" className="flex-1" onClick={() => setMenuOpen(false)}>
                <Button variant="secondary" size="sm" className="w-full">
                  {t('nav.signIn')}
                </Button>
              </Link>
              <Link to="/register" className="flex-1" onClick={() => setMenuOpen(false)}>
                <Button size="sm" className="w-full">
                  {t('nav.register')}
                </Button>
              </Link>
            </div>
          )}
        </div>
      )}
    </header>
  );
}
