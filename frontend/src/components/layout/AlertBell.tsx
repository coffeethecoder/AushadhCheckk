import { Bell } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';

/**
 * Unread alert indicator, present on every authenticated page (P9).
 * The count comes from GET /alerts/unread-count, queried in {@link Header}.
 */
export function AlertBell({ unreadCount = 0 }: { unreadCount?: number }) {
  const { t } = useTranslation();
  const hasUnread = unreadCount > 0;

  return (
    <Link
      to="/alerts"
      aria-label={
        hasUnread ? `${t('nav.alerts')} (${String(unreadCount)} unread)` : t('nav.alerts')
      }
      className="relative rounded-lg p-2 text-slate-600 transition hover:bg-slate-100 hover:text-brand-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-900"
    >
      <Bell aria-hidden className="size-5" />
      {hasUnread && (
        <span className="absolute right-1 top-1 flex size-4 animate-pulse items-center justify-center rounded-full bg-verdict-recalled text-[10px] font-semibold text-white">
          {unreadCount > 9 ? '9+' : unreadCount}
        </span>
      )}
    </Link>
  );
}
